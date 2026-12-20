import json
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.app.auth.dependencies import get_current_user
from src.app.dependencies import get_db_session
from src.app.exceptions import install_exception_handlers
from src.app.runtime import data_audit
from src.app.runtime.announcement_archive_lifespan import install_data_center
from src.biz.api.wealth.data_center import home
from src.biz.services.wealth.data_center.data_audit import DataAuditReader
from src.foundation.config.settings import Settings

ROOT = "/api/v1/wealth/data-center"
DAY = "2026-11-20"
RUN = str(uuid4())
AUDIT = ROOT + "/data-audit"
RAW = f"{AUDIT}/days/{DAY}/assets/raw_tushare_dc_index"
SILVER = f"{AUDIT}/days/{DAY}/assets/silver_dc_index"
CONFIRM = "daily_data_audit_board_confirm_job"
RECHECK = "daily_data_audit_board_recheck_job"
VERSION = "review-20"
RECHECK_RUN = str(uuid4())
CONFIRM_RUN = str(uuid4())
RAW_RUN = str(uuid4())
DEADLINE = "2026-11-21T01:00:00+08:00"


def _native_run(run_id, job, status, *, day=DAY, version=VERSION):
    return {
        "runId": run_id, "jobName": job, "status": status,
        "tags": [{"key": "audit/business_date", "value": day}, {"key": "audit/review_version", "value": version}],
        "runConfig": {"ops": {"recheck_dc_index": {"config": {"deadline": DEADLINE}}}},
    }


@pytest.fixture
def summary():
    return {
        "schema_version": 1, "business_date": DAY,
        "observed_at": "2026-11-21T00:12:00+08:00",
        "generated_at": "2026-11-21T00:12:01+08:00",
        "summary": {"complete": 0, "gap": 1, "pending": 0, "not_applicable": 0},
        "rows": [{
            "dataset_name": "ETF 日线行情", "scope": {"asset_key": "silver_etf_daily"},
            "version": {"target_version": "test-etf-content-id", "inputs": [], "rule_version": "test"},
            "update": {"status": "updated"},
            "completeness": {
                "status": "gap", "reason": {"code": "coverage_gap", "message": "缺两只"},
                "checked_at": None, "components": [], "missing_count": 2, "evidence": [],
            },
        }],
    }


def test_local_api_pins_details_and_only_reads_a_summary(monkeypatch, summary):
    requests = []

    def respond(request):
        assert str(request.url) == "http://127.0.0.1:3000/graphql"
        payload = json.loads(request.content)
        requests.append(payload)
        if "runsOrError" in payload["query"]:
            filters = payload["variables"]["filter"]
            expected_tags = [{"key": "audit/business_date", "value": DAY}]
            valid = filters["tags"] == expected_tags and filters.get("runIds", [RUN]) == [RUN]
            assert filters["pipelineName"] == "daily_data_audit_summary_job"
            assert filters["statuses"] == ["SUCCESS"]
            return httpx.Response(200, json={"data": {"runsOrError": {
                "__typename": "Runs", "results": [{"runId": RUN}] if valid else [],
            }}})
        assert payload["variables"] == {"id": RUN}
        return httpx.Response(200, json={"data": {"logsForRun": {"events": [{
            "stepKey": "generate_data_audit_summary", "metadataEntries": [
                {"label": "data_audit_summary", "jsonString": json.dumps(summary)},
            ],
        }]}}})

    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        monkeypatch.setattr(data_audit, "DataAuditReader", lambda _client: DataAuditReader(transport))
        app = FastAPI()
        data_audit.install_data_audit(app, Settings(APP_ENV="local", WEALTH_LOCAL_DATA_AUDIT_ENABLED=True))
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(is_admin=False)
        with TestClient(app) as client:
            path = f"{ROOT}/data-audit/days/{DAY}"
            day = client.get(path).json()
            assert day["summary"] == summary["summary"]
            assert day["summary_run_id"] == RUN
            assert day["rows"][0]["update"]["status"] == "updated"
            assert day["rows"][0]["completeness"]["status"] == "gap"
            assert "evidence" not in day["rows"][0]["completeness"]
            assert len(requests) == 2
            detail = client.get(f"{path}/assets/silver_etf_daily", params={"summary_run_id": RUN})
            assert detail.json()["completeness"]["missing_count"] == 2
            assert requests[2]["variables"]["filter"]["runIds"] == [RUN]
            assert client.get(f"{path}/assets/silver_etf_daily", params={"summary_run_id": str(uuid4())}).status_code == 404
            assert client.get(f"{ROOT}/data-audit/days/2026-11-18").json()["state"] == "not_generated"
            assert client.post(path, json={}).status_code == 405


