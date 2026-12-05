from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

from src.foundation.realtime.state_store import RealtimeStateStore


CN_TIMEZONE = ZoneInfo("Asia/Shanghai")
DATA_QUALITY_OK = "ok"
DATA_QUALITY_MISSING = "missing"
DATA_QUALITY_INVALID = "invalid"


@dataclass(frozen=True, slots=True)
class EtfMinuteMetric:
    trade_date: date
    minute_bucket: time
    ts_code: str
    source_trade_time: datetime | None
    source_batch_id: str | None
    previous_batch_id: str | None
    cumulative_amount_yuan: Decimal | None
    amount_delta_yuan: Decimal | None
    cumulative_vol: Decimal | None
    vol_delta: Decimal | None
    data_quality: str
    missing_reason: str | None


def build_latest_etf_minute_metrics(
    store: RealtimeStateStore,
    *,
    feed_key: str,
    ts_codes: Sequence[str],
    batch_limit: int = 260,
) -> list[EtfMinuteMetric]:
    batch_ids = list(reversed(store.list_batch_ids(feed_key, limit=batch_limit)))
    return _build_pairwise_metrics(store, feed_key=feed_key, batch_ids=batch_ids, ts_codes=ts_codes)[-len(ts_codes) :]


def build_etf_minute_metrics_for_trade_date(
    store: RealtimeStateStore,
    *,
    feed_key: str,
    ts_codes: Sequence[str],
    trade_date: date,
    batch_limit: int | None = None,
    complete_missing: bool = False,
) -> list[EtfMinuteMetric]:
    batch_ids = list(reversed(store.list_batch_ids(feed_key, limit=batch_limit)))
    filtered_batch_ids: list[str] = []
    batch_expected_times: dict[str, datetime] = {}
    for batch_id in batch_ids:
        meta = store.get_batch_meta(feed_key, batch_id) or {}
        meta_date = _parse_iso_datetime(meta.get("published_at") or meta.get("received_at"))
        if meta_date is not None and meta_date.astimezone(CN_TIMEZONE).date() == trade_date:
            filtered_batch_ids.append(batch_id)
            batch_expected_times[batch_id] = meta_date.astimezone(CN_TIMEZONE)
    metrics = _build_pairwise_metrics(
        store,
        feed_key=feed_key,
        batch_ids=filtered_batch_ids,
        ts_codes=ts_codes,
        batch_expected_times=batch_expected_times,
    )
    if not complete_missing:
        return _collapse_trade_date_metrics(metrics, trade_date=trade_date)
    return _complete_trade_date_metrics(metrics, ts_codes=ts_codes, trade_date=trade_date)


def _build_pairwise_metrics(
    store: RealtimeStateStore,
    *,
    feed_key: str,
    batch_ids: Sequence[str],
    ts_codes: Sequence[str],
    batch_expected_times: Mapping[str, datetime] | None = None,
) -> list[EtfMinuteMetric]:
    normalized_codes = [_normalize_ts_code(item) for item in ts_codes if _normalize_ts_code(item)]
    if len(batch_ids) < 2:
        return []

    results: list[EtfMinuteMetric] = []
    previous_snapshots: dict[str, dict[str, Any]] | None = None
    previous_batch_id: str | None = None
    for batch_id in batch_ids:
        current_snapshots = store.get_batch_snapshots(feed_key, batch_id, ts_codes=normalized_codes)
        if previous_snapshots is not None and previous_batch_id is not None:
            for code in normalized_codes:
                metric = _metric_from_pair(
                    ts_code=code,
                    batch_id=batch_id,
                    snapshot=current_snapshots.get(code),
                    previous_batch_id=previous_batch_id,
                    previous_snapshot=previous_snapshots.get(code),
                    expected_trade_time=(batch_expected_times or {}).get(batch_id),
                )
                if metric is not None:
                    results.append(metric)
        previous_snapshots = current_snapshots
        previous_batch_id = batch_id
    return results


