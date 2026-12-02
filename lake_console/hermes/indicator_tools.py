"""MCP translations for the committed DG indicator runtime."""
import json
import sys
import tomllib
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from time import monotonic
from zoneinfo import ZoneInfo

DG_ROOT = "/Volumes/datasource/data_lake"
REPRESENTATIVES = (("stock", "600519.SH"), ("index", "000001.SH"))


def indicator_detail(definition, parser, periods, instruments) -> dict:
    from goldenshare_technical_indicators.contracts import CalculationRequest
    from goldenshare_technical_indicators.errors import (
        CalculationUnsupportedError,
        RequestInvalidError,
        SourceUnsupportedError,
    )

    combinations = []
    end = datetime.now(ZoneInfo("Asia/Shanghai"))
    for security_type, ts_code in instruments:
        for period in periods:
            for adjustment in ("none", "qfq", "hfq"):
                full_month = (security_type, period, adjustment) == ("stock", "month", "qfq")
                request = CalculationRequest(
                    security_type=security_type, ts_code=ts_code, period=period,
                    adjustment=adjustment, end=end, latest_rows=None if full_month else 1,
                    calculations=[{"calculation_id": definition.calculation_id, "parameters": {}}],
                )
                try:
                    prepared = parser.parse(request, include_source_facts=True)
                except (CalculationUnsupportedError, RequestInvalidError, SourceUnsupportedError):
                    continue
                combinations.append({
                    "security_type": security_type, "period": period, "adjustment": adjustment,
                    "source_id": prepared.target.dataset_id,
                    "latest_rows": "omit" if full_month else "required",
                })
    return {
        "calculation_id": definition.calculation_id,
        "algorithm_version": definition.algorithm_version,
        "description": definition.description,
        "parameters": [asdict(parameter) for parameter in definition.parameter_specs],
        "parameter_relations": definition.parameter_relations,
        "inputs": sorted(definition.input_fields),
        "outputs": [asdict(field) for field in definition.output_fields],
        "units": dict(definition.units),
        "history_rule": definition.history_rule,
        "initialization": definition.initialization,
        "combinations": combinations,
    }


def indicator_payload(tool: str, args: dict, service, registry, control) -> dict:
    from goldenshare_technical_indicators.contracts import PERIODS, CalculationRequest

    if tool == "calculate_indicators":
        args = args | {"end": datetime.fromisoformat(args["end"])}
        request = CalculationRequest(**args)
        calculation = service.calculate_with_source(request)
        result = calculation.result
        return {
            "status": "ok" if result is not None and result.range.count else "no_data",
            "requested_cutoff": request.end,
            "actual_last_bar": result.range.actual_end if result else None,
            "preceding_rows": calculation.selection.preceding_rows,
            "result": result,
        }

    code = args.get("instrument")
    instruments = ((code["security_type"], code["ts_code"]),) if code else REPRESENTATIVES
    parser = service.parser
    if tool == "describe_indicator":
        definition = registry.resolve(args["calculation_id"])
        return indicator_detail(definition, parser, PERIODS, instruments)
    if tool != "list_indicators":
        raise ValueError("未知算子工具")
    indicators = []
    for definition in registry.public_definitions():
        control.check_active()
        detail = indicator_detail(definition, parser, PERIODS, instruments)
        indicators.append({name: detail[name] for name in (
            "calculation_id", "algorithm_version", "description", "combinations",
        )})
    return {"indicators": indicators, "coverage": "configuration_only"}


def main() -> None:
    source = Path(sys.argv[1]).resolve()
    commit = sys.argv[2]
    package = source / "packages" / "technical_indicators"
    sys.path[:0] = [str(source), str(package / "src")]
    from goldenshare_technical_indicators import contracts
    from goldenshare_technical_indicators.calculation.indicators import (
        create_builtin_registry,
    )
    from goldenshare_technical_indicators.errors import TechnicalIndicatorError
    from goldenshare_technical_indicators.execution_control import ExecutionControl
    from goldenshare_technical_indicators.output.encoding import encode_response_utf8
    from goldenshare_technical_indicators.service import TechnicalIndicatorService

    from src.app.runtime.technical_indicators.composition import build_runtime_config
    from src.foundation.clients.local_lake import technical_indicator_price_source
    from src.foundation.config.settings import Settings

    if not (
        Path(contracts.__file__).resolve().is_relative_to(package)
        and Path(technical_indicator_price_source.__file__).resolve().is_relative_to(source)
    ):
        raise RuntimeError("内核与 DG 读取适配器必须来自同一个 Git 提交导出")
    with (package / "pyproject.toml").open("rb") as stream:
        package_version = tomllib.load(stream)["project"]["version"]
    config = build_runtime_config(Settings(
        _env_file=None, APP_ENV="local", GOLDENSHARE_LAKE_ROOT=DG_ROOT,
        WEALTH_LOCAL_LAKE_MINUTE_API_ENABLED=True,
    ))
    control = ExecutionControl(arrived_at=monotonic(), config=config)
    registry = create_builtin_registry(enable_index_minute_nine_turn=True)
    service = TechnicalIndicatorService(
        source=technical_indicator_price_source.LakeTechnicalIndicatorPriceSource(config),
        registry=registry, config=config, control=control,
    )
    request = json.load(sys.stdin)
    try:
        payload = indicator_payload(request["tool"], request["arguments"], service, registry, control)
        payload.update(
            source_commit=commit, package_version=package_version, kernel_version=contracts.KERNEL_VERSION,
        )
        sys.stdout.buffer.write(encode_response_utf8(payload, control=control))
    except (TechnicalIndicatorError, ValueError) as exc:
        print(json.dumps({"error": str(exc), "code": type(exc).__name__}, ensure_ascii=False))


if __name__ == "__main__":
    main()