def test_latest_audit_attempt_is_admin_only_and_does_not_replace_available_report(monkeypatch, summary):
    requests = []
    available = False

    def respond(request):
        payload = json.loads(request.content)
        requests.append(payload)
        query = payload["query"]
        variables = payload["variables"]
        if "DataAuditSummaryRecord" in query:
            assert variables == {"id": RUN}
            return _graphql({"logsForRun": {"events": [_output(
                "generate_data_audit_summary", "data_audit_summary", summary,
            )]}})
        filters = variables["filter"]
        assert filters["pipelineName"] == "daily_data_audit_summary_job"
        assert filters["tags"] == [{"key": "audit/business_date", "value": DAY}]
        if "LatestAuditAttempt" in query:
            assert "statuses" not in filters
            results = [{"runId": RECHECK_RUN, "status": "FAILURE" if available else "QUEUED",
                        "startTime": 1795191000 if available else None, "endTime": None}]
        else:
            assert "DataAuditSummaryRun" in query
            assert filters["statuses"] == ["SUCCESS"]
            results = [{"runId": RUN}] if available else []
        return _graphql({"runsOrError": {"__typename": "Runs", "results": results}})

    user = SimpleNamespace(is_admin=False)
    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        monkeypatch.setattr(data_audit, "DataAuditReader", lambda _client: DataAuditReader(transport))
        app = FastAPI()
        install_exception_handlers(app)
        data_audit.install_data_audit(app, Settings(APP_ENV="local", WEALTH_LOCAL_DATA_AUDIT_ENABLED=True))
        app.dependency_overrides[get_current_user] = lambda: user
        path = f"{AUDIT}/days/{DAY}/summary-run"
        with TestClient(app) as client:
            assert client.get(path).status_code == 403
            assert not requests
            user.is_admin = True
            queued = client.get(path).json()
            assert queued == {
                "business_date": DAY, "state": "not_generated", "summary_run_id": None, "generated_at": None,
                "latest_run": {"run_id": RECHECK_RUN, "status": "QUEUED", "started_at": None, "finished_at": None},
            }
            assert len(requests) == 2
            available = True
            refreshed = client.get(path).json()
            assert refreshed["state"] == "ready"
            assert refreshed["summary_run_id"] == RUN
            assert refreshed["latest_run"]["status"] == "FAILURE"
            assert refreshed["latest_run"]["started_at"] == "2026-11-20T16:10:00+00:00"
            assert len(requests) == 5


@pytest.mark.parametrize(("env", "enabled", "exposed"), [
    ("local", True, True), ("dev", True, True), ("dev", False, False), ("prod", True, False),
])
def test_feature_flag_controls_card_authenticated_routes_and_production(monkeypatch, env, enabled, exposed):
    settings = Settings(APP_ENV=env, WEALTH_LOCAL_DATA_AUDIT_ENABLED=enabled)
    monkeypatch.setattr(home, "get_settings", lambda: settings)
    app = FastAPI()
    install_exception_handlers(app)
    app.include_router(home.router, prefix="/api/v1")
    data_audit.install_data_audit(app, settings)
    app.dependency_overrides[get_db_session] = lambda: None
    with TestClient(app) as client:
        modules = client.get(ROOT + "/modules").json()["modules"]
        assert any(card["moduleKey"] == "data-audit" for card in modules) is exposed
        expected = 401 if exposed else 404
        assert client.get(f"{AUDIT}/days/{DAY}").status_code == expected
        assert client.get(f"{AUDIT}/days/{DAY}/assets/raw_tushare_adj_factor").status_code == expected
        assert client.get(f"{AUDIT}/days/{DAY}/summary-run").status_code == expected
        assert client.get(RAW + "/board-standard").status_code == expected
        assert client.get(f"{AUDIT}/runs/{RECHECK_RUN}").status_code == expected
        for action in ("board-confirm", "board-recheck"):
            assert client.post(f"{RAW}/{action}", json={"review_version": VERSION}).status_code == expected


def test_unreachable_dg_is_not_an_empty_summary():
    def respond(request):
        raise httpx.ConnectError("DG offline", request=request)

    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        reader = DataAuditReader(transport)
        result = reader.read(date.fromisoformat(DAY))
        assert result["state"] == "unavailable"
        assert result["summary"] is None
        assert reader.summary_run(date.fromisoformat(DAY))["latest_run"] is None


def test_prod_direct_page_obeys_the_same_flag(monkeypatch):
    import importlib

    web = importlib.import_module("src.app.web.app")
    settings = Settings(APP_ENV="prod", WEALTH_LOCAL_DATA_AUDIT_ENABLED=True)
    monkeypatch.setattr(web, "get_settings", lambda: settings)
    client = TestClient(web.app)
    response = client.get("/wealth/data-center/data-audit", headers={"host": "localhost"})
    assert response.status_code == 404