def _metric_from_pair(
    *,
    ts_code: str,
    batch_id: str,
    snapshot: Mapping[str, Any] | None,
    previous_batch_id: str,
    previous_snapshot: Mapping[str, Any] | None,
    expected_trade_time: datetime | None = None,
) -> EtfMinuteMetric | None:
    if snapshot is None:
        return _missing_metric(
            ts_code=ts_code,
            reason="current_snapshot_missing",
            batch_id=batch_id,
            previous_batch_id=previous_batch_id,
            expected_trade_time=expected_trade_time,
        )
    if previous_snapshot is None:
        return _missing_metric(
            ts_code=ts_code,
            reason="previous_snapshot_missing",
            batch_id=batch_id,
            previous_batch_id=previous_batch_id,
            source_trade_time=_parse_iso_datetime(snapshot.get("trade_time")),
            expected_trade_time=expected_trade_time,
        )

    source_trade_time = _parse_iso_datetime(snapshot.get("trade_time"))
    if source_trade_time is None:
        return _invalid_metric(
            ts_code=ts_code,
            reason="invalid_trade_time",
            batch_id=batch_id,
            previous_batch_id=previous_batch_id,
            expected_trade_time=expected_trade_time,
        )
    source_trade_time = source_trade_time.astimezone(CN_TIMEZONE)
    bucket = _minute_bucket_end(source_trade_time)
    if bucket is None:
        return _missing_metric(
            ts_code=ts_code,
            reason="trade_time_outside_session",
            batch_id=batch_id,
            previous_batch_id=previous_batch_id,
            expected_trade_time=expected_trade_time,
        )

    current_amount = _parse_decimal(snapshot.get("amount"))
    previous_amount = _parse_decimal(previous_snapshot.get("amount"))
    current_vol = _parse_decimal(snapshot.get("vol"))
    previous_vol = _parse_decimal(previous_snapshot.get("vol"))
    if current_amount is None or previous_amount is None:
        return _invalid_metric(ts_code=ts_code, reason="invalid_amount", batch_id=batch_id, previous_batch_id=previous_batch_id, source_trade_time=source_trade_time)
    if current_vol is None or previous_vol is None:
        return _invalid_metric(ts_code=ts_code, reason="invalid_vol", batch_id=batch_id, previous_batch_id=previous_batch_id, source_trade_time=source_trade_time)
    amount_delta = current_amount - previous_amount
    vol_delta = current_vol - previous_vol
    if amount_delta < 0:
        return _invalid_metric(ts_code=ts_code, reason="amount_decreased", batch_id=batch_id, previous_batch_id=previous_batch_id, source_trade_time=source_trade_time)
    if vol_delta < 0:
        return _invalid_metric(ts_code=ts_code, reason="vol_decreased", batch_id=batch_id, previous_batch_id=previous_batch_id, source_trade_time=source_trade_time)
    return EtfMinuteMetric(
        trade_date=source_trade_time.date(),
        minute_bucket=bucket,
        ts_code=ts_code,
        source_trade_time=source_trade_time,
        source_batch_id=batch_id,
        previous_batch_id=previous_batch_id,
        cumulative_amount_yuan=current_amount,
        amount_delta_yuan=amount_delta,
        cumulative_vol=current_vol,
        vol_delta=vol_delta,
        data_quality=DATA_QUALITY_OK,
        missing_reason=None,
    )


def _missing_metric(
    *,
    ts_code: str,
    reason: str,
    batch_id: str | None = None,
    previous_batch_id: str | None = None,
    source_trade_time: datetime | None = None,
    expected_trade_time: datetime | None = None,
    expected_trade_date: date | None = None,
    expected_minute_bucket: time | None = None,
) -> EtfMinuteMetric | None:
    reference_time = source_trade_time or expected_trade_time
    if reference_time is not None:
        reference_time = reference_time.astimezone(CN_TIMEZONE)
    trade_date = reference_time.date() if reference_time is not None else expected_trade_date
    minute_bucket = _minute_bucket_end(reference_time) if reference_time is not None else expected_minute_bucket
    if trade_date is None or minute_bucket is None:
        return None
    return EtfMinuteMetric(
        trade_date=trade_date,
        minute_bucket=minute_bucket,
        ts_code=ts_code,
        source_trade_time=source_trade_time,
        source_batch_id=batch_id,
        previous_batch_id=previous_batch_id,
        cumulative_amount_yuan=None,
        amount_delta_yuan=None,
        cumulative_vol=None,
        vol_delta=None,
        data_quality=DATA_QUALITY_MISSING,
        missing_reason=reason,
    )


