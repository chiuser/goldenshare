"""Run-scoped, append-only evidence for complete Eastmoney membership boards."""

import hashlib
import json
import os
import re
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from orchestrator.defs.io.dc_board_candidate import dc_board_staging_root
from orchestrator.defs.run_contracts.dc_board import (
    DC_BOARD_SOURCE_OBSERVATION_MAX_REQUESTS,
    dc_member_resume_fits,
)
from orchestrator.defs.run_contracts.dc_board_failures import (
    DcBoardFailureFacts,
    DcBoardRequestFailure,
    request_failure_facts,
)
from orchestrator.defs.tushare_request_policy import BoundedCodeRequestResult


class MemberJournal:
    """Only the writer reads this file. Each successor inherits one verified prefix."""

    def __init__(
        self,
        *,
        root,
        day,
        codes,
        proof,
        run_id,
        previous,
        digest,
        log,
        directory_digest,
    ):
        folder = dc_board_staging_root(root) / "dc_member" / day
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / f"{run_id}.jsonl"
        self.directory_digest = directory_digest
        self.resumed = bool(previous)
        self.log = log
        self.day = day
        self.done = {"initial": {}, "confirmation": {}}
        self.requests = self.retries = self.proof_pages = 0
        self.confirmation_requests = self.confirmation_retries = 0
        self.digest = hashlib.sha256()
        self.scopes = {}
        # Observation timestamps change on every run. Compare facts, not the clock.
        identity = {
            k: v
            for k, v in proof.model_dump().items()
            if "observed_at" not in k and not k.endswith("_first")
        }
        header = {
            "directory_digest": directory_digest,
            "source": identity,
            "codes": list(codes),
        }
        with self.path.open("xb") as out:
            if previous:
                if Path(previous).name != previous:
                    raise ValueError("invalid member checkpoint run")
                last_run = None
                with (folder / f"{previous}.jsonl").open("rb") as src:
                    for line in src:
                        if not line.endswith(b"\n") and not digest:
                            # Only an explicitly selected interrupted run can have a torn tail.
                            break
                        expected, value = line.rstrip(b"\n").split(b" ", 1)
                        self.digest.update(value)
                        if self.digest.hexdigest().encode() != expected:
                            raise ValueError("damaged member checkpoint")
                        item = json.loads(value)
                        if item["type"] == "start":
                            last_run = item["run"]
                            if item["header"] != header:
                                raise ValueError("member source or directory changed")
                        self._apply(item)
                        out.write(line)
                if last_run != previous or (
                    digest and self.digest.hexdigest() != digest
                ):
                    raise ValueError("member checkpoint digest mismatch")
        self.baseline = self.completed
        self._write("start", run=run_id, header=header)

    @property
    def completed(self):
        return sum(len(boards) for boards in self.done.values())

    def _apply(self, item):
        self.requests = item["requests"]
        self.retries = item["retries"]
        self.proof_pages = item["proof_pages"]
        self.confirmation_requests = item["confirmation_requests"]
        self.confirmation_retries = item["confirmation_retries"]
        if item["type"] == "scope":
            self.scopes[item["phase"]] = item["codes"]
        if item["type"] == "board":
            boards = self.done[item["phase"]]
            boards[item["code"]] = (item["rows"], item["pages"])

    def _write(self, kind, **details):
        event = dict(
            type=kind,
            time=datetime.now(UTC).isoformat(),
            requests=self.requests,
            retries=self.retries,
            proof_pages=self.proof_pages,
            confirmation_requests=self.confirmation_requests,
            confirmation_retries=self.confirmation_retries,
            **details,
        )
        value = json.dumps(event, ensure_ascii=False, separators=(",", ":")).encode()
        self.digest.update(value)
        with self.path.open("ab") as f:
            f.write(self.digest.hexdigest().encode() + b" " + value + b"\n")
            f.flush()
            os.fsync(f.fileno())
        self._apply(event)

    def observe(self, observe_source, remaining):
        # Reserve the full proof allowance before I/O. Settle it on return.
        reserved = min(DC_BOARD_SOURCE_OBSERVATION_MAX_REQUESTS, remaining)
        if reserved <= 0:
            raise DcBoardRequestFailure(
                DcBoardFailureFacts(
                    reason_code="request_or_resource_budget_exhausted",
                    request_count=self.requests,
                    retry_count=self.retries,
                    budget_exceeded=True,
                    budget_reason="max_requests_exceeded",
                )
            )
        self.requests += reserved
        self._write("reserve")
        try:
            observation = observe_source(reserved)
        except DcBoardRequestFailure as exc:
            if exc.facts.request_count is not None:
                self.requests += exc.facts.request_count - reserved
                self.retries += exc.facts.retry_count or 0
                self._write("proof_error")
            raise
        self.requests += observation.source.request_count - reserved
        self.retries += observation.source.retry_count
        self.proof_pages += observation.source.page_count
        self._write("proof")
        return observation

    def _progress(self, phase, code, total, elapsed, error=None):
        done = len(self.done[phase])
        if self.log:
            self.log(
                f"{self.day} 东方财富板块成分 {phase} {code} 完成={done}/{total} "
                f"剩余={total - done} 进度={done / total:.1%} 已计请求={self.requests} "
                f"重试={self.retries} 本段耗时={elapsed:.1f}秒 暂无法估算剩余时间 "
                f"状态={error or '采集'}"
            )

    def time_limit(self, phase, pending, reason, limit):
        if self.completed > self.baseline and dc_member_resume_fits(
            self.requests, pending, limit
        ):
            raise DcBoardRequestFailure(
                DcBoardFailureFacts(
                    reason_code="member_time_slice_complete",
                    failed_count=0,
                    unattempted_count=pending,
                    request_count=self.requests,
                    retry_count=self.retries,
                    budget_exceeded=True,
                    budget_reason=reason,
                    checkpoint_digest=self.digest.hexdigest(),
                    member_phase=phase,
                    completed_in_slice=self.completed - self.baseline,
                )
            )
        raise DcBoardRequestFailure(
            DcBoardFailureFacts(
                reason_code="request_or_resource_budget_exhausted",
                failed_count=0,
                unattempted_count=pending,
                request_count=self.requests,
                retry_count=self.retries,
                budget_exceeded=True,
                budget_reason=reason,
            )
        )

    def collect(self, phase, codes, session, *, send, extract, page_size, limit):
        boards = self.done[phase]
        if phase in self.scopes and self.scopes[phase] != list(codes):
            raise ValueError("member confirmation set changed")
        if phase not in self.scopes:
            self._write("scope", phase=phase, codes=list(codes))
        pending = [code for code in codes if code not in boards]
        if pending and (
            session is None or len(pending) > session.remaining_request_count
        ):
            raise DcBoardRequestFailure(
                DcBoardFailureFacts(
                    reason_code="request_or_resource_budget_exhausted",
                    failed_count=0,
                    unattempted_count=len(pending),
                    request_count=self.requests,
                    retry_count=self.retries,
                    budget_exceeded=True,
                    budget_reason="code_scope_exceeds_remaining_request_budget",
                )
            )
        start, retries = self.requests, self.retries
        for i, code in enumerate(pending):
            previous_offset = None

            def request(board, offset):
                nonlocal previous_offset
                retry = int(previous_offset == offset)
                previous_offset = offset
                self.requests += 1
                self.retries += retry
                if phase == "confirmation":
                    self.confirmation_requests += 1
                    self.confirmation_retries += retry
                self._write("request", phase=phase, code=board, offset=offset)
                return send(board, offset)

            result = session.execute(
                codes=(code,),
                request_page=request,
                extract_rows=extract,
                page_size=page_size,
                row_key=lambda r: (
                    r.get("trade_date"),
                    r.get("ts_code"),
                    r.get("con_code"),
                ),
            )
            if not result.ready:
                facts = request_failure_facts(result)
                self._progress(
                    phase,
                    code,
                    len(codes),
                    session.elapsed_ms / 1000,
                    facts.budget_reason or facts.reason_code,
                )
                if not result.failed_codes and result.budget_reason in (
                    "max_elapsed_seconds_exceeded",
                    "rate_limit_wait_exceeds_time_budget",
                ):
                    self.time_limit(
                        phase, len(pending) - i, result.budget_reason, limit
                    )
                raise DcBoardRequestFailure(
                    replace(
                        facts,
                        member_phase=phase,
                        completed_in_slice=self.completed - self.baseline,
                        unattempted_count=len(pending)
                        - i
                        - 1
                        + len(result.unattempted_codes),
                    )
                )
            rows = result.rows_by_code.get(code, [])
            for row in rows:
                if (
                    row["ts_code"] != code
                    or row["trade_date"] != self.day.replace("-", "")
                    or not re.fullmatch(
                        r"[0-9]{6}\.(SZ|SH|BJ)", (row["con_code"] or "").strip()
                    )
                    or not (row["name"] or "").strip()
                ):
                    raise DcBoardRequestFailure(
                        DcBoardFailureFacts(
                            reason_code="source_or_data_contract",
                            failed_count=1,
                            unattempted_count=len(pending) - i - 1,
                            failure_samples=(code,),
                        )
                    )
            self._write(
                "board",
                phase=phase,
                code=code,
                rows=rows,
                pages=result.page_counts[code],
            )
            if i == 0 or len(boards) * 100 // len(codes) != (
                len(boards) - 1
            ) * 100 // len(codes):
                self._progress(phase, code, len(codes), session.elapsed_ms / 1000)

        return BoundedCodeRequestResult(
            rows_by_code={c: boards[c][0] for c in codes},
            page_counts={c: boards[c][1] for c in codes},
            successful_codes=tuple(c for c in codes if boards[c][0]),
            empty_codes=tuple(c for c in codes if not boards[c][0]),
            failed_codes=(),
            unattempted_codes=(),
            request_count=self.requests - start,
            retry_count=self.retries - retries,
            elapsed_ms=session.elapsed_ms if session else 0.0,
            budget_exceeded=False,
            budget_reason=None,
        )
