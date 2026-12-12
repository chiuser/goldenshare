import csv
import json
from collections import Counter
from dataclasses import replace
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

import dagster as dg
import pytest
from duckdb import BinderException

from orchestrator.defs.assets.dc_concept_classification import (
    silver_dc_concept_classification as asset,
)
from orchestrator.defs.checks import dc_concept_classification_checks as checks
from orchestrator.defs.duckdb_connection import (
    DuckDBConnectionSettings,
    connect_configured_duckdb,
)
from orchestrator.defs.duckdb_sql import copy_query_to_parquet, read_parquet
from orchestrator.defs.io import dc_concept_classification_publication as publication
from orchestrator.defs.jobs.dc_concept_classification import (
    silver_dc_concept_classification_update_job as job,
)
from orchestrator.defs.paths import (
    dc_concept_classification_run_dir,
    silver_dc_concept_classification_path,
    silver_dc_index_path,
)
from orchestrator.defs.resources import LakeRootResource
from orchestrator.seeds.board import eastmoney_dc_concept_classification as approved

ASSET = "silver_dc_concept_classification"
CHECK = f"{ASSET}_core_check"
V1 = approved.V1
# Values independently frozen in the LLD during the screenshot-to-directory audit.
CONTENT_SHA = "f613bb578884ef2ea78647adeb2966a6591f289d5e4f96a42a2a62d12424c8d4"
REFERENCE_SHA = "90492722ea1375d598c85b37c91b602bf7fd93c2bb0b33740c4a7fa1b0b12d43"
BY_TYPE = {
    "概念板块": (
        433,
        "5624fbf1e99240d8661d8dcb3918a3d92ff4486fc98f9602e9505a65c3f0a05e",
    ),
    "风格板块": (
        121,
        "46d3714112dcde8c0d3bc7dd18a35f65af8373e3ab3024f22f2246815997a3e0",
    ),
    "特殊板块": (
        13,
        "082615962da156a818cf4c6c48f8e6e12f28368e243d40b3697837b0d6ce9c7c",
    ),
}


def _digest(rows):
    return sha256(
        "\n".join([*sorted("\t".join(row) for row in rows), ""]).encode()
    ).hexdigest()


@pytest.fixture
def seed():
    with V1.csv_path.open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream)
        assert next(reader) == ["ts_code", "name", "board_type"]
        return [tuple(row) for row in reader]


def _connect(directory):
    return connect_configured_duckdb(
        DuckDBConnectionSettings(temp_directory=directory, threads=1),
        temp_policy="existing_no_spill",
    )


def _make_reference(
    root, pairs, day=V1.reference_date, *, physical_type="DATE", name_column="name"
):
    path = silver_dc_index_path(root, day.isoformat())
    path.parent.mkdir(parents=True, exist_ok=True)
    # Use the actual dc_index projection contract, including a non-concept row.
    with _connect(root.parent) as connection:
        rows = [*pairs, ("BK0000.DC", "隔离行业样本")]
        select = f"""
            SELECT unnest(?::VARCHAR[]) AS ts_code, unnest(?::VARCHAR[]) AS {name_column},
                   unnest(?::VARCHAR[]) AS idx_type,
                   unnest(?::{physical_type}[]) AS trade_date
        """
        types = ["概念板块"] * len(pairs) + ["行业板块"]
        connection.execute(
            copy_query_to_parquet(select, path),
            [*map(list, zip(*rows)), types, [day] * len(rows)],
        )
    return path


@pytest.fixture
def lake(tmp_path, seed):
    root = tmp_path.resolve() / "data_lake"
    (root.parent / "data_lake_staging").mkdir()
    _make_reference(root, [row[:2] for row in seed])
    return root


def _definitions(root):
    return dg.Definitions(
        assets=[asset],
        asset_checks=[checks.silver_dc_concept_classification_core_check],
        jobs=[job],
        resources={"lake_root": LakeRootResource(root_path=str(root))},
    )


def _run(root, instance, version=V1.version, **kwargs):
    return (
        _definitions(root)
        .resolve_job_def(job.name)
        .execute_in_process(
            run_config={"ops": {ASSET: {"config": {"baseline_version": version}}}},
            instance=instance,
            raise_on_error=False,
            **kwargs,
        )
    )


