"""Reconcile stock adjustment notices against one confirmed daily audit at a time."""

import json
import logging
from collections import defaultdict
from dataclasses import replace
from datetime import date, datetime

from orchestrator.defs.adj_factor_revision import (
    RevisionCalendarError,
    revision_targets_from_days,
)
from orchestrator.maintenance.audit_notification_cards import (
    TITLES,
    CardNotice,
    revision_notice,
)
from orchestrator.maintenance.audit_notification_source import (
    read_plan_checks,
    read_revision,
)

PREFIX = "adj_factor_revision/"
MISSED = PREFIX + "plan/not_run"
_LOG = logging.getLogger(__name__)


def _key(event):
    group = "plan/" + event["step"] if event["scope"] == "plan" else event["kind"]
    return event["date"], PREFIX + group


def _groups(section):
    groups = defaultdict(list)
    for event in section["notifications"]:
        groups[_key(event)].append(event)
    return groups


def _expected(plan, calendar):
    planned = date.fromisoformat(plan)
    days = sorted(((d, opened) for d, opened in calendar.items() if d <= planned), reverse=True)
    try:
        return revision_targets_from_days(planned, days)
    except RevisionCalendarError:
        return None


def _matching(checks, targets):
    return [c for c in checks if targets.get(c["trade_date"]) == c["interval"]]


def preview_revisions(report, calendar):
    section = read_revision(report)
    if not section:
        return []
    rows = {row["trade_date"]: row for row in section["current"]}
    result = []
    for (day, asset), events in sorted(_groups(section).items()):
        event = events[-1]
        if event["state"] != "open":
            continue
        if asset == MISSED:
            targets = _expected(day, calendar)
            if targets:
                checks = _matching(read_plan_checks(section).get(day, []), targets)
                remaining = targets.keys() - {check["trade_date"] for check in checks}
                if not remaining:
                    continue
                event = dict(event, remaining=sorted(remaining, reverse=True))
        result.append({"kind": "revision_" + event["kind"], "text": revision_notice(event, rows.get(day)).encode()})
    return result


def _basis(event, section, run_id):
    return {
        "day": section["business_date"], "run_id": run_id, "confirmed": section["evidence"]["confirmed"],
        **{key: event[key] for key in ("first_seen", "last_processed_at", "count", "state", "step", "evidence")},
    }


def _prior(issue):
    return json.loads(issue["text"])["revision"]


def _time(record):
    return datetime.fromisoformat(record["last_processed_at"])


def _save(ledger, issue, basis):
    if _prior(issue) != basis:
        text = CardNotice.decode(issue["text"]).encode(revision=basis)
        ledger.save_revision(issue, text, basis["run_id"])


def _plan_targets(section):
    """Bind a plan only to dates with confirmed work for that plan in this report."""
    targets = defaultdict(set)
    refs = section["evidence"]["receipts"]
    runs = set(section["evidence"]["runs"])
    plans = {a["run_id"]: a["planned_date"] for a in section["evidence"]["attempts"] if a["run_id"] in runs}
    for row in section["current"]:
        day = row["trade_date"]
        bound = {plans[ref["run_id"]] for ref in refs.get(day, []) if ref["run_id"] in plans}
        if not bound:
            continue
        for event in row.get("history", []):
            if event["confirmed"] and not event["manual"]:
                for plan in bound.intersection(event["planned_dates"]):
                    targets[plan].add(day)
    return targets