@pytest.fixture
def boards(monkeypatch, summary):
    old = {"category": "概念板块", "code": "BK0001.DC", "name": "历史板块"}
    new = {"category": "概念板块", "code": "BK0002.DC", "name": "新板块"}
    review = {
        "business_date": DAY, "review_version": VERSION, "raw_run_id": RAW_RUN,
        "state": "pending", "reason": "manual_review", "can_confirm": True,
        "reference": {"business_date": "2026-11-19", "version": "standard-19", "boards": [old]},
        "current": [new], "added": [new], "removed": [old], "standard": None, "recheck": None,
    }
    for key in ("raw_tushare_dc_index", "silver_dc_index"):
        summary["rows"].append({
            **summary["rows"][0], "scope": {"asset_key": key},
            **({"board_review": review} if key == "raw_tushare_dc_index" else {}),
        })
    runs, outputs, requests = {}, {}, []

    def respond(request):
        assert str(request.url) == "http://127.0.0.1:3000/graphql"
        payload = json.loads(request.content)
        requests.append(payload)
        variables = payload["variables"]
        query = payload["query"]
        if "query DataAuditSummaryRun" in query:
            assert variables["filter"]["pipelineName"] == "daily_data_audit_summary_job"
            return _graphql({"runsOrError": {"__typename": "Runs", "results": [{"runId": RUN}]}})
        if "query DataAuditSummaryRecord" in query:
            assert variables == {"id": RUN}
            return _graphql({"logsForRun": {"events": [{
                "stepKey": "generate_data_audit_summary",
                "metadataEntries": [{"label": "data_audit_summary", "jsonString": json.dumps(summary)}],
            }]}})
        if "query DataAuditBoardRuns" in query:
            assert {variables["confirm"]["pipelineName"], variables["recheck"]["pipelineName"]} == {CONFIRM, RECHECK}
            response = {}
            for name, filters in variables.items():
                assert filters["tags"] == [
                    {"key": "audit/business_date", "value": DAY}, {"key": "audit/review_version", "value": VERSION},
                ]
                matches = [run for run in reversed(list(runs.values())) if run["jobName"] == filters["pipelineName"]
                           and run["status"] in filters["statuses"] and run["tags"] == filters["tags"]]
                response[name] = {"__typename": "Runs", "results": matches[:1]}
            return _graphql(response)
        if "query DataAuditBoardRun(" in query:
            run = runs.get(variables["id"])
            return _graphql({"runOrError": {"__typename": "Run", **run} if run else {"__typename": "RunNotFoundError"}})
        if "query DataAuditBoardOutput" in query:
            run_id = variables["id"]
            event = outputs[run_id]
            log = {"__typename": "EventConnection", "hasMore": False, "cursor": "end", "events": [event]}
            if variables["cursor"] is None and run_id == RECHECK_RUN:
                log.update(hasMore=True, cursor="page-1", events=[{"stepKey": "irrelevant"}])
            return _graphql({"logsForRun": log})
        assert "mutation DataAuditBoardLaunch" in query
        params = variables["executionParams"]
        job = params["selector"]["jobName"]
        run_id = RECHECK_RUN if job == RECHECK else CONFIRM_RUN
        run = _native_run(run_id, job, "QUEUED")
        run["runConfig"] = params["runConfigData"]
        runs[run_id] = run
        return _graphql({"launchRun": {"__typename": "LaunchRunSuccess", "run": run}})

    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        monkeypatch.setattr(data_audit, "DataAuditReader", lambda _client: DataAuditReader(transport))
        app = FastAPI()
        install_exception_handlers(app)
        install_data_center(app)
        data_audit.install_data_audit(app, Settings(APP_ENV="local", WEALTH_LOCAL_DATA_AUDIT_ENABLED=True))
        user = SimpleNamespace(id=23, is_admin=True)
        app.dependency_overrides[get_current_user] = lambda: user
        with TestClient(app) as client:
            yield SimpleNamespace(client=client, user=user, review=review, runs=runs, outputs=outputs, requests=requests)


def _graphql(data):
    return httpx.Response(200, json={"data": data})


def _output(step, label, result):
    return {"stepKey": step, "metadataEntries": [{"label": label, "jsonString": json.dumps(result)}]}