def _target(root):
    return silver_dc_concept_classification_path(root)


def _checkpoint(root, result):
    return json.loads(
        (
            dc_concept_classification_run_dir(root, result.run_id) / "publication.json"
        ).read_text()
    )


def _assert_current_check(result):
    assert result.success
    (check,) = result.get_asset_check_evaluations()
    assert check.passed and check.blocking and check.check_name == CHECK
    assert check.target_materialization_data.run_id == result.run_id
    return check


def test_seed_agrees_with_frozen_source_audit(seed):
    assert len(seed) == len({code for code, _, _ in seed}) == 567
    assert len(V1.csv_path.read_bytes()) == 20_452
    assert _digest(row[:2] for row in seed) == REFERENCE_SHA
    assert _digest(seed) == CONTENT_SHA
    for kind, (count, digest) in BY_TYPE.items():
        codes = [(code,) for code, _, actual in seed if actual == kind]
        assert (len(codes), _digest(codes)) == (count, digest)
    labels = {name: kind for _, name, kind in seed}
    assert labels["人形机器人"] == "概念板块"
    assert labels["反内卷概念"] == "风格板块"
    assert labels["回购计划"] == "特殊板块"


def test_unknown_version_and_invalid_seed_fail_before_writing(lake, tmp_path):
    with dg.DagsterInstance.ephemeral() as instance:
        result = _run(
            lake, instance, "eastmoney_dc_concept_classification.cn_a.unapproved"
        )
        assert not result.success
    assert not dc_concept_classification_run_dir(lake, result.run_id).exists()

    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("name,ts_code,board_type\n", encoding="utf-8")
    with pytest.raises(ValueError, match="CSV 表头不符"):
        publication.publish_classification_snapshot(
            lake, "bad-header", replace(V1, csv_path=bad_csv)
        )
    assert not dc_concept_classification_run_dir(lake, "bad-header").exists()
    assert not _target(lake).exists()


def test_complete_job_then_same_version_reuses_the_physical_file(lake):
    with dg.DagsterInstance.ephemeral() as instance:
        first = _run(lake, instance)
        check = _assert_current_check(first)
        target = _target(lake)
        inode = target.stat().st_ino
        original = target.read_bytes()
        assert (
            check.metadata["goldenshare/target_file_sha256"].value
            == sha256(original).hexdigest()
        )
        assert _checkpoint(lake, first)["phase"] == "published"

        second = _run(lake, instance)
        _assert_current_check(second)
        assert first.run_id != second.run_id
        assert _checkpoint(lake, second)["phase"] == "verified_existing"
        assert list(
            dc_concept_classification_run_dir(lake, second.run_id).iterdir()
        ) == [
            dc_concept_classification_run_dir(lake, second.run_id) / "publication.json"
        ]
        assert target.stat().st_ino == inode and target.read_bytes() == original

    with _connect(lake.parent) as connection:
        rows = connection.execute(
            f"SELECT * FROM {read_parquet(target, hive_partitioning=False)}"
        ).fetchall()
    assert {row[3:] for row in rows} == {
        ("eastmoney_dc_concept_classification.cn_a.v1", date(2026, 12, 9))
    }
    assert _digest(row[:3] for row in rows) == CONTENT_SHA


