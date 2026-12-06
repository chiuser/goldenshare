from contextlib import nullcontext
from datetime import datetime
import json
from types import SimpleNamespace

from sqlalchemy import create_engine, text

from src.app.runtime.news_intelligence.scheduled_shadow import ShadowLedger
from src.biz.queries.wealth.news_intelligence.live_shadow_query import count_cctv, read_new_articles
from src.scripts import news_intelligence_live_shadow as live


def when(value):
    return datetime.fromisoformat(value + "+08:00")


def test_live_query_projects_both_sources_and_rescans_a_late_identity():
    engine = create_engine("sqlite://")
    with engine.begin() as db:
        db.exec_driver_sql("ATTACH DATABASE ':memory:' AS core_serving_light")
        for table, ts in (("news", "news_time"), ("major_news", "pub_time")):
            db.exec_driver_sql(f"CREATE TABLE core_serving_light.{table} "
                               f"(row_key_hash TEXT, {ts} TIMESTAMP, src TEXT, title TEXT, content TEXT)")
        db.exec_driver_sql("CREATE TABLE core_serving_light.cctv_news (date DATE)")
        db.exec_driver_sql("ALTER TABLE core_serving_light.major_news ADD COLUMN url TEXT")
        db.exec_driver_sql("INSERT INTO core_serving_light.cctv_news VALUES ('2026-12-06')")
        db.execute(text("INSERT INTO core_serving_light.news VALUES "
                        "('n1', :in_window, '新浪', '快讯', '已确认正文'), "
                        "('n2', :boundary, '新浪', '下个时段', '正文')"),
                   {"in_window": when("2026-12-06T00:01"), "boundary": when("2026-12-06T00:15")})
        db.execute(text("INSERT INTO core_serving_light.major_news VALUES "
                        "('n1', :in_window, '新华社', '通讯', '通讯正文', 'https://www.news.cn/story.html')"),
                   {"in_window": when("2026-12-06T00:02")})
        start, end = when("2026-12-06T00:00"), when("2026-12-06T00:15")
        first, counts = read_new_articles(db, start, end, set())
        assert [row["id"] for row in first] == ["news:n1", "major_news:n1"]
        assert first[0]["body"] == "已确认正文"
        assert first[0]["original_url"] is None
        assert first[1]["original_url"] == "https://www.news.cn/story.html"
        assert counts == {"news": 1, "major_news": 1}
        db.execute(text("INSERT INTO core_serving_light.news VALUES "
                        "('late', :early, '央媒', '迟到稿', '仍归原时段')"),
                   {"early": when("2026-12-06T00:00")})
        later, counts = read_new_articles(db, start, end, {row["id"] for row in first})
        assert [row["id"] for row in later] == ["news:late"]
        assert counts == {"news": 2, "major_news": 1}
        assert count_cctv(db, start.date()) == 1


def test_active_window_uses_previous_night_without_reading_before_start():
    end = live.quarter_end(when("2026-12-06T00:15:42"))
    assert end == when("2026-12-06T00:15")
    assert live.scan_start(end, when("2026-12-03T20:00")) == when("2026-12-05T22:00")
    assert live.scan_start(end, when("2026-12-06T00:00")) == when("2026-12-06T00:00")


def test_empty_real_batch_registers_once_and_does_not_start_qwen(tmp_path, monkeypatch):
    ledger = ShadowLedger(tmp_path / "schedule.sqlite3")
    args = SimpleNamespace(output=tmp_path, database_env=tmp_path / "unused")
    monkeypatch.setattr(live, "readonly", lambda _: nullcontext(None))
    calls = []

    def read(_, start, end, seen):
        calls.append((start, end, seen))
        return [], {"news": 0, "major_news": 0}

    def no_qwen(*_):
        raise AssertionError("空批启动了模型")

    monkeypatch.setattr(live, "read_new_articles", read)
    monkeypatch.setattr(live, "run_frozen", no_qwen)
    now = when("2026-12-06T00:15:01")
    assert not live.screen(args, ledger, now)["model_started"]
    assert not live.screen(args, ledger, now)["model_started"]
    assert calls == [(when("2026-12-06T00:00"), when("2026-12-06T00:15"), set())]
    assert ledger.report()["batches"][0]["status"] == "COMPLETE"
    assert not ledger.report()["attempts"]


def test_frozen_input_can_be_restored_after_local_ledger_commit(tmp_path, monkeypatch):
    from hashlib import sha256

    ledger = ShadowLedger(tmp_path / "schedule.sqlite3")
    args = SimpleNamespace(output=tmp_path)
    start, end = when("2026-12-06T00:00"), when("2026-12-06T00:15")
    rows = [{"id": "news:stable", "published_at": "2026-12-06T00:02:00+08:00"}]
    body = json.dumps(rows).encode()
    checksum = sha256(body).hexdigest()
    ledger.stage_live_input(end, checksum, body, rows, {"news": 1})
    path, digest, counts = live.materialize(args, ledger, start, end)
    assert path.read_bytes() == body and digest == checksum and counts == {"news": 1}
    assert ledger.read_live_input(end)[1] is None
    assert ledger.seen_live(start, end) == {"news:stable"}
