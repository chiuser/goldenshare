"""News updates and manual daily catch-up with recoverable file delivery."""

from contextlib import ExitStack
from datetime import date, timedelta

from orchestrator.defs.io.major_news import (
    MajorNewsError,
    MajorNewsStore,
    download_window,
    fingerprint,
    read_record,
    save_record,
)
from orchestrator.defs.run_contracts.major_news import (
    SHANGHAI,
    UPDATE_INTERVAL,
    midnight,
    update_boundary,
    window_start,
)
from orchestrator.tushare_download.contracts.major_news import MAJOR_NEWS_SOURCES
from orchestrator.tushare_download.download_errors import (
    DownloadCancelled,
    DownloadError,
)


def checkpoint(store):
    return read_record(store.work("update", "checkpoint.json"))


def initialize_update(store, last_day):
    boundary = midnight(last_day + timedelta(days=1)).isoformat()
    with store.lock("update"):
        prior = checkpoint(store)
        expected = {"origin": boundary, "through": boundary, "observed_days": []}
        if prior is not None and prior != expected:
            raise MajorNewsError(
                "Major news update checkpoint has already advanced or differs"
            )
        if prior is None:
            save_record(store.work("update", "checkpoint.json"), expected)
    return expected


def _require_running(cancelled):
    if cancelled is not None and cancelled():
        raise DownloadCancelled()


def _source_window(store, directory, source, start, stop, downloader, cancelled):
    stage = directory / f"source-{MAJOR_NEWS_SOURCES.index(source)}"
    record = read_record(stage / "sealed.json")
    if record is not None:
        return record
    try:
        frame = download_window(downloader, source, start, stop, cancelled=cancelled)
    except DownloadCancelled:
        raise
    except DownloadError as error:
        raise MajorNewsError(
            f"Major news Tushare failure: {source} {start} {stop} {error.code.name}"
        ) from error
    with store.connection(stage) as connection:
        connection.register("source_window", frame)
        evidence = store.normalize(
            connection, "source_window", start, stop, source=source
        )
        filename, digest = store.seal_source_file(connection, stage)
    _require_running(cancelled)
    record = {**evidence, "file": f"{stage.name}/{filename}", "sha256": digest}
    save_record(stage / "sealed.json", record)
    return record


def _deliver_window(store, current, start, boundary, directory, downloader, cancelled):
    records = []
    for source in MAJOR_NEWS_SOURCES:
        _require_running(cancelled)
        records.append(
            _source_window(
                store, directory, source, start, boundary, downloader, cancelled
            )
        )
    observed_days = set(current["observed_days"])
    observed_days.update(day for record in records for day in record["observed_days"])
    boundary_day = boundary.astimezone(SHANGHAI).date()
    finished = boundary_day - timedelta(days=1)
    empty_day = (
        finished.isoformat()
        if boundary == midnight(boundary_day)
        and midnight(finished) >= update_boundary(current["origin"])
        and finished.isoformat() not in observed_days
        else None
    )
    delivery_path = directory / "delivery.json"
    with store.connection(directory) as connection:
        files = {record["file"]: record["sha256"] for record in records}
        store.capture_relation(
            connection, directory, files, "accepted", normalized=True
        )
        connection.execute(
            "CREATE TEMP TABLE incoming AS SELECT DISTINCT * FROM accepted"
        )
        days = {
            row[0]
            for row in connection.execute(
                "SELECT DISTINCT CAST(timezone('Asia/Shanghai', pub_time) AS DATE) FROM incoming"
            ).fetchall()
        }
        delivery = read_record(delivery_path)
        if delivery is None:
            keys = {day.isoformat() for day in days}
            if empty_day is not None:
                keys.add(empty_day)
        else:
            keys = {record["day"] for record in delivery["records"]}
        with ExitStack() as locks:
            for day in sorted(keys):
                locks.enter_context(store.lock(day))
            if delivery is None:
                delivery = {
                    "records": [
                        store.prepare(
                            connection,
                            directory,
                            day,
                            fingerprint(store.target(day)),
                            empty=day == empty_day,
                        )
                        for day in sorted(keys)
                    ]
                }
                save_record(delivery_path, delivery)
            for record in delivery["records"]:
                store.audit(connection, directory, record)
            for index, record in enumerate(delivery["records"]):
                _require_running(cancelled)
                committed = store.promote(directory, record)
                if committed != record:
                    delivery["records"][index] = committed
                    save_record(delivery_path, delivery)
    _require_running(cancelled)
    next_state = {
        "origin": current["origin"],
        "through": boundary.isoformat(),
        "observed_days": sorted(
            day for day in observed_days if date.fromisoformat(day) >= boundary_day
        ),
    }
    save_record(store.work("update", "checkpoint.json"), next_state)
    return next_state, {entry["day"]: entry for entry in delivery["records"]}


def update_major_news(
    store: MajorNewsStore,
    expected,
    through,
    downloader_factory,
    *,
    batch_by_day=False,
    cancelled=None,
):
    expected = update_boundary(expected)
    through = update_boundary(through)
    if expected >= through:
        raise MajorNewsError("Major news update requires an increasing window")
    with store.lock("update"):
        current = checkpoint(store)
        if current is None:
            raise MajorNewsError("Initialize the major news history handoff first")
        current_end = update_boundary(current["through"])
        intent_path = store.work("update", "intent.json")
        requested = {"from": expected.isoformat(), "to": through.isoformat()}
        if batch_by_day:
            requested["batch_by_day"] = True
        prior = read_record(intent_path)
        retry = prior == requested and expected <= current_end < through
        if current_end != expected and not retry:
            return {"stale": True, "records": {}}
        if prior != requested:
            save_record(intent_path, requested)
        downloader = downloader_factory()
        published = {}
        while current_end < through:
            _require_running(cancelled)
            if batch_by_day:
                boundary = min(
                    midnight(current_end.date() + timedelta(days=1)), through
                )
                start = (
                    window_start(expected) if current_end == expected else current_end
                )
                directory = store.work(
                    "update",
                    "by-day",
                    expected.isoformat(),
                    current_end.isoformat(),
                    boundary.isoformat(),
                )
            else:
                boundary = min(current_end + UPDATE_INTERVAL, through)
                start = window_start(current_end)
                directory = store.work(
                    "update", current_end.isoformat(), boundary.isoformat()
                )
            current, delivered = _deliver_window(
                store, current, start, boundary, directory, downloader, cancelled
            )
            published.update(delivered)
            current_end = boundary
        # Only a fully delivered window advances the checkpoint. Keep the bounds
        # observed under this lock, including when resuming a partial catch-up.
        return {
            "stale": False,
            "records": published,
            "news_window": {
                "origin": current["origin"],
                "through": current["through"],
                "sources": list(MAJOR_NEWS_SOURCES),
            },
        }