@pytest.mark.parametrize("fault", ["before_replace", "after_replace", "during_check"])
def test_failure_recovers_by_running_the_complete_job_with_same_version(
    lake, monkeypatch, fault
):
    marker = publication._write_checkpoint
    with (
        dg.DagsterInstance.ephemeral() as instance,
        monkeypatch.context() as temporary_patch,
    ):

        def interrupt(path, state, phase):
            if (fault, phase) in {
                ("before_replace", "prepared"),
                ("after_replace", "published"),
            }:
                raise OSError("隔离验收注入中断")
            marker(path, state, phase)

        def fail_check(*args):
            raise ValueError("隔离验收注入检查失败")

        temporary_patch.setattr(publication, "_write_checkpoint", interrupt)
        if fault == "during_check":
            temporary_patch.setattr(
                checks, "check_published_classification", fail_check
            )
        failed = _run(lake, instance)
        assert not failed.success
        failed_stage = dc_concept_classification_run_dir(lake, failed.run_id)
        failed_checkpoint = (failed_stage / "publication.json").read_bytes()
        if fault == "before_replace":
            assert not _target(lake).exists()
            original_identity = None
            assert (failed_stage / "candidate.parquet").is_file()
        else:
            original_identity = _target(lake).stat().st_ino
        temporary_patch.undo()

        recovered = _run(lake, instance)
        _assert_current_check(recovered)
        assert recovered.run_id != failed.run_id
        if original_identity is None:
            assert _checkpoint(lake, recovered)["phase"] == "published"
            assert (failed_stage / "candidate.parquet").is_file()
        else:
            assert _checkpoint(lake, recovered)["phase"] == "verified_existing"
            assert _target(lake).stat().st_ino == original_identity
        assert (failed_stage / "publication.json").read_bytes() == failed_checkpoint


@pytest.mark.parametrize("version", [V1.version, approved.V2.version])
def test_another_job_and_a_check_only_run_cannot_publish_or_pass(lake, version):
    with dg.DagsterInstance.ephemeral() as instance:
        defs = _definitions(lake)
        wrong_job = defs.resolve_implicit_global_asset_job_def().execute_in_process(
            run_config={"ops": {ASSET: {"config": {"baseline_version": version}}}},
            instance=instance,
            raise_on_error=False,
        )
        assert not wrong_job.success
        assert not dc_concept_classification_run_dir(lake, wrong_job.run_id).exists()
        assert not _target(lake).exists()

        asset_only = _run(lake, instance, version, op_selection=[ASSET])
        assert not asset_only.success
        assert not dc_concept_classification_run_dir(lake, asset_only.run_id).exists()
        assert not _target(lake).exists()

        _assert_current_check(_run(lake, instance))
        check_only = defs.resolve_job_def(job.name).execute_in_process(
            op_selection=[f"{ASSET}_{CHECK}"], instance=instance, raise_on_error=False
        )
        assert not check_only.success
        (evaluation,) = check_only.get_asset_check_evaluations()
        assert not evaluation.passed
        assert "本次" in evaluation.metadata["goldenshare/reason"].value


def test_check_rejects_a_different_file_with_the_same_approved_content(
    lake, monkeypatch
):
    target = _target(lake)
    original_check = checks.check_published_classification

    def change_physical_file(root, run_id, version, expected_hash):
        candidate = lake.parent / "physical-replacement.parquet"
        with _connect(lake.parent) as connection:
            query = f"SELECT * FROM {read_parquet(target, hive_partitioning=False)}"
            sql = copy_query_to_parquet(query, candidate).replace(
                "FORMAT PARQUET", "FORMAT PARQUET, COMPRESSION UNCOMPRESSED"
            )
            connection.execute(sql)
        candidate.replace(target)
        return original_check(root, run_id, version, expected_hash)

    with dg.DagsterInstance.ephemeral() as instance:
        with monkeypatch.context() as change:
            change.setattr(
                checks, "check_published_classification", change_physical_file
            )
            failed = _run(lake, instance)
        assert not failed.success
        (evaluation,) = failed.get_asset_check_evaluations()
        assert "字节指纹不符" in evaluation.metadata["goldenshare/reason"].value
        recovered = _run(lake, instance)
        _assert_current_check(recovered)
        assert _checkpoint(lake, recovered)["phase"] == "verified_existing"


@pytest.mark.parametrize(
    ("defect", "error"),
    [
        ("missing", "缺少 1 个"),
        ("extra", "超出批准行数"),
        ("duplicate", "代码重复"),
        ("rename", "名称不同 1 个"),
        ("wrong_date", "物理交易日"),
        ("wrong_type", "物理字段类型"),
        ("empty_code", "无效代码"),
        ("empty_name", "空名称"),
    ],
)
def test_reference_defects_leave_no_published_file(lake, seed, defect, error):
    pairs = [row[:2] for row in seed]
    day = V1.reference_date
    if defect == "missing":
        pairs.pop()
    if defect == "extra":
        pairs.append(("BK9999.DC", "新增"))
    if defect == "duplicate":
        pairs[-1] = pairs[0]
    if defect in {"rename", "empty_name"}:
        pairs[0] = (pairs[0][0], "错误名称" if defect == "rename" else "")
    if defect == "empty_code":
        pairs[0] = (None, pairs[0][1])
    if defect == "wrong_date":
        day = date(2026, 12, 10)
    path = _make_reference(
        lake, pairs, day, physical_type="VARCHAR" if defect == "wrong_type" else "DATE"
    )
    if day != V1.reference_date:
        path.replace(silver_dc_index_path(lake, V1.reference_date.isoformat()))
    with pytest.raises(ValueError, match=error):
        publication.publish_classification_snapshot(lake, defect, V1)
    assert not _target(lake).exists()


