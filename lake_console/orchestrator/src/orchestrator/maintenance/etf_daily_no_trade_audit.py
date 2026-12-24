"""Single-day, read-only audit of missing fund daily bars."""

import argparse
import fcntl
import hashlib
import json
import math
import os
import tempfile
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import duckdb
import psycopg2
from sqlalchemy.exc import SQLAlchemyError

from orchestrator.defs.bootstrap.daily_basic_event_instance import (
    daily_basic_event_instance,
)
from orchestrator.defs.confirmed_business_facts import SHANGHAI
from orchestrator.defs.fund_daily_exchange_evidence import (
    SSE_DAYK,
    SZSE_REPORT,
    SZSE_SNAPSHOT,
    ExchangeRequest,
    Finding,
    ReceivedResponse,
    classify_response,
    exchange_request,
)
from orchestrator.defs.paths import DEFAULT_LAKE_ROOT
from orchestrator.maintenance.etf_daily_no_trade_exchange import (
    ExchangeRequestError,
    fetch_exchange,
)
from orchestrator.maintenance.etf_daily_no_trade_inputs import (
    AuditInputs,
    CoverageInputError,
    load_input_identity,
    read_coverage,
)

PARTIAL = "report.partial.json"
REPORT = "report.json"
INPUT_ERRORS = (
    KeyError,
    TypeError,
    ValueError,
    OSError,
    duckdb.Error,
    psycopg2.Error,
    SQLAlchemyError,
)


def _now() -> str:
    return datetime.now(SHANGHAI).isoformat()


def _atomic_bytes(path: Path, body: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(body)
            stream.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def _write_json(path: Path, value: dict) -> None:
    _atomic_bytes(
        path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
    )


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text())


def _request_key(request: ExchangeRequest) -> tuple[str, str]:
    return request.ts_code, request.source


def _target_response(root: Path, entry: dict) -> ReceivedResponse | None:
    try:
        path = (root / entry["response_path"]).resolve()
        if not path.is_relative_to(root.resolve()):
            return None
        body = path.read_bytes()
        queried_at = datetime.fromisoformat(entry["queried_at"])
        received_at = datetime.fromisoformat(entry["received_at"])
        if (
            hashlib.sha256(body).hexdigest() != entry["response_sha256"]
            or queried_at.utcoffset() is None
            or received_at.utcoffset() is None
            or received_at < queried_at
        ):
            return None
        return ReceivedResponse(body, queried_at, received_at)
    except (KeyError, OSError, TypeError, ValueError):
        return None


def _matches_request(
    request: ExchangeRequest,
    entry: dict,
    *,
    retained_window: bool = False,
) -> bool:
    if (
        entry.get("url") != request.url
        or entry.get("ts_code") != request.ts_code
        or entry.get("trade_date") != request.trade_date.isoformat()
        or entry.get("source") != request.source
    ):
        return False
    params = entry.get("request_params")
    if not retained_window or request.source != SSE_DAYK:
        return params == request.params
    # Retained history can come from another bounded window of the same fields.
    return (
        isinstance(params, dict)
        and params.get("select") == request.params["select"]
        and type(params.get("begin")) is int
        and type(params.get("end")) is int
    )


