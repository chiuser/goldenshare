from dataclasses import replace
from datetime import datetime
import json

import pytest

from src.biz.services.wealth.news_intelligence.feishu_card import (
    NewsCardItem,
    build_digest_card,
    build_instant_card,
)
from src.scripts import news_intelligence_feishu_cards


def news(title, published_at, urgency="IMPORTANT"):
    return NewsCardItem(
        title=title, published_at=datetime.fromisoformat(published_at), source="新浪财经",
        original_url="https://example.com/release", urgency=urgency, link_label="公告原文",
        summary="已发布正式公告。", attribution="转引公司正式公告",
    )


@pytest.mark.parametrize(("urgency", "label", "color"), [
    ("IMPORTANT", "重要", "orange"), ("MUST_READ", "必看", "red"),
])
def test_instant_places_news_time_in_header(urgency, label, color):
    item = news("公司正式公布消息", "2026-12-02T09:21:06+00:00", urgency)
    payload = build_instant_card(item, historical_test=True)
    card = payload["card"]
    assert (payload["msg_type"], card["schema"]) == ("interactive", "2.0")
    assert card["header"]["title"]["content"] == f"即时播报｜{label}新闻"
    assert card["header"]["template"] == color
    assert card["header"]["subtitle"]["content"] == "2026-12-02 17:21:06 · 北京时间"
    assert card["header"]["text_tag_list"][0]["text"]["content"] == "历史样本测试"
    assert card["body"]["elements"][2]["content"] == "新浪财经 · 转引公司正式公告"
    assert card["body"]["elements"][3]["behaviors"] == [
        {"type": "open_url", "default_url": "https://example.com/release"}
    ]


def test_digest_displays_time_then_source_and_link_and_keeps_input_order_within_rank():
    items = [
        news("首条重要", "2026-12-02T17:25:19+08:00"),
        news("必看政策", "2026-12-02T17:22:48+08:00", "MUST_READ"),
        news("第二条重要", "2026-12-02T17:21:06+08:00"),
    ]
    card = build_digest_card(
        items, title="晚间重点新闻播报", start_at=datetime.fromisoformat("2026-12-02T17:15:00+08:00"),
        end_at=datetime.fromisoformat("2026-12-02T17:30:00+08:00"),
    )["card"]
    assert card["header"]["template"] == "blue"
    assert card["header"]["subtitle"]["content"] == "12 月 2 日 · 17:15–17:30 · 北京时间"
    assert "text_tag_list" not in card["header"]
    assert [part["tag"] for part in card["body"]["elements"]] == ["markdown", "hr", "markdown", "hr", "markdown"]
    blocks = [part["content"].split("<br>") for part in card["body"]["elements"][::2]]
    assert [section[0].rsplit(" **", 1)[1] for section in blocks] == [
        "必看政策**", "首条重要**", "第二条重要**",
    ]
    assert [section[1] for section in blocks] == [
        "2026-12-02 17:22:48", "2026-12-02 17:25:19", "2026-12-02 17:21:06",
    ]
    assert all(section[2] == "新浪财经 · [公告原文](https://example.com/release)" for section in blocks)


def test_cross_midnight_digest_retains_dates_and_excludes_the_right_boundary():
    start_at = datetime.fromisoformat("2026-12-01T14:00:00+00:00")
    end_at = datetime.fromisoformat("2026-12-02T00:00:00+00:00")
    card = build_digest_card(
        [news("普通重点事实", "2026-12-02T00:00:01+08:00", "REGULAR")],
        title="昨夜今晨重点新闻", start_at=start_at, end_at=end_at,
    )["card"]
    assert card["header"]["subtitle"]["content"] == "2026-12-01 22:00–2026-12-02 08:00 · 北京时间"
    assert card["body"]["elements"][0]["content"].startswith("**普通重点事实**<br>2026-12-02 00:00:01")
    with pytest.raises(ValueError, match="超出简报窗口"):
        build_digest_card(
            [news("下一档报道", "2026-12-02T08:00:00+08:00")],
            title="昨夜今晨重点新闻", start_at=start_at, end_at=end_at,
        )