def test_board_review_uses_raw_summary_and_keeps_board_payload_off_existing_gets(boards):
    assert boards.client.get(RAW + "/board-standard").json() == boards.review
    assert boards.client.get(SILVER + "/board-standard").json() == {**boards.review, "can_confirm": False}
    assert "board_review" not in boards.client.get(RAW).json()
    daily = boards.client.get(f"{AUDIT}/days/{DAY}").json()
    assert daily["can_operate"] is True
    assert all("board_review" not in row for row in daily["rows"])
    assert boards.client.get(RAW.replace("raw_tushare_dc_index", "unknown") + "/board-standard").status_code == 404


def test_recheck_submit_poll_and_immediate_same_version_result(boards):
    path = RAW + "/board-recheck"
    start = datetime.now(UTC)
    response = boards.client.post(path, json={"review_version": VERSION})
    assert response.status_code == 202
    queued = response.json()
    expires_at = datetime.fromisoformat(queued["deadline"])
    window = timedelta(seconds=600)
    assert start + window <= expires_at <= datetime.now(UTC) + window
    assert queued == {"run_id": RECHECK_RUN, "status": "QUEUED", "deadline": queued["deadline"]}
    assert boards.requests[-1]["variables"]["executionParams"] == {
        "selector": {"repositoryLocationName": "orchestrator", "repositoryName": "__repository__", "jobName": RECHECK},
        "runConfigData": {"ops": {"recheck_dc_index": {"config": {
            "business_date": DAY, "review_version": VERSION, "requested_by": "23",
            "retry_run_id": None, "deadline": queued["deadline"],
        }}}},
        "executionMetadata": {"tags": [
            {"key": "audit/business_date", "value": DAY}, {"key": "audit/review_version", "value": VERSION},
        ]},
    }
    assert boards.client.get(f"{AUDIT}/runs/{RECHECK_RUN}").json() == {
        **queued, "business_date": DAY, "review_version": VERSION, "job_name": RECHECK, "result": None, "error": None,
    }
    assert boards.client.post(path, json={"review_version": VERSION}).json() == queued
    assert boards.client.post(RAW + "/board-confirm", json={"review_version": VERSION}).status_code == 409
    result = {"business_date": DAY, "review_version": VERSION, "run_id": RECHECK_RUN, "has_confirmed_gap": True, "results": [
        {"code": "BK0001.DC", "classification": {"status": "success"}, "member": {"status": "not_returned"}},
    ]}
    boards.runs[RECHECK_RUN]["status"] = "SUCCESS"
    boards.outputs[RECHECK_RUN] = _output("recheck_dc_index", "dc_index_recheck", result)
    polled = boards.client.get(f"{AUDIT}/runs/{RECHECK_RUN}").json()
    assert polled["status"] == "SUCCESS"
    assert polled["result"] == result
    assert boards.client.get(RAW + "/board-standard").json() == {
        **boards.review, "recheck": result, "reason": "confirmed_source_gap", "can_confirm": False,
    }
    blocked = boards.client.post(RAW + "/board-confirm", json={"review_version": VERSION})
    assert (blocked.status_code, blocked.json()["code"]) == (409, "board_confirmed_gap")
    assert sum("mutation" in x["query"] for x in boards.requests) == 1

    # DG saves the new source result before the daily summary refreshes.
    boards.review.update(reason="confirmed_source_gap", recheck=result, can_confirm=False)
    cleared_run_id = "00000000-0000-0000-0000-000000000004"
    cleared = {**result, "run_id": cleared_run_id, "has_confirmed_gap": False, "results": [{
        "code": "BK0001.DC", "classification": {"status": "not_returned"},
        "member": {"status": "not_returned"},
    }]}
    boards.runs[cleared_run_id] = {**boards.runs[RECHECK_RUN], "runId": cleared_run_id}
    boards.outputs[cleared_run_id] = _output("recheck_dc_index", "dc_index_recheck", cleared)
    assert boards.client.get(RAW + "/board-standard").json() == {
        **boards.review, "recheck": cleared, "reason": "manual_review", "can_confirm": True,
    }


def test_confirm_returns_standard_before_summary_refresh_and_blocks_second_confirmation(boards):
    response = boards.client.post(RAW + "/board-confirm", json={"review_version": VERSION})
    assert response.status_code == 202
    assert response.json() == {"run_id": CONFIRM_RUN, "status": "QUEUED"}
    params = boards.requests[-1]["variables"]["executionParams"]
    assert params["selector"]["jobName"] == CONFIRM
    assert params["runConfigData"] == {"ops": {"save_dc_index_standard": {"config": {
        "business_date": DAY, "review_version": VERSION, "requested_by": "23",
    }}}}
    standard = {
        "business_date": DAY, "review_version": VERSION, "raw_run_id": RAW_RUN,
        "reference_version": "standard-19", "boards": boards.review["current"], "version": CONFIRM_RUN,
    }
    boards.runs[CONFIRM_RUN]["status"] = "SUCCESS"
    boards.outputs[CONFIRM_RUN] = _output("save_dc_index_standard", "dc_index_standard", standard)
    assert boards.client.get(SILVER + "/board-standard").json() == {
        **boards.review, "standard": standard, "state": "ready", "reason": None, "can_confirm": False,
    }
    assert boards.client.get(f"{AUDIT}/runs/{CONFIRM_RUN}").json()["result"] == standard
    assert boards.client.post(RAW + "/board-confirm", json={"review_version": VERSION}).status_code == 409