class RevisionRound:
    def __init__(self, ledger, timestamp):
        self.ledger = ledger
        self.timestamp = timestamp
        self.latest = None
        self.calendar = None
        self.current = set()
        self.eligible = {}
        self.uncertain = set()

    def member(self, member):
        """An alert needs current evidence. A queued recovery retains its original positive proof."""
        if not self.latest or (member["day"], member["asset"]) in self.uncertain:
            return None
        if member["kind"] == "recovered":
            if (member["day"], member["asset"]) in self.current:
                return None
            if member["asset"] == MISSED:
                expected = _expected(member["day"], self.calendar)
                progress = self.ledger.plan_progress(member["issue_id"])
                completed = {r["trade_date"]: r["interval"] for r in progress if r["receipt"]}
                if not completed or (expected is not None and expected != completed):
                    return None
            return member["text"], member["summary_run_id"]
        return self.eligible.get(member["issue_id"])

    def _move_plan(self, issue, target):
        existing = self.ledger.current_issue(*target)
        if existing:
            self.ledger.cancel_pending(issue["id"], self.timestamp)
            self.ledger.end_issue(issue["id"], "withdrawn", self.latest_run)
        else:
            self.ledger.move_revision(issue["id"], *target)

    def _missed_plan(self, plan, opening, checks):
        """Keep the original obligation separate from issues found during a comparison."""
        key = plan, MISSED
        prior = self.ledger.last_plan(*key)
        if prior and prior["status"] != "open":
            return
        if not prior and not opening:
            return
        issue_id = prior["id"] if prior else self.ledger.open_issue(*key, "revision_audit_failed", self.latest_run)
        progress = self.ledger.plan_progress(issue_id)
        expected = _expected(plan, self.calendar)
        targets = {row["trade_date"]: row["interval"] for row in progress}
        if targets and expected is not None and expected != targets:
            self.uncertain.add(key)
            return
        if not targets and expected:
            self.ledger.start_plan(issue_id, expected)
            targets = expected

        matched = _matching(checks, targets)
        if matched:
            self.ledger.record_checks(issue_id, self.latest["business_date"], self.latest_run, matched)
            progress = self.ledger.plan_progress(issue_id)
        elif not opening:
            return

        issue = self.ledger.revision_issue(*key) if prior else None
        basis = _prior(issue) if issue else opening
        completed = [row for row in progress if row["receipt"]]
        remaining = sorted(targets.keys() - {row["trade_date"] for row in completed}, reverse=True)
        at = max([basis["last_processed_at"], *(r["observed_at"] for r in completed)], key=datetime.fromisoformat)
        event = {
            "scope": "plan", "date": plan, "kind": "audit_failed", "step": "not_run",
            "first_seen": basis["first_seen"], "last_processed_at": at,
            "evidence": self.latest["evidence"]["confirmed"] or basis["evidence"],
        }
        if targets and not remaining:
            if not issue:
                self.ledger.end_issue(issue_id, "recovered", self.latest_run)
                return
            event.update(state="resolved", count=0, targets=list(targets))
            return self._close(issue, event, _basis(event, self.latest, self.latest_run), False)

        event.update(state="open", count=None, remaining=remaining, reasons=["not_run"])
        self.current.add(key)
        message = revision_notice(event).encode(revision=_basis(event, self.latest, self.latest_run))
        self.eligible[issue_id] = message, self.latest_run
        if not issue:
            return issue_id, "revision_audit_failed", message

    def _plans(self, section, groups):
        targets = _plan_targets(section)
        runs = set(section["evidence"]["runs"])
        attempts = {a["planned_date"]: a for a in section["evidence"]["attempts"] if a["run_id"] in runs}
        confirmed = section["evidence"]["confirmed"]
        for issue in self.ledger.open_revisions():
            key = issue["day"], issue["asset"]
            if issue["asset"] == MISSED:
                continue
            if not issue["asset"].startswith(PREFIX + "plan/"):
                if key not in groups:
                    _LOG.info("股票复权因子 %s %s 待核实，上次日报 %s", *key, issue["summary_run_id"])
                continue
            plan = issue["day"]
            events = groups.get(key, [])
            if events and events[-1]["state"] != "resolved":
                continue
            attempt = attempts.get(plan)
            if not attempt or not confirmed:
                groups.pop(key, None)
                continue
            prior = _prior(self.ledger.revision_issue(*key))
            if datetime.fromisoformat(attempt["at"]) < _time(prior):
                groups.pop(key, None)
                continue
            if not events:
                # Calendar and interruption issues keep their original plan rules.
                if not (section["status"] == "complete" and plan == section["business_date"]
                        and attempt["status"] == "SUCCESS" and targets.get(plan)):
                    continue
                events = [{
                    "scope": "plan", "date": plan, "step": prior["step"], "kind": "audit_failed",
                    "state": "resolved", "first_seen": prior["first_seen"], "count": 0, "evidence": confirmed,
                }]
            groups[key] = [{**events[-1], "last_processed_at": attempt["at"]}]
            if len(targets[plan]) == 1:
                target = next(iter(targets[plan])), PREFIX + "audit_failed"
                if target in groups and groups[target][-1]["state"] == "open":
                    self._move_plan(issue, target)
                    del groups[key]

    def _close(self, issue, event, basis, recurring, row=None):
        self.ledger.cancel_pending(issue["id"], self.timestamp)
        _save(self.ledger, issue, basis)
        self.ledger.end_issue(issue["id"], "recovered", basis["run_id"])
        original = self.ledger.last_accepted_kind(issue["id"])
        if original and not recurring:
            notice = revision_notice(event, row)
            message = replace(notice, fields={**notice.fields, "原提醒": TITLES[original][0]})
            return issue["id"], "recovered", message.encode(revision=basis)

    def _group(self, key, events, section, run_id, row, directed):
        issue = self.ledger.revision_issue(*key)
        event = events[-1]
        if directed and (key in self.current or key in self.uncertain or event["state"] != "resolved"
                         or not issue or issue["status"] != "open"):
            return None
        if event["state"] == "unverified":
            self.uncertain.add(key)
            return None
        prior = _prior(issue) if issue else None
        if prior and _time(event) < _time(prior):
            self.uncertain.add(key)
            return None
        if event["state"] == "resolved":
            if issue and issue["status"] == "open":
                return self._close(issue, event, _basis(event, section, run_id), False, row)
            return None

        self.current.add(key)
        closed = next((e for e in reversed(events[:-1]) if e["state"] == "resolved"), None)
        if (issue and issue["status"] == "open" and closed and _time(closed) >= _time(prior)
                and prior["evidence"] != event["evidence"]):
            self._close(issue, closed, _basis(closed, section, run_id), True)
            issue = None
        if issue and issue["status"] != "open":
            if _time(event) <= _time(prior) or event["evidence"] == prior["evidence"]:
                self.current.discard(key)
                return None
            # A recurrence supersedes a not-yet-sent recovery, even on a different delivery day.
            self.ledger.cancel_pending(issue["id"], self.timestamp)
            issue = None

        kind = "revision_" + event["kind"]
        basis = _basis(event, section, run_id)
        # A carried alert has no current row. Layer progress belongs to its exact receipt.
        if row and "raw" in row and "silver" in row:
            basis["layers"] = {"raw": row["raw"], "silver": row["silver"]}
        elif prior and prior["evidence"] == event["evidence"] and "layers" in prior:
            basis["layers"] = prior["layers"]
        message = revision_notice(event, basis.get("layers")).encode(revision=basis)
        if issue:
            _save(self.ledger, issue, basis)
            issue_id = issue["id"]
        else:
            issue_id = self.ledger.open_issue(*key, kind, run_id)
        self.eligible[issue_id] = message, run_id
        if not self.ledger.has_notice(issue_id, kind):
            return issue_id, kind, message

    def reconcile(self, report, run_id, calendar, *, directed=False):
        section = read_revision(report)
        if not section or (directed and not self.latest):
            return []
        groups = _groups(section)
        members = {}
        missed = {day: events[-1] for (day, asset), events in groups.items() if asset == MISSED}
        for day in missed:
            del groups[day, MISSED]
        if not directed:
            self.latest = section
            self.latest_run = run_id
            self.calendar = calendar
            checks = read_plan_checks(section)
            for day in missed.keys() | checks.keys():
                event = missed.get(day)
                if event and event["state"] != "open":
                    self.uncertain.add((day, MISSED))
                    continue
                member = self._missed_plan(day, event, checks.get(day, []))
                if member:
                    members[day, MISSED] = member
            self._plans(section, groups)
        rows = {row["trade_date"]: row for row in section["current"]}
        for key, events in groups.items():
            member = self._group(key, events, section, run_id, rows.get(key[0]), directed)
            if member:
                members[key] = member
        return [members[key] for key in sorted(members)]