class EvidenceJournal:
    """Own raw responses and the serial request log for one audit directory."""

    def __init__(
        self,
        root: Path,
        report: dict,
        replay: Path | None,
        timeout: float | None,
        fetch,
    ):
        self.root = root
        self.report = report
        self.replay = replay
        self.timeout = timeout
        self.fetch = fetch
        self.attempts = report["requests"]["attempts"]
        self.captures = {}
        if replay:
            archive = _load_json(replay / REPORT)
            if archive.get("trade_date") != report["trade_date"]:
                raise ValueError("回放报告与本次交易日不一致。")
            for item in archive["candidates"]:
                for entry in item["evidence"]:
                    key = (entry["ts_code"], entry["source"])
                    if key in self.captures:
                        raise ValueError("回放报告中同一证券与来源的响应重复。")
                    self.captures[key] = (replay, entry)
        for attempt in self.attempts:
            key = (attempt["ts_code"], attempt["source"])
            receipt = root / attempt["receipt"]
            if receipt.is_file() and receipt.resolve().parent == root / "responses":
                entry = _load_json(receipt)
                if _target_response(root, entry) is not None:
                    self.captures[key] = (root, entry)
                    attempt["status"] = "received"

    def _checkpoint(self) -> None:
        _write_json(self.root / PARTIAL, self.report)

    def _recover(
        self, request: ExchangeRequest
    ) -> tuple[ReceivedResponse, dict] | None:
        capture = self.captures.get(_request_key(request))
        if capture is None:
            return None
        root, entry = capture
        if not _matches_request(
            request, entry, retained_window=self.replay is not None
        ):
            return None
        response = _target_response(root, entry)
        return (response, entry) if response is not None else None

    def read(self, request: ExchangeRequest, *, basic_names=None) -> tuple[Finding, dict | None]:
        recovered = self._recover(request)
        if recovered is not None:
            response, entry = recovered
            evidence = dict(entry)
            if self.replay:
                evidence = self._save_capture(
                    request,
                    response,
                    f"replay-{request.source}-{request.ts_code}",
                    entry["request_params"],
                )
            return classify_response(request, response, evidence, basic_names=basic_names), evidence
        if self.replay:
            return Finding("unverified", "retained_evidence_unavailable"), None
        return self._request(request, basic_names=basic_names)

    def _save_capture(
        self,
        request: ExchangeRequest,
        response: ReceivedResponse,
        stem: str,
        params: dict,
    ) -> dict:
        body_path = f"responses/{stem}.body"
        evidence = {
            "schema_version": 1,
            "source": request.source,
            "publisher": request.publisher,
            "url": request.url,
            "request_params": params,
            "ts_code": request.ts_code,
            "trade_date": request.trade_date.isoformat(),
            "queried_at": response.queried_at.isoformat(),
            "received_at": response.received_at.isoformat(),
            "official_date_or_time": None,
            "source_fields": {},
            "response_path": body_path,
            "response_sha256": hashlib.sha256(response.body).hexdigest(),
        }
        _atomic_bytes(self.root / body_path, response.body)
        _write_json(self.root / f"responses/{stem}.json", evidence)
        return evidence

    def _request(self, request: ExchangeRequest, *, basic_names=None) -> tuple[Finding, dict | None]:
        run = self.report["requests"]["runs"][-1]
        used = len(self.attempts) - run["previous_attempts"]
        if used >= run["planned_upper_bound"]:
            return Finding("unverified", "request_budget_exhausted"), None
        stem = f"{len(self.attempts) + 1}-{request.source}-{request.ts_code}"
        attempt = {
            "source": request.source,
            "ts_code": request.ts_code,
            "started_at": _now(),
            "status": "started",
            "receipt": f"responses/{stem}.json",
        }
        self.attempts.append(attempt)
        self._checkpoint()
        try:
            response = self.fetch(request, self.timeout)
        except (ExchangeRequestError, OSError) as error:
            reason = (
                str(error)
                if isinstance(error, ExchangeRequestError)
                else "request_failed"
            )
            attempt.update(status="failed", failure=reason)
            self._checkpoint()
            return Finding("unverified", reason), None
        evidence = self._save_capture(request, response, stem, request.params)
        attempt["status"] = "received"
        self._checkpoint()
        return classify_response(request, response, evidence, basic_names=basic_names), evidence

    def planned_requests(self, candidates: list[str], day: date, lookback: int) -> dict:
        plan = dict.fromkeys((SSE_DAYK, SZSE_REPORT, SZSE_SNAPSHOT), 0)
        if self.replay:
            return plan
        for ts_code in candidates:
            source = SSE_DAYK if ts_code.endswith(".SH") else SZSE_REPORT
            primary = exchange_request(source, ts_code, day, lookback)
            recovered = self._recover(primary)
            if recovered is None:
                plan[source] += 1
            if source == SSE_DAYK:
                continue
            if recovered is not None:
                response, entry = recovered
                if (
                    classify_response(primary, response, dict(entry)).reason
                    != "needs_exact_szse_snapshot"
                ):
                    continue
            if (
                self._recover(exchange_request(SZSE_SNAPSHOT, ts_code, day, lookback))
                is None
            ):
                plan[SZSE_SNAPSHOT] += 1
        return plan


