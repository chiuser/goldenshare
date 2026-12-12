from collections.abc import Iterator
from datetime import date
from hashlib import sha256
from itertools import chain
import logging
from time import monotonic

from src.biz.queries.wealth.market.sector_margin.sector_margin_concepts import CONCEPT_CODE_SHA256, CONCEPT_CODES
from src.biz.queries.wealth.market.sector_margin.sector_margin_sql import SECTOR_MARGIN_SQL
from src.biz.schemas.wealth.market.sector_margin.dto import SectorMarginResponseDto
from src.foundation.clients.local_lake.market_margin_reader import MarketMarginReadError, remaining_market_margin_seconds
from src.foundation.clients.local_lake.reference_data_reader import LakeTradeCalendarReader
from src.foundation.clients.local_lake.sector_margin_reader import SectorMarginLakeReader

_REQUEST_SECONDS = 5.0
_DAILY_FILES = 3
_LOG = logging.getLogger(__name__)


def _earlier_open_days(
    reader: SectorMarginLakeReader, calendar: LakeTradeCalendarReader, target: date,
    *, deadline: float, request_id: str | None,
) -> Iterator[date]:
    started = monotonic()
    partitions = reader.earlier_partition_days(target, deadline=deadline)
    _LOG.info(
        "板块两融分区发现 request_id=%s target=%s shared_partition_days=%s path_scan_ms=%.2f",
        request_id, target, len(partitions), (monotonic() - started) * 1000,
    )
    if partitions:
        days = calendar.range_rows(
            exchange="SSE", start=min(partitions), end=max(partitions), open_only=True,
            timeout_seconds=remaining_market_margin_seconds(deadline),
        )
        yield from (row.trade_date for row in reversed(days) if row.trade_date in partitions)


def query_sector_margin(
    reader: SectorMarginLakeReader, *, today: date, request_id: str | None,
) -> SectorMarginResponseDto:
    started = monotonic()
    deadline = started + _REQUEST_SECONDS
    fingerprint = sha256("".join(f"{code}\n" for code in CONCEPT_CODES).encode()).hexdigest()
    if len(CONCEPT_CODES) != 377 or fingerprint != CONCEPT_CODE_SHA256:
        raise MarketMarginReadError("板块两融首版概念名单校验失败")

    calendar = reader.calendar(deadline=deadline)
    recent = calendar.recent_open_rows(
        exchange="SSE", bound=today, limit=1, include_bound=False,
        timeout_seconds=remaining_market_margin_seconds(deadline),
    )
    target = recent[0].trade_date if recent else None
    calendar_ms = (monotonic() - started) * 1000
    rankings = {kind: {"financingBuy": [], "securitiesLendingSell": []} for kind in ("industry", "concept")}
    actual = None
    checked_paths = present_files = opened_dates = 0
    if target is not None:
        references = reader.stock_reference_files(deadline=deadline)
        earlier = _earlier_open_days(reader, calendar, target, deadline=deadline, request_id=request_id)
        for day in chain((target,), earlier):
            paths_started = monotonic()
            paths = reader.candidate_files(day, deadline=deadline)
            path_ms = (monotonic() - paths_started) * 1000
            checked_paths += _DAILY_FILES
            present_files += len(paths)
            if len(paths) != _DAILY_FILES:
                _LOG.info(
                    "板块两融候选 request_id=%s target=%s day=%s reason=missing_files present_files=%s path_ms=%.2f",
                    request_id, target, day, len(paths), path_ms,
                )
                continue
            sql_started = monotonic()
            opened_dates += 1
            try:
                rows = reader.query(
                    SECTOR_MARGIN_SQL, [day, list(CONCEPT_CODES), *paths, *references], deadline=deadline,
                )
            except (MarketMarginReadError, TimeoutError):
                _LOG.warning(
                    "板块两融候选 request_id=%s target=%s day=%s reason=query_error path_ms=%.2f sql_ms=%.2f",
                    request_id, target, day, path_ms, (monotonic() - sql_started) * 1000,
                )
                raise
            (reason, industry_count, concept_count, valid,
             excluded_detail, excluded_member, contributing, invalid) = rows[0][:8]
            _LOG.info(
                "板块两融候选 request_id=%s target=%s day=%s reason=%s present_files=%s "
                "industry=%s concept=%s valid_stocks=%s unresolved_detail=%s unresolved_member=%s "
                "contributing_stocks=%s invalid_stocks=%s path_ms=%.2f sql_ms=%.2f",
                request_id, target, day, reason, len(paths), industry_count, concept_count,
                valid, excluded_detail, excluded_member, contributing, invalid,
                path_ms, (monotonic() - sql_started) * 1000,
            )
            if reason != "ready":
                continue
            actual = day
            for row in rows:
                board_class, metric, rank, code, name, value, stock_code, stock_name = row[8:]
                if rank is None:  # A valid day can have four empty lists.
                    break
                value_field = "amountYuan" if metric == "financingBuy" else "shares"
                rank_row = {"rank": rank, "boardCode": code, "boardName": name, value_field: value}
                if board_class == "concept":
                    rank_row.update(leadingStockCode=stock_code, leadingStockName=stock_name)
                rankings[board_class][metric].append(rank_row)
            break

    status = "empty" if actual is None else ("ready" if actual == target else "delayed")
    result = SectorMarginResponseDto.model_validate({
        "status": status, "targetTradeDate": target, "dataTradeDate": actual,
        **rankings, "requestId": request_id,
    })
    remaining_market_margin_seconds(deadline)
    _LOG.info(
        "本地板块两融 request_id=%s target=%s actual=%s status=%s checked_paths=%s present_files=%s opened_dates=%s "
        "ranks=%s calendar_ms=%.2f total_ms=%.2f",
        request_id, target, actual, status, checked_paths, present_files, opened_dates,
        {kind: {metric: len(rows) for metric, rows in pair.items()} for kind, pair in rankings.items()},
        calendar_ms, (monotonic() - started) * 1000,
    )
    return result