@pytest.mark.parametrize(("action", "step"), [
    ("board-confirm", "save_dc_index_standard"), ("board-recheck", "recheck_dc_index"),
])
def test_history_candidate_passes_its_verified_version_to_dg(boards, action, step):
    boards.review["used_history"] = True
    response = boards.client.post(RAW + f"/{action}", json={"review_version": VERSION})
    assert response.status_code == 202
    config = boards.requests[-1]["variables"]["executionParams"]["runConfigData"]["ops"][step]["config"]
    assert config["use_history"] is True
    assert (config["business_date"], config["review_version"]) == (DAY, VERSION)


def test_board_operation_permissions_scope_and_retry_identity(boards):
    boards.user.is_admin = False
    assert boards.client.get(RAW + "/board-standard").status_code == 200
    assert boards.client.get(f"{AUDIT}/days/{DAY}").json()["can_operate"] is False
    request_count = len(boards.requests)
    assert boards.client.post(RAW + "/board-confirm", json={"review_version": VERSION}).status_code == 403
    assert boards.client.post(RAW + "/board-recheck", json={"review_version": VERSION}).status_code == 403
    assert boards.client.get(f"{AUDIT}/runs/{CONFIRM_RUN}").status_code == 403
    assert len(boards.requests) == request_count

    boards.user.is_admin = True
    assert boards.client.post(SILVER + "/board-confirm", json={"review_version": VERSION}).status_code == 422
    assert boards.client.post(RAW + "/board-confirm", json={"review_version": "old-version"}).status_code == 409
    assert boards.client.post(RAW + "/board-recheck", json={"review_version": VERSION, "codes": ["BK0003.DC"]}).status_code == 422
    assert boards.client.post(RAW.replace(DAY, "invalid") + "/board-confirm", json={"review_version": VERSION}).status_code == 422
    assert boards.client.get(f"{AUDIT}/runs/{RECHECK_RUN}").status_code == 404
    boards.runs[RUN] = _native_run(RUN, "daily_data_audit_summary_job", "SUCCESS")
    assert boards.client.get(f"{AUDIT}/runs/{RUN}").status_code == 404

    retry_path = RAW + "/board-recheck"
    old_run = str(uuid4())
    retry = {"review_version": VERSION, "retry_run_id": old_run}
    boards.runs[old_run] = _native_run(old_run, RECHECK, "FAILURE", day="2026-11-19")
    assert boards.client.post(retry_path, json=retry).status_code == 422
    boards.runs[old_run] = _native_run(old_run, RECHECK, "QUEUED")
    assert boards.client.post(retry_path, json=retry).status_code == 409
    assert not any("mutation" in x["query"] for x in boards.requests)
    boards.runs[old_run]["status"] = "FAILURE"
    assert boards.client.get(f"{AUDIT}/runs/{old_run}").json()["error"]["code"] == "board_run_failed"
    assert boards.client.post(retry_path, json=retry).status_code == 409
    boards.runs[old_run]["status"] = "SUCCESS"
    boards.outputs[old_run] = _output("recheck_dc_index", "dc_index_recheck", {
        "business_date": DAY, "review_version": VERSION, "run_id": old_run, "has_confirmed_gap": False,
        "results": [{"code": "BK0001.DC", "classification": {"status": "failed"}, "member": {"status": "not_returned"}}],
    })
    assert boards.client.post(retry_path, json=retry).status_code == 202
    config = boards.requests[-1]["variables"]["executionParams"]["runConfigData"]["ops"]["recheck_dc_index"]["config"]
    assert config["retry_run_id"] == old_run


def test_board_output_with_wrong_version_cannot_be_published_as_current(boards):
    boards.runs[RECHECK_RUN] = _native_run(RECHECK_RUN, RECHECK, "SUCCESS")
    boards.outputs[RECHECK_RUN] = _output("recheck_dc_index", "dc_index_recheck", {
        "business_date": DAY, "review_version": "wrong-version", "run_id": RECHECK_RUN,
        "results": [], "has_confirmed_gap": False,
    })
    assert boards.client.get(f"{AUDIT}/runs/{RECHECK_RUN}").status_code == 503
    assert boards.client.get(RAW + "/board-standard").status_code == 503
    assert boards.client.post(RAW + "/board-confirm", json={"review_version": VERSION}).status_code == 503
    assert not any("mutation" in x["query"] for x in boards.requests)