def test_reference_must_include_the_physical_name_column(lake, seed):
    _make_reference(lake, [row[:2] for row in seed], name_column="label")
    with pytest.raises(BinderException, match='Referenced column "name" not found'):
        publication.publish_classification_snapshot(lake, "missing-column", V1)
    assert not _target(lake).exists()


@pytest.mark.parametrize(
    "fault",
    [
        "type_swap",
        "invalid_type",
        "replace_candidate",
        "changed_target",
        "different_device",
    ],
)
def test_promotion_rejects_bad_candidate_or_path_identity(lake, monkeypatch, fault):
    target = _target(lake)
    write_candidate = publication._write_candidate
    marker = publication._write_checkpoint
    same_device = publication._require_same_device

    def change_candidate(conn, path, version, rows, industry_tags):
        changed = list(rows)
        if fault == "type_swap":
            first = changed[0]
            other = next(
                index for index, row in enumerate(changed) if row[2] != first[2]
            )
            changed[0], changed[other] = (
                (*first[:2], changed[other][2]),
                (*changed[other][:2], first[2]),
            )
        if fault == "invalid_type":
            changed[0] = (*changed[0][:2], "非法分类")
        write_candidate(conn, path, version, changed, industry_tags)

    def interrupt(path, state, phase):
        marker(path, state, phase)
        if phase == "prepared" and fault == "replace_candidate":
            Path(state["candidate_path"]).write_bytes(b"changed candidate")
        if phase == "prepared" and fault == "changed_target":
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"other writer")

    def require_same_device(source, destination):
        if source.name == "candidate.parquet" and fault == "different_device":
            raise ValueError("东方财富板块映射 staging 与目标须在同一文件系统")
        same_device(source, destination)

    monkeypatch.setattr(publication, "_write_candidate", change_candidate)
    monkeypatch.setattr(publication, "_write_checkpoint", interrupt)
    monkeypatch.setattr(publication, "_require_same_device", require_same_device)
    with pytest.raises(
        ValueError, match="批准版本|未批准的板块分类|文件发生变化|同一文件系统"
    ):
        publication.publish_classification_snapshot(lake, fault, V1)
    if fault == "changed_target":
        assert target.read_bytes() == b"other writer"
    else:
        assert not target.exists()


def test_verified_new_version_accepts_real_changes_and_does_not_roll_back(
    lake, seed, monkeypatch
):
    rows = list(seed)
    code, name, kind = rows[0]
    assert kind != "特殊板块"
    rows[0] = (code, name + "（改名）", "特殊板块")
    deleted = rows.pop()[0]
    rows += [
        ("BK9998.DC", "新增板块甲", "风格板块"),
        ("BK9999.DC", "新增板块乙", "概念板块"),
    ]
    day = date(2026, 12, 10)
    reference = _make_reference(lake, [row[:2] for row in rows], day)
    csv_path = lake.parent / "v2.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["ts_code", "name", "board_type"])
        writer.writerows(rows)
    version = replace(
        V1,
        version="eastmoney_dc_concept_classification.cn_a.v2",
        csv_path=csv_path,
        previous_version=V1.version,
        reference_date=day,
        type_counts=tuple(Counter(row[2] for row in rows).items()),
        reference_sha256=_digest(row[:2] for row in rows),
        content_sha256=_digest(rows),
    )
    monkeypatch.setitem(approved.APPROVED_VERSIONS, version.version, version)
    with dg.DagsterInstance.ephemeral() as instance:
        assert not _run(lake, instance, version.version).success
        _assert_current_check(_run(lake, instance))
        _assert_current_check(_run(lake, instance, version.version))
        target = _target(lake)
        published = target.read_bytes()
        assert not _run(lake, instance).success
        assert target.read_bytes() == published
        with _connect(lake.parent) as connection:
            got = connection.execute(
                f"SELECT * FROM {read_parquet(target, hive_partitioning=False)}"
            ).fetchall()
        expected = {(*row, version.version, day) for row in rows}
        assert set(got) == expected and len(got) == 568
        assert deleted not in {row[0] for row in got}

        reference.unlink()
        _make_reference(lake, [row[:2] for row in rows[:-1]], day)
        assert not _run(lake, instance, version.version).success
        assert target.read_bytes() == published


