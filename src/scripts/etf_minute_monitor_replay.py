"""Run the major ETF 1-minute monitor against local DG Silver files."""

import argparse
from datetime import date
import json
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic

from src.foundation.clients.local_lake.etf_minute_volume_reader import EtfMinuteVolumeLakeReader, EtfMinuteVolumeReadError
from src.foundation.clients.local_lake.major_index_mins_contract import FORMAL_LAKE_ROOT
from src.foundation.clients.local_lake.reference_data_reader import ReferenceDataReadError
from src.foundation.realtime.etf_minute_history import prior_trade_dates, read_etf_minute_amounts
from src.ops.services.etf_realtime_monitor.baseline import MINUTES, MonitorSpec, build_baseline
from src.ops.services.etf_realtime_monitor.replay import replay_day, summarize


def _date(value: str) -> date:
    try:
        day = date.fromisoformat(value)
        if day.isoformat() == value:
            return day
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("交易日须为 YYYY-MM-DD")


def _positive_seconds(value: str) -> float:
    try:
        seconds = float(value)
        if isfinite(seconds) and seconds > 0:
            return seconds
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("读取超时须为有限的正数秒")


def _publish_day(destination: Path, report: dict) -> None:
    temporary = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=destination.parent, prefix=f".{destination.stem}-", delete=False,
        ) as output:
            temporary = Path(output.name)
            json.dump(report, output, ensure_ascii=False, separators=(",", ":"))
        checked = json.loads(temporary.read_text(encoding="utf-8"))
        if ([row["minute_of_day"] for row in checked["minutes"]] != list(MINUTES)
                or checked["summary"] != summarize(checked["minutes"])):
            raise ValueError("回放分钟或统计读回不一致")
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def run(
    reader: EtfMinuteVolumeLakeReader, dates: list[date], output_dir: Path, read_timeout_seconds: float
) -> dict:
    started = monotonic()
    histories, failures = prior_trade_dates(reader, dates, deadline=started + read_timeout_seconds)
    targets_by_spec: dict[MonitorSpec, list[date]] = {}
    for day in histories:
        targets_by_spec.setdefault(MonitorSpec.load(day), []).append(day)
    read_seconds = monotonic() - started
    completed = {}
    partitions_read = projected_rows = 0
    compute_seconds = readback_seconds = 0.0
    for spec, targets in targets_by_spec.items():
        partitions = sorted({part for day in targets for part in (*histories[day], day)})
        started = monotonic()
        deadline = started + read_timeout_seconds - read_seconds
        source = read_etf_minute_amounts(reader, partitions, spec.codes, deadline=deadline)
        read_seconds += monotonic() - started
        partitions_read += len(source.files)
        projected_rows += sum(source.row_counts.values())

        for day in targets:
            past = histories[day]
            needed = (*past, day)
            invalid = [f"{part} {source.failures[part]}" for part in needed if part in source.failures]
            if invalid:
                failures[day] = "；".join(invalid)
                continue
            started = monotonic()
            baseline = build_baseline({part: source.days[part] for part in past}, spec)
            report = replay_day(day, source.days[day], baseline)
            compute_seconds += monotonic() - started
            report["source_partitions"] = [
                {"date": part.isoformat(), "path": str(source.files[part]), "rows": source.row_counts[part]}
                for part in needed
            ]
            started = monotonic()
            try:
                _publish_day(output_dir / f"{day}.json", report)
            except (OSError, ValueError) as exc:
                failures[day] = str(exc)
            else:
                completed[day.isoformat()] = report["summary"]
            readback_seconds += monotonic() - started
    return {
        "completed": completed,
        "failed": {day.isoformat(): reason for day, reason in sorted(failures.items())},
        "partitions_read": partitions_read,
        "projected_rows": projected_rows,
        "read_seconds": round(read_seconds, 3),
        "compute_seconds": round(compute_seconds, 3),
        "report_write_and_readback_seconds": round(readback_seconds, 3),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trade-date", action="append", type=_date, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--read-timeout-seconds", type=_positive_seconds, required=True)
    options = parser.parse_args()
    if len(set(options.trade_date)) != len(options.trade_date):
        parser.error("回放交易日不可重复")
    output = options.output_dir.resolve()
    if (output.is_relative_to(Path(__file__).resolve().parents[2])
            or output.is_relative_to(FORMAL_LAKE_ROOT.resolve())):
        parser.error("回放输出目录须位于仓库及正式 DG 目录外")
    try:
        output.mkdir(parents=True, exist_ok=True)
        result = run(EtfMinuteVolumeLakeReader(FORMAL_LAKE_ROOT), sorted(options.trade_date),
                     output, options.read_timeout_seconds)
    except (EtfMinuteVolumeReadError, ReferenceDataReadError, OSError, ValueError) as exc:
        result = {"completed": {}, "failed": {day.isoformat(): str(exc) for day in options.trade_date}}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(bool(result["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