def test_missing_reference_is_readable_and_cannot_submit(boards):
    boards.review.update(review_version=None, reference=None, state="reference_missing", can_confirm=False)
    assert boards.client.get(RAW + "/board-standard").json() == boards.review
    assert boards.client.post(RAW + "/board-confirm", json={"review_version": VERSION}).status_code == 409
    assert all("DataAuditBoardRuns" not in x["query"] and "mutation" not in x["query"] for x in boards.requests)


def test_industry_change_alone_cannot_trigger_source_recheck(boards):
    for board in (*boards.review["added"], *boards.review["removed"]):
        board["category"] = "行业板块"
    assert boards.client.post(RAW + "/board-recheck", json={"review_version": VERSION}).status_code == 409
    assert not any("mutation" in x["query"] for x in boards.requests)


STOCK_LAYERS = ("raw_tushare_adj_factor", "silver_adj_factor")


@pytest.fixture
def revision():
    # LLD §23.6. Fields checked against both runs of the isolated revision
    # and summary jobs in test_daily_data_audit_adj_factor_revision.py.
    at = "2026-11-20T02:00:00+00:00"
    counts = {"different": 1, "corrected": 1, "review": 0, "repair_failed": 0, "recheck_pending": 1}
    scope = {"trade_date": "2026-11-18", "planned_dates": ["2026-11-19"]}
    result = {"raw": "changed", "silver": "changed", "file_status": "verified",
              "latest_status": "unverified", "failed_step": "recheck"}
    return {
        "version": 1, "business_date": DAY, "status": "incomplete", "observed_at": at,
        "last_attempt": {"processing_date": DAY, "planned_date": "2026-11-19", "status": "FAILURE",
                         "failed_step": "recheck", "at": at, "run_id": "private-run"},
        "totals": {**counts, "extra": "private-count"},
        "current": [{**scope, **result, **counts, "processing_dates": [DAY], "last_processed_at": at,
                     "reason": "recheck", "retained": 0, "source_value": "private-source",
                     "history": [{**result, "processed_at": at, "processing_date": DAY, "confirmed": True,
                                  "manual": False, "planned_dates": scope["planned_dates"], "path": "private-path"}]}],
        "pending": [{**scope, "first_seen": at, "last_processed_at": at, "count": 1,
                     "reasons": ["value"], "next_steps": ["recheck"], "decision": "private-decision"}],
        "notifications": [{"kind": "private-notice"}], "evidence": {"confirmed": "private-signature"},
    }


@pytest.fixture
def audit_versions(monkeypatch, summary):
    # Only the DG transport and login identity are substituted. Exercise the
    # installed local routes and the actual DataAuditReader and version filters.
    requests = []
    template = summary["rows"][0]
    summary["rows"] += [
        {**template, "scope": {"asset_key": key}, "adj_factor_revision": "private-row"}
        for key in (*STOCK_LAYERS, "silver_etf_adj_factor")
    ]
    versions = {RUN: summary}

    def respond(request):
        payload = json.loads(request.content)
        variables = payload["variables"]
        requests.append((variables, request.extensions["timeout"]["read"]))
        if "filter" in variables:
            filters = variables["filter"]
            assert filters["tags"] == [{"key": "audit/business_date", "value": DAY}]
            assert filters["pipelineName"] == "daily_data_audit_summary_job" and filters["statuses"] == ["SUCCESS"]
            selected, = filters.get("runIds", [next(reversed(versions))])
            rows = [{"runId": selected}] if selected in versions else []
            return _graphql({"runsOrError": {"__typename": "Runs", "results": rows}})
        saved = versions[variables["id"]]
        return _graphql({"logsForRun": {"events": [_output("generate_data_audit_summary", "data_audit_summary", saved)]}})

    with httpx.Client(transport=httpx.MockTransport(respond)) as transport:
        monkeypatch.setattr(data_audit, "DataAuditReader", lambda _client: DataAuditReader(transport))
        app = FastAPI()
        data_audit.install_data_audit(app, Settings(APP_ENV="local", WEALTH_LOCAL_DATA_AUDIT_ENABLED=True))
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(is_admin=False)
        with TestClient(app) as client:
            yield client, versions, requests