_V2 = approved.V2
_INDUSTRY_CONTENT_SHA = (
    "fd6c8ba09b569f50a4fa552d04462d3c5b318a52aeae406299cbaa9c5cb730b5"
)
_MEMBER_COUNTS_SHA = "2781704474cd95292c36a0dfd5bc7dcf7002de7d8b6f077930ec2c69ef6a7a00"
_TAG_TYPE = (
    "STRUCT(industry_ts_code VARCHAR, industry_name VARCHAR, member_stock_count INTEGER, "
    "member_share_percent DECIMAL(5,2), is_reference BOOLEAN)[]"
)


def test_real_approved_upgrade_preserves_classification_and_binds_v2_check(lake):
    with dg.DagsterInstance.ephemeral() as instance:
        first = _run(lake, instance, V1.version)
        _assert_current_check(first)
        prior_sha256 = sha256(_target(lake).read_bytes()).hexdigest()
        with _connect(lake.parent) as connection:
            before = connection.execute(
                f"SELECT * FROM {read_parquet(_target(lake))} ORDER BY ts_code"
            ).fetchall()
        upgraded = _run(lake, instance, _V2.version)
        check = _assert_current_check(upgraded)
        metadata = check.metadata
        assert (
            metadata["goldenshare/industry_tag_member_counts_sha256"].value
            == _MEMBER_COUNTS_SHA
        )
        assert (
            metadata["goldenshare/industry_tags_sha256"].value == _INDUSTRY_CONTENT_SHA
        )
        assert metadata["goldenshare/industry_level_3_empty_concept_count"].value == 33
        assert metadata["goldenshare/industry_tags_not_applicable_count"].value == 134
        checkpoint = _checkpoint(lake, upgraded)
        assert checkpoint["phase"] == "published"
        assert checkpoint["prior_target_version"] == V1.version
        assert checkpoint["prior_target_sha256"] == prior_sha256
        assert checkpoint["industry_tag_reference_trade_date"] == "2026-12-10"
        assert checkpoint["reference_date"] == "2026-12-09"
        assert (
            checkpoint["target_file_sha256"]
            == metadata["goldenshare/target_file_sha256"].value
        )
        assert (
            checkpoint["target_file_sha256"]
            == sha256(_target(lake).read_bytes()).hexdigest()
        )
        with _connect(lake.parent) as connection:
            relation = read_parquet(_target(lake))
            described = connection.execute(
                f"DESCRIBE SELECT * FROM {relation}"
            ).fetchall()
            rows = connection.execute(
                f"SELECT * FROM {relation} ORDER BY ts_code"
            ).fetchall()
        assert [(row[0], row[1]) for row in described] == [
            ("ts_code", "VARCHAR"),
            ("name", "VARCHAR"),
            ("board_type", "VARCHAR"),
            ("baseline_version", "VARCHAR"),
            ("code_reference_trade_date", "DATE"),
            ("industry_tag_reference_trade_date", "DATE"),
            ("industry_tag_member_stock_count", "INTEGER"),
            ("industry_level_2_tags", _TAG_TYPE),
            ("industry_level_3_tags", _TAG_TYPE),
        ]
        assert [(*row[:3], row[4]) for row in rows] == [
            (*row[:3], row[4]) for row in before
        ]
        assert all(
            row[3] == _V2.version and row[4] == date(2026, 12, 9) for row in rows
        )
        assert Counter(row[2] for row in rows) == {
            "概念板块": 433,
            "风格板块": 121,
            "特殊板块": 13,
        }
        counts = []
        tags = []
        for code, _, kind, _, _, day, count, level_2, level_3 in rows:
            if kind != "概念板块":
                assert (day, count, level_2, level_3) == (None, None, None, None)
                continue
            assert (
                day == date(2026, 12, 10)
                and count > 0
                and level_2
                and level_3 is not None
            )
            counts.append((code, str(count)))
            for level, entries in (("2", level_2), ("3", level_3)):
                assert [
                    (-e["member_stock_count"], e["industry_ts_code"]) for e in entries
                ] == sorted(
                    (-e["member_stock_count"], e["industry_ts_code"]) for e in entries
                )
                tags.extend(
                    (
                        code,
                        level,
                        e["industry_ts_code"],
                        e["industry_name"],
                        str(e["member_stock_count"]),
                        f"{e['member_share_percent']:.2f}",
                        str(int(e["is_reference"])),
                    )
                    for e in entries
                )
        assert len(counts) == 433 and _digest(counts) == _MEMBER_COUNTS_SHA
        assert len(tags) == 2977 and _digest(tags) == _INDUSTRY_CONTENT_SHA
        assert sum(row[-1] == [] for row in rows) == 33
        assert any(
            row == ("BK0447.DC", "2", "BK1238.DC", "IT服务Ⅱ", "90", "58.06", "0")
            for row in tags
        )
        assert any(
            row == ("BK0590.DC", "2", "BK0428.DC", "电力", "26", "4.54", "1")
            for row in tags
        )
        hologram = next(row for row in rows if row[0] == "BK0699.DC")
        assert hologram[6] == 11 and hologram[8] == []
        assert [tag["member_stock_count"] for tag in hologram[7]] == [2, 2, 2]
        assert all(tag["is_reference"] for tag in hologram[7])
        inode = _target(lake).stat().st_ino

        retry = _run(lake, instance, _V2.version)
        _assert_current_check(retry)
        assert _checkpoint(lake, retry)["phase"] == "verified_existing"
        assert _target(lake).stat().st_ino == inode
        obsolete = _run(lake, instance, V1.version)
        assert not obsolete.success
        assert _target(lake).stat().st_ino == inode


