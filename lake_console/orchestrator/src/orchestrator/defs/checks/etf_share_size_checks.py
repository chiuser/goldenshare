"""Physical schema and source reconciliation for the same daily Raw file."""

import dagster as dg
import duckdb as duckdb_package

from orchestrator.defs.checks.daily_audit_coverage import stat_version
from orchestrator.defs.etf_share_size_contract import (
    ETF_SHARE_SIZE_ASSET,
    ETF_SHARE_SIZE_CHECKS,
    EtfShareSizeError,
)
from orchestrator.defs.io.etf_share_size_raw import (
    etf_share_size_file_sha256,
    inspect_etf_share_size_file,
    validate_etf_share_size_receipt,
    verify_etf_share_size_file,
)
from orchestrator.defs.io.lake_file_version import legacy_candidate
from orchestrator.defs.partitions import cn_a_etf_share_size_trade_days
from orchestrator.defs.paths import raw_etf_share_size_path
from orchestrator.defs.resources import DuckDBResource, LakeRootResource
from orchestrator.defs.run_contracts.metadata import build_check_metadata
from orchestrator.tushare_download import DownloadMode

_ASSET = dg.AssetKey(ETF_SHARE_SIZE_ASSET)
_DESCRIPTIONS = (
    "核对八个物理列、类型、交易日和非空唯一业务键。",
    "核对正式文件、已封存源分页与同一运行的物化证据。",
)


def _latest_run_materialization(context):
    records = context.instance.get_records_for_run(
        context.run.run_id,
        of_type=dg.DagsterEventType.ASSET_MATERIALIZATION,
        limit=1,
        ascending=False,
    ).records
    return records[0].asset_materialization if records else None


def _coverage_reason(path, day, file, materialization, file_sha256, duckdb):
    if materialization is None:
        return "本运行没有同日物化证据"
    if materialization.asset_key != _ASSET or materialization.partition != day:
        return "物化证据资产或分区不符"
    metadata = {key: value.value for key, value in materialization.metadata.items()}
    source = metadata.get("goldenshare/source")
    if not isinstance(source, dict):
        return "缺少封存源证据"
    mode = (
        DownloadMode.BY_RANGE
        if "goldenshare/history_batch_id" in metadata
        else DownloadMode.BY_POINT
    )
    try:
        days = tuple(source["days"]) if mode == DownloadMode.BY_RANGE else (day,)
        validate_etf_share_size_receipt(source, days, mode=mode)
        correction = metadata.get("goldenshare/source_correction")
        source_digest = source["source_digest"]
        if correction is not None:
            if mode != DownloadMode.BY_POINT or duckdb is None:
                return "单日更正缺少物理对账条件"
            with duckdb.connect() as connection:
                verify_etf_share_size_file(
                    connection, path, day, source, correction=correction
                )
            source_digest = correction["published_digest"]
        if (
            day in days
            and metadata.get("dagster/uri") == str(path)
            and metadata.get("goldenshare/trade_date") == day
            and file.trade_dates == (day.replace("-", ""),)
            and 0
            < file.row_count
            == metadata.get("dagster/row_count")
            == source["source_row_count"]
            and file.row_count <= source["window_row_count"]
            and (
                mode == DownloadMode.BY_RANGE
                or file.row_count == source["window_row_count"]
            )
            and file.source_digest == source_digest
            and (current := stat_version(path)) is not None
            and (
                current == (published := metadata.get("goldenshare/audit_file_version"))
                or legacy_candidate(published, current)
            )
            and (
                file_sha256
                if file_sha256 is not None
                else etf_share_size_file_sha256(path)
            )
            == metadata.get("goldenshare/file_sha256")
            and stat_version(path) == current
        ):
            return None
    except (
        EtfShareSizeError,
        KeyError,
        TypeError,
        OSError,
        duckdb_package.Error,
    ) as error:
        return f"来源或文件证据不完整：{error}"
    return "正式文件与物化记录的日期、源行数、内容或文件指纹不符"


def etf_share_size_check_result(
    *,
    name,
    path,
    day,
    file,
    materialization=None,
    file_sha256=None,
    schema_reason=None,
    duckdb=None,
):
    reconciliation = name == ETF_SHARE_SIZE_CHECKS[1]
    reason = schema_reason
    if reconciliation and file is not None:
        reason = _coverage_reason(path, day, file, materialization, file_sha256, duckdb)
    return dg.AssetCheckResult(
        asset_key=_ASSET,
        check_name=name,
        passed=reason is None,
        metadata=build_check_metadata(
            check_scope="reconciliation" if reconciliation else "schema",
            file_path=path,
            checked_row_count=None if file is None else file.row_count,
            extra_metadata={"summary": reason or "核对通过"},
        ),
    )


@dg.multi_asset_check(
    specs=[
        dg.AssetCheckSpec(
            name=name,
            asset=_ASSET,
            blocking=True,
            partitions_def=cn_a_etf_share_size_trade_days,
            description=description,
        )
        for name, description in zip(ETF_SHARE_SIZE_CHECKS, _DESCRIPTIONS, strict=True)
    ],
    can_subset=True,
)
def etf_share_size_raw_checks(
    context: dg.AssetCheckExecutionContext,
    lake_root: LakeRootResource,
    duckdb: DuckDBResource,
):
    day = context.partition_key
    path = raw_etf_share_size_path(lake_root.root(), day)
    selected = {key.name for key in context.selected_asset_check_keys}
    file = None
    schema_reason = None
    try:
        with duckdb.connect() as connection:
            file = inspect_etf_share_size_file(connection, path)
    except (EtfShareSizeError, duckdb_package.Error, OSError) as error:
        schema_reason = str(error)

    for name in ETF_SHARE_SIZE_CHECKS:
        if name in selected:
            materialization = (
                _latest_run_materialization(context)
                if name == ETF_SHARE_SIZE_CHECKS[1] and file is not None
                else None
            )
            yield etf_share_size_check_result(
                name=name,
                path=path,
                day=day,
                file=file,
                materialization=materialization,
                schema_reason=schema_reason,
                duckdb=duckdb,
            )