def test_mapping_follow_up_is_pinned_with_the_original_pending_report(audit_versions):
    client, versions, requests = audit_versions
    report = versions[RUN]
    key = "silver_dc_concept_classification"
    entry = report["rows"][0]
    entry.update(scope={"asset_key": key}, dataset_name="东方财富概念板块分类映射", update={"status": "not_required"})
    entry["completeness"] = {
        **entry["completeness"], "status": "pending", "reason": {"code": "manual_review", "message": "当日缺两项"},
        "samples": [{"ts_code": "BK1683.DC"}, {"ts_code": "BK1771.DC"}],
    }
    report["summary"].update(gap=0, pending=1)
    path = f"{AUDIT}/days/{DAY}"
    assert "mapping_follow_up" not in client.get(path).json()["rows"][0]
    newer = str(uuid4())
    updated = json.loads(json.dumps(report))
    # Projection test for the optional row field defined in daily audit LLD §31.
    follow_up = {"status": "resolved", "message": "已全部解决", "remaining_codes": [],
                 "resolved_codes": ["BK1683.DC", "BK1771.DC"], "releases": []}
    updated["rows"][0]["mapping_follow_up"] = follow_up
    versions[newer] = updated
    latest = client.get(path).json()
    assert latest["rows"][0]["mapping_follow_up"] == follow_up
    assert latest["summary"]["pending"] == 1
    url = f"{path}/assets/{key}"
    detail = client.get(url, params={"summary_run_id": newer}).json()
    assert detail["mapping_follow_up"] == follow_up and detail["completeness"] == entry["completeness"]
    assert "mapping_follow_up" not in client.get(url, params={"summary_run_id": RUN}).json()
    assert len(requests) == 8


def test_stock_revision_is_public_once_and_both_layers_read_the_selected_version(audit_versions, revision):
    client, versions, requests = audit_versions
    versions[RUN]["adj_factor_revision"] = revision
    path = f"{AUDIT}/days/{DAY}"
    before = client.get(path).json()
    first = before["adj_factor_revision"]
    assert first["totals"] == {"different": 1, "corrected": 1, "review": 0, "repair_failed": 0, "recheck_pending": 1}
    assert first["current"][0]["history"][0]["latest_status"] == "unverified"
    assert first["pending"][0]["next_steps"] == ["recheck"]
    assert "private" not in json.dumps(before) and "notifications" not in first and "evidence" not in first
    assert all("adj_factor_revision" not in row for row in before["rows"])
    assert before["can_operate"] is False and before["summary"] == versions[RUN]["summary"]
    new = str(uuid4())
    later = json.loads(json.dumps(revision))
    verified_at = "2026-11-20T03:00:00+00:00"
    later.update(status="not_enabled", pending=[], observed_at="2026-11-21T00:00:00+08:00")
    later["last_attempt"].update(status="SUCCESS", at=verified_at, failed_step=None)
    later["totals"]["recheck_pending"] = 0
    day = later["current"][0]
    day.update(recheck_pending=0, latest_status="same", reason=None, failed_step=None, last_processed_at=verified_at)
    day["history"].append({**day["history"][0], "processed_at": verified_at, "latest_status": "same", "failed_step": None})
    versions[new] = {**versions[RUN], "adj_factor_revision": later}
    for layer in STOCK_LAYERS:
        detail = client.get(f"{path}/assets/{layer}", params={"summary_run_id": RUN}).json()
        assert detail["adj_factor_revision"] == first and "private" not in json.dumps(detail)
    assert len(requests) == 6
    for index in (0, 2, 4):
        assert requests[index + 1][0] == {"id": RUN}
        assert 0 < requests[index + 1][1] <= requests[index][1] <= 4
    latest = client.get(path).json()
    assert latest["summary_run_id"] == new and latest["adj_factor_revision"]["pending"] == []
    assert latest["adj_factor_revision"]["totals"]["recheck_pending"] == 0
    history = latest["adj_factor_revision"]["current"][0]["history"]
    assert [(event["processed_at"], event["latest_status"]) for event in history] == [
        ("2026-11-20T02:00:00Z", "unverified"), ("2026-11-20T03:00:00Z", "same"),
    ]
    for layer in STOCK_LAYERS:
        url = f"{path}/assets/{layer}"
        assert client.get(url).json()["adj_factor_revision"] == latest["adj_factor_revision"]
        assert client.get(url, params={"summary_run_id": str(uuid4())}).status_code == 404
    for other in ("silver_etf_adj_factor", "silver_etf_daily"):
        assert "adj_factor_revision" not in client.get(f"{path}/assets/{other}").json()