@pytest.mark.parametrize(
    "fault", ["predecessor_missing", "physical_schema", "mixed_version"]
)
def test_upgrade_refuses_unapproved_predecessor(lake, fault):
    with dg.DagsterInstance.ephemeral() as instance:
        target = _target(lake)
        if fault != "predecessor_missing":
            _assert_current_check(_run(lake, instance, V1.version))
            altered = target.with_name("invalid-predecessor.parquet")
            relation = read_parquet(target)
            if fault == "physical_schema":
                select = f"SELECT * EXCLUDE (code_reference_trade_date) FROM {relation}"
            else:
                select = f"""SELECT * REPLACE (
                    CASE WHEN ts_code='BK0447.DC' THEN 'mixed' ELSE baseline_version END AS baseline_version
                ) FROM {relation}"""
            with _connect(lake.parent) as connection:
                connection.execute(copy_query_to_parquet(select, altered))
            altered.replace(target)
        old = target.read_bytes() if target.exists() else None
        result = _run(lake, instance, _V2.version)
        assert not result.success and not result.get_asset_check_evaluations()
        assert (target.read_bytes() if target.exists() else None) == old


@pytest.mark.parametrize("fault", ["prepared", "published", "check"])
def test_v2_interruption_restarts_full_job_with_same_version(lake, monkeypatch, fault):
    with dg.DagsterInstance.ephemeral() as instance:
        _assert_current_check(_run(lake, instance, V1.version))
        before = _target(lake).read_bytes()
        marker = publication._write_checkpoint

        def interrupt(path, state, phase):
            if phase == fault:
                raise OSError(f"interruption before recording {phase}")
            marker(path, state, phase)

        def fail_check(*_args):
            raise ValueError("interruption during v2 check")

        with monkeypatch.context() as faults:
            if fault == "check":
                faults.setattr(checks, "check_published_classification", fail_check)
            else:
                faults.setattr(publication, "_write_checkpoint", interrupt)
            failed = _run(lake, instance, _V2.version)
        assert not failed.success
        assert (_target(lake).read_bytes() == before) is (fault == "prepared")
        if fault == "check":
            (check,) = failed.get_asset_check_evaluations()
            assert not check.passed
        else:
            assert not failed.get_asset_materialization_events()
        inode = _target(lake).stat().st_ino
        fresh = _run(lake, instance, _V2.version)
        _assert_current_check(fresh)
        expected_phase = "published" if fault == "prepared" else "verified_existing"
        assert _checkpoint(lake, fresh)["phase"] == expected_phase
        if fault != "prepared":
            assert _target(lake).stat().st_ino == inode