def _invalid_metric(
    *,
    ts_code: str,
    reason: str,
    batch_id: str | None = None,
    previous_batch_id: str | None = None,
    source_trade_time: datetime | None = None,
    expected_trade_time: datetime | None = None,
    expected_trade_date: date | None = None,
    expected_minute_bucket: time | None = None,
) -> EtfMinuteMetric | None:
    reference_time = source_trade_time or expected_trade_time
    if reference_time is not None:
        reference_time = reference_time.astimezone(CN_TIMEZONE)
    trade_date = reference_time.date() if reference_time is not None else expected_trade_date
    minute_bucket = _minute_bucket_end(reference_time) if reference_time is not None else expected_minute_bucket
    if trade_date is None or minute_bucket is None:
        return None
    return EtfMinuteMetric(
        trade_date=trade_date,
        minute_bucket=minute_bucket,
        ts_code=ts_code,
        source_trade_time=source_trade_time,
        source_batch_id=batch_id,
        previous_batch_id=previous_batch_id,
        cumulative_amount_yuan=None,
        amount_delta_yuan=None,
        cumulative_vol=None,
        vol_delta=None,
        data_quality=DATA_QUALITY_INVALID,
        missing_reason=reason,
    )


def _minute_bucket_end(value: datetime) -> time | None:
    value = value.astimezone(CN_TIMEZONE)
    start_end_pairs = (
        (time(9, 30), time(11, 30)),
        (time(13, 0), time(15, 0)),
    )
    current = value.time().replace(second=0, microsecond=0)
    for start, end in start_end_pairs:
        if start <= current < end:
            bucket_dt = value.replace(second=0, microsecond=0) + timedelta(minutes=1)
            return bucket_dt.time().replace(second=0, microsecond=0)
    if current in {time(11, 30), time(15, 0)}:
        return current
    return None


def _parse_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


def _parse_iso_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=CN_TIMEZONE)
    return parsed


def _normalize_ts_code(value: Any) -> str:
    return str(value or "").strip().upper()


def _complete_trade_date_metrics(
    metrics: Sequence[EtfMinuteMetric],
    *,
    ts_codes: Sequence[str],
    trade_date: date,
) -> list[EtfMinuteMetric]:
    normalized_codes = [_normalize_ts_code(item) for item in ts_codes if _normalize_ts_code(item)]
    by_key = _collapse_trade_date_metrics(metrics, trade_date=trade_date)
    by_key_map = {(metric.trade_date, metric.minute_bucket, metric.ts_code): metric for metric in by_key}

    for ts_code in normalized_codes:
        for minute_bucket in _expected_minute_buckets():
            key = (trade_date, minute_bucket, ts_code)
            if key not in by_key_map:
                missing = _missing_metric(
                    ts_code=ts_code,
                    reason="missing_batch_for_minute",
                    expected_trade_date=trade_date,
                    expected_minute_bucket=minute_bucket,
                )
                if missing is not None:
                    by_key_map[key] = missing
    return sorted(by_key_map.values(), key=lambda item: (item.ts_code, item.minute_bucket))


def _collapse_trade_date_metrics(metrics: Sequence[EtfMinuteMetric], *, trade_date: date) -> list[EtfMinuteMetric]:
    by_key: dict[tuple[date, time, str], EtfMinuteMetric] = {}
    for metric in metrics:
        if metric.trade_date != trade_date:
            continue
        key = (metric.trade_date, metric.minute_bucket, metric.ts_code)
        existing = by_key.get(key)
        if existing is None or _prefer_metric(existing, metric):
            by_key[key] = metric
    return sorted(by_key.values(), key=lambda item: (item.ts_code, item.minute_bucket))


def _prefer_metric(current: EtfMinuteMetric, candidate: EtfMinuteMetric) -> bool:
    if candidate.data_quality == DATA_QUALITY_OK:
        return True
    return current.data_quality != DATA_QUALITY_OK


def _expected_minute_buckets() -> tuple[time, ...]:
    buckets: list[time] = []
    for start, end in ((time(9, 31), time(11, 30)), (time(13, 1), time(15, 0))):
        current = datetime.combine(date(2000, 1, 1), start)
        end_dt = datetime.combine(date(2000, 1, 1), end)
        while current <= end_dt:
            buckets.append(current.time())
            current += timedelta(minutes=1)
    return tuple(buckets)