def test_digest_limits_the_card_to_fifteen_events_after_sorting():
    ordinary = [news(f"重点 {index}", "2026-12-02T17:20:00+08:00", "REGULAR") for index in range(15)]
    important = news("本档必看", "2026-12-02T17:21:06+08:00", "MUST_READ")
    card = build_digest_card(
        ordinary + [important], title="晚间重点新闻播报",
        start_at=datetime.fromisoformat("2026-12-02T17:15:00+08:00"),
        end_at=datetime.fromisoformat("2026-12-02T17:30:00+08:00"),
    )["card"]
    rows = [element["content"] for element in card["body"]["elements"] if element["tag"] == "markdown"]
    assert len(rows) == 15
    assert "本档必看" in rows[0]
    assert all("重点 14" not in row for row in rows)


def test_time_without_timezone_cannot_be_displayed_as_beijing_time():
    with pytest.raises(ValueError, match="必须包含时区"):
        news("原消息", "2026-12-02T17:21:06")


def test_grouped_digest_keeps_sources_and_distinct_progress_with_a_shared_subject():
    stamp = "2026-12-02T17:20:00+08:00"
    items = [
        replace(news("重要政策正式公布", stamp, "MUST_READ"), category="国家政策", subject="国务院"),
        replace(news("沙特联军宣布行动已开始", stamp), category="战争军事", subject="沙特方面"),
        replace(news("胡塞武装发表领空警告", stamp), category="战争军事", subject="胡塞武装"),
        replace(news("胡塞武装称一处设施遭沙特空袭", stamp), category="战争军事", subject="沙特方面",
                attribution="胡塞武装说法", original_url=None),
        replace(news("仍在核对行动主体的消息", stamp), category="战争军事", subject=""),
    ]
    args = {"title": "晚间重点新闻播报", "start_at": datetime.fromisoformat("2026-12-02T17:15:00+08:00"),
            "end_at": datetime.fromisoformat("2026-12-02T17:30:00+08:00")}
    card = build_digest_card(items, historical_test=True, **args)["card"]
    parts = [element["content"] for element in card["body"]["elements"] if "content" in element]
    assert parts[:2] == ["**国家政策**", "**国务院**"]
    assert "必看" in parts[2] and "重要政策正式公布" in parts[2]
    assert parts.count("**沙特方面**") == 1
    assert "宣布行动已开始" in parts[5]
    assert "胡塞武装称一处设施遭沙特空袭" in parts[6] and "胡塞武装说法" in parts[6]
    assert "查看原文" not in parts[6]
    assert "仍在核对行动主体的消息" in parts[-1]
    with pytest.raises(ValueError, match="正式卡片"):
        build_digest_card(items, **args)


def test_replay_entry_reads_timestamp_and_source_from_matching_pending_event(tmp_path, monkeypatch, capsys):
    key = '["ANNOUNCEMENT", "PUBLISHED", "company"]'
    pending = tmp_path / "pending.json"
    pending.write_text(json.dumps({key: {
        "status": "PENDING_ONLY", "published_at": "2026-12-02T17:21:06+08:00", "source": "sina",
        "event": {"urgency": "IMPORTANT", "confirmation": "报道引用公司公告"},
    }}), encoding="utf-8")
    request = tmp_path / "card-request.json"
    data = {
        "digest_title": "晚间重点新闻播报", "start_at": "2026-12-02T17:15:00+08:00",
        "end_at": "2026-12-02T17:30:00+08:00", "instant_event_key": key,
        "items": [{"event_key": key, "title": "公司发布正式公告", "original_url": "https://example.com/a"}],
    }
    request.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["cards", "--pending", str(pending), "--request", str(request)])
    news_intelligence_feishu_cards.main()
    cards = json.loads(capsys.readouterr().out)
    assert cards["instant"]["card"]["header"]["subtitle"]["content"] == "2026-12-02 17:21:06 · 北京时间"
    assert cards["digest"]["card"]["body"]["elements"][0]["content"].endswith(
        "<br>2026-12-02 17:21:06<br>新浪财经 · [查看原文](https://example.com/a)"
    )
    data["items"][0]["event_key"] = "another-event"
    request.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SystemExit) as failed:
        news_intelligence_feishu_cards.main()
    assert failed.value.code == 2
    assert not capsys.readouterr().out