@pytest.mark.parametrize(
    "fault", ["reverse_order", "style_has_tags", "missing_concept_array"]
)
def test_v2_candidate_contract_rejects_invalid_tag_arrays(lake, monkeypatch, fault):
    with dg.DagsterInstance.ephemeral() as instance:
        _assert_current_check(_run(lake, instance, V1.version))
        before = _target(lake).read_bytes()
        writer = publication._write_candidate

        def break_candidate(connection, path, version, rows, industry_tags):
            writer(connection, path, version, rows, industry_tags)
            modified = path.with_name("invalid-candidate.parquet")
            expr = {
                "reverse_order": "CASE WHEN ts_code='BK0447.DC' THEN list_reverse(industry_level_2_tags) ELSE industry_level_2_tags END",
                "style_has_tags": f"CASE WHEN board_type='风格板块' THEN []::{_TAG_TYPE} ELSE industry_level_2_tags END",
                "missing_concept_array": "CASE WHEN ts_code='BK0447.DC' THEN NULL ELSE industry_level_2_tags END",
            }[fault]
            connection.execute(
                copy_query_to_parquet(
                    f"SELECT * REPLACE ({expr} AS industry_level_2_tags) FROM {read_parquet(path)}",
                    modified,
                )
            )
            modified.replace(path)

        monkeypatch.setattr(publication, "_write_candidate", break_candidate)
        result = _run(lake, instance, _V2.version)
        assert not result.success and not result.get_asset_check_evaluations()
        assert _target(lake).read_bytes() == before


@pytest.mark.parametrize(
    ("level", "count", "denominator", "share", "reference", "reason"),
    [
        (2, 5, 100, "5.00", False, "门槛"),
        (2, 2, 10, "20.00", False, "门槛"),
        (2, 6, 100, "6.00", True, "参考"),
        (3, 5, 100, "5.00", True, "参考"),
        (2, 6, 100, "6.01", False, "占比"),
        (1, 6, 100, "6.00", False, "等级"),
    ],
)
def test_invalid_v2_industry_tag_rule(
    level, count, denominator, share, reference, reason
):
    with pytest.raises(ValueError, match=reason):
        approved.validate_industry_tags(
            {"BK0447.DC"},
            _V2.industry_tags,
            [("BK0447.DC", denominator)],
            [
                (
                    "BK0447.DC",
                    level,
                    "BK1238.DC",
                    "IT服务Ⅱ",
                    count,
                    Decimal(share),
                    reference,
                )
            ],
        )


def test_v2_industry_tag_duplicate_rejected_before_content_validation():
    entry = ("BK0447.DC", 2, "BK1238.DC", "IT服务Ⅱ", 6, Decimal("6.00"), False)
    with pytest.raises(ValueError, match="重复"):
        approved.validate_industry_tags(
            {"BK0447.DC"},
            _V2.industry_tags,
            [("BK0447.DC", 100)],
            [entry, entry],
        )


def test_v2_industry_tag_members_cannot_exceed_same_level_denominator():
    tags = [
        ("BK0447.DC", 2, "BK1238.DC", "IT服务Ⅱ", 60, Decimal("60.00"), False),
        ("BK0447.DC", 2, "BK1001.DC", "另一行业", 41, Decimal("41.00"), False),
    ]
    with pytest.raises(ValueError, match="合计超过分母"):
        approved.validate_industry_tags(
            {"BK0447.DC"},
            _V2.industry_tags,
            [("BK0447.DC", 100)],
            tags,
        )