def _inspect_candidate(
    journal: EvidenceJournal, ts_code: str, day: date, lookback: int, *, basic_names=None
) -> dict:
    source = SSE_DAYK if ts_code.endswith(".SH") else SZSE_REPORT
    finding, primary = journal.read(exchange_request(source, ts_code, day, lookback))
    evidence = [primary] if primary is not None else []
    if finding.reason == "needs_exact_szse_snapshot":
        finding, snapshot = journal.read(
            exchange_request(SZSE_SNAPSHOT, ts_code, day, lookback), basic_names=basic_names
        )
        if snapshot is not None:
            evidence.append(snapshot)
    return {
        "ts_code": ts_code,
        "status": finding.status,
        "reason_code": finding.reason,
        "evidence": evidence,
    }


def _counts(inputs: AuditInputs, results: list[dict]) -> dict:
    coverage = inputs.coverage
    observed = Counter(item["status"] for item in results)
    if sorted(item["ts_code"] for item in results) != inputs.candidates:
        raise CoverageInputError("候选与报告不一致。")
    zero, traded, pending = (
        observed[name] for name in ("no_trade", "traded", "unverified")
    )
    total = len(inputs.candidates)
    raw_only = len(coverage.raw_missing_codes) - total
    silver_only = len(coverage.silver_missing_codes) - total
    expected = coverage.expected_code_count
    return {
        "expected_before_no_trade": expected,
        "expected_after_no_trade": expected - zero,
        "both_missing": total,
        "no_trade": zero,
        "traded": traded,
        "unverified": pending,
        "raw": {
            "actual": coverage.raw_matching_code_count,
            "single_layer_missing": raw_only,
            "confirmed_missing": raw_only + traded,
            "extra": coverage.raw_extra_code_count,
        },
        "silver": {
            "actual": expected - len(coverage.silver_missing_codes),
            "single_layer_missing": silver_only,
            "confirmed_missing": silver_only + traded,
            "extra": coverage.silver_extra_code_count,
        },
    }


def _request_counts(report: dict) -> None:
    ledger = report["requests"]
    attempts = ledger["attempts"]
    seen = ledger["runs"][-1]["previous_attempts"] if ledger["runs"] else 0
    for name, items in (
        ("actual_this_run", attempts[seen:]),
        ("actual_total", attempts),
    ):
        ledger[name] = {
            "count": len(items),
            "by_source": dict(Counter(item["source"] for item in items)),
            "by_market": dict(Counter(item["ts_code"][-2:] for item in items)),
        }


def _finish(output: Path, report: dict, status: str, reason: str | None = None) -> dict:
    report.update(run_status=status, finished_at=_now())
    if reason is not None:
        report["reason"] = reason
        report["counts"] = None
    _request_counts(report)
    _write_json(output / REPORT, report)
    (output / PARTIAL).unlink(missing_ok=True)
    return report