def test_stock_revision_legacy_invalid_and_unknown_are_distinct(audit_versions, revision):
    client, versions, _ = audit_versions
    path = f"{AUDIT}/days/{DAY}"
    detail = f"{path}/assets/silver_adj_factor"
    for url in (path, detail):
        assert "adj_factor_revision" not in client.get(url).json()
    for bad in (None, {}, {**revision, "business_date": "2026-11-19"}, {**revision, "version": 2},
                {**revision, "pending": [{**revision["pending"][0], "count": "unknown"}]},
                {**revision, "current": [{**revision["current"][0], "history": [{"manual": False}]}]},
                {**revision, "totals": {}}):
        versions[RUN]["adj_factor_revision"] = bad
        report = client.get(path).json()
        assert report["state"] == "ready" and report["adj_factor_revision"] == {"status": "unavailable"}
        assert client.get(detail).json()["adj_factor_revision"] == {"status": "unavailable"}
    unknown = dict.fromkeys(("different", "corrected", "review", "repair_failed", "recheck_pending"))
    versions[RUN]["adj_factor_revision"] = {
        **revision, "totals": unknown, "status": "unavailable",
        "current": [{**unknown, "trade_date": None, "planned_dates": [DAY],
                     "reason": "calendar", "failed_step": "calendar"}],
    }
    section = client.get(detail).json()["adj_factor_revision"]
    assert section["totals"] == unknown and section["current"][0]["trade_date"] is None
    assert section["pending"][0]["count"] == 1
    versions[RUN]["schema_version"] = 2
    assert client.get(path).json()["state"] == "unavailable" and client.get(detail).status_code == 503

def test_dc_member_review_scopes_counts_and_pins_silver_detail(audit_versions):
    # §24 and test_daily_data_audit_dc_member. Preserve a failed board and one added stock.
    client, versions, requests = audit_versions
    original = versions[RUN]
    for key in ("silver_dc_member", "raw_tushare_dc_member"):
        original["rows"].append({**original["rows"][0], "scope": {"asset_key": key}, "dc_member_review": "private"})
    path = f"{AUDIT}/days/{DAY}"
    assert "dc_member_review" not in client.get(path).json()
    requests.clear()
    board = {
        "code": "BK0001.DC", "name": "测试行业", "category": "行业板块", "reasons": ["shrunk"],
        "reported": 2, "local_count": 2, "source_count": 3, "status": "changed",
        "added": 1, "removed": 0, "renamed": 0, "source_rows": "private",
    }
    original["dc_member_review"] = {
        "status": "incomplete", "business_date": DAY, "previous_trade_date": "2026-11-19",
        "observed_at": original["observed_at"], "checked_at": original["generated_at"],
        "reason": "部分板块核查失败", "review_version": "private", "input_versions": {"members": "private"},
        "review_run_id": "private",
        "counts": {"suspected": 1, "planned": 2, "compared": 1, "failed": 1, "unstarted": 0, "changed": 1,
                   "unresolved": 0, "excess": 0, "requests": 2, "retries": 0, "internal": "private"},
        "control": {"available": True, "local": {"not_confirmed": 0, "absent": 0, "raw": "private"}},
        "boards": [{"code": "BK1050.DC", "name": "昨日涨停_含一字", "category": "概念板块", "local_count": 1,
                    "reported": 1, "reasons": [], "status": "failed", "reason": "源端分页未完整返回"}, board],
        "samples": {"excess": [], "unstarted": [], "differences": [
            {"code": "BK0001.DC", "stock": "000001.SZ", "change": "added", "local_name": None,
             "source_name": "一", "path": "private"},
        ]},
    }
    result = client.get(path).json()
    assert result["summary"] == original["summary"]
    assert all("dc_member_review" not in row for row in result["rows"])
    section = result["dc_member_review"]
    assert set(section) == {"business_date", "previous_trade_date", "observed_at", "checked_at", "status", "reason", "counts"}
    assert section["counts"]["failed"] == 1
    versions[str(uuid4())] = {**original, "dc_member_review": {
        "status": "waiting", "business_date": DAY, "reason": "等待复查", "observed_at": original["observed_at"],
    }}
    pinned = client.get(f"{path}/assets/silver_dc_member?summary_run_id={RUN}").json()
    assert len(requests) == 4
    detail = pinned["dc_member_review"]
    assert detail["difference_count"] == 1 and detail["boards"][0]["source_count"] is None
    assert detail["boards"][1]["added"] == 1 and detail["samples"]["differences"][0]["source_name"] == "一"
    assert "private" not in json.dumps([result, pinned])
    assert client.get(path).json()["dc_member_review"]["counts"] is None
    for key in ("raw_tushare_dc_member", "silver_etf_daily"):
        assert "dc_member_review" not in client.get(f"{path}/assets/{key}?summary_run_id={RUN}").json()
    original["dc_member_review"]["business_date"] = "2026-11-19"
    assert client.get(f"{path}/assets/silver_dc_member?summary_run_id={RUN}").status_code == 503