def run_audit(
    instance,
    day: date,
    output: Path,
    *,
    lake_root: Path = Path(DEFAULT_LAKE_ROOT),
    replay: Path | None = None,
    timeout: float | None = None,
    lookback: int = 0,
    resume: bool = False,
    fetch=fetch_exchange,
    defer_failed_requests: bool = False,
) -> dict:
    """The CLI owns the directory lock. Tests use separate isolated directories."""
    mode = "replay" if replay else "online"
    report = {
        "schema_version": 1,
        "trade_date": day.isoformat(),
        "run_status": "in_progress",
        "started_at": _now(),
        "finished_at": None,
        "inputs": None,
        "counts": None,
        "raw_missing_codes": [],
        "silver_missing_codes": [],
        "candidates": [],
        "requests": {"mode": mode, "runs": [], "attempts": []},
    }
    if resume:
        report = _load_json(output / PARTIAL)
        if (
            report.get("schema_version") != 1
            or report.get("run_status") != "in_progress"
            or report.get("trade_date") != day.isoformat()
            or report["requests"]["mode"] != mode
        ):
            raise ValueError("草稿的日期、状态或请求方式与本次续跑不匹配。")
    try:
        inputs = read_coverage(instance, day, lake_root, output)
    except INPUT_ERRORS as error:
        if resume:
            raise ValueError("无法核对续跑输入，已保留原草稿。") from error
        reason = (
            str(error)
            if isinstance(error, CoverageInputError)
            else type(error).__name__
        )
        return _finish(output, report, "input_unverified", reason)

    raw_missing = list(inputs.coverage.raw_missing_codes)
    silver_missing = list(inputs.coverage.silver_missing_codes)
    if resume and (
        report["inputs"] != inputs.identity
        or report["raw_missing_codes"] != raw_missing
        or report["silver_missing_codes"] != silver_missing
    ):
        raise ValueError("同版输入或候选名单发生变化，请在新目录重查。")
    if not replay and (
        timeout is None
        or not math.isfinite(timeout)
        or timeout <= 0
        or (lookback <= 0 and any(code.endswith(".SH") for code in inputs.candidates))
    ):
        raise ValueError("线上查询须给出正的总超时，有沪市候选时还须给出日线条数。")
    responses = output / "responses"
    if responses.is_symlink():
        raise ValueError("响应目录须位于本次任务目录内。")
    responses.mkdir(exist_ok=True)
    report.update(
        inputs=inputs.identity,
        raw_missing_codes=raw_missing,
        silver_missing_codes=silver_missing,
    )
    journal = EvidenceJournal(output, report, replay, timeout, fetch)
    plan = journal.planned_requests(inputs.candidates, day, lookback)
    report["requests"]["runs"].append(
        {
            "started_at": _now(),
            "timeout_seconds": timeout,
            "sse_lookback_bars": lookback,
            "planned_by_source": plan,
            "planned_upper_bound": sum(plan.values()),
            "previous_attempts": len(journal.attempts),
        }
    )
    _write_json(output / PARTIAL, report)
    results = []
    for ts_code in inputs.candidates:
        results.append(_inspect_candidate(
            journal, ts_code, day, lookback, basic_names=inputs.fund_basic_names.get(ts_code)
        ))
        report["candidates"] = results
        _write_json(output / PARTIAL, report)
    try:
        identity, _ = load_input_identity(instance, day, lake_root)
        if identity != inputs.identity:
            raise CoverageInputError("查证期间同版输入或覆盖 Check 已变化。")
        report["counts"] = _counts(inputs, results)
    except INPUT_ERRORS as error:
        reason = (
            str(error)
            if isinstance(error, CoverageInputError)
            else type(error).__name__
        )
        return _finish(output, report, "input_unverified", reason)
    if defer_failed_requests and any(
        attempt["status"] == "failed"
        for attempt in journal.attempts[report["requests"]["runs"][-1]["previous_attempts"]:]
    ):
        _write_json(output / PARTIAL, report)
        return report
    return _finish(output, report, "complete")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", required=True, type=date.fromisoformat)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--request-timeout-seconds", type=float)
    parser.add_argument("--sse-lookback-bars", type=int, default=0)
    parser.add_argument("--evidence-dir", type=Path)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    output = args.output_dir.resolve()
    temp_root = Path("/private/tmp")
    if output == temp_root or not output.is_relative_to(temp_root):
        parser.error("--output-dir 必须是 /private/tmp 下独立的任务目录。")
    if args.evidence_dir and args.evidence_dir.resolve() == output:
        parser.error("回放输入和输出必须使用独立目录。")
    try:
        output.mkdir(parents=True, exist_ok=True)
        fd = os.open(output, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if args.resume:
                if not (output / PARTIAL).is_file() or (output / REPORT).exists():
                    raise ValueError("指定目录没有可续跑的草稿。")
            elif any(output.iterdir()):
                raise ValueError("请选择空任务目录，或为已有草稿指定 --resume。")
            with daily_basic_event_instance(writable=False) as instance:
                report = run_audit(
                    instance,
                    args.date,
                    output,
                    replay=args.evidence_dir,
                    timeout=args.request_timeout_seconds,
                    lookback=args.sse_lookback_bars,
                    resume=args.resume,
                )
        finally:
            os.close(fd)
    except INPUT_ERRORS as error:
        parser.error(
            str(error) if isinstance(error, ValueError) else type(error).__name__
        )
    print(output / REPORT)
    return 0 if report["run_status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
