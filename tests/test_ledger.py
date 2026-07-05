"""Ledger tests: dedupe, declined-forever, status transitions, persistence."""

from __future__ import annotations

import pytest

from portfolio_agent.ledger import Ledger, LedgerError


@pytest.fixture
def ledger(tmp_path):
    return Ledger(tmp_path / "ledger.json")


def test_new_finding_enters_as_proposed(ledger, make_finding):
    finding = make_finding()
    assert ledger.record_finding(finding) == "proposed"
    assert ledger.status(finding.id) == "proposed"


def test_recording_twice_dedupes(ledger, make_finding):
    finding = make_finding()
    ledger.record_finding(finding)
    first_seen = ledger.entries()[finding.id]["first_seen"]
    ledger.record_finding(finding)
    assert len(ledger.entries()) == 1
    assert ledger.entries()[finding.id]["first_seen"] == first_seen


def test_status_transitions_to_applied_with_sha(ledger, make_finding):
    finding = make_finding()
    ledger.record_finding(finding)
    ledger.mark_planned(finding.id)
    assert ledger.status(finding.id) == "planned"
    ledger.mark_applied(finding.id, "abc123def")
    assert ledger.status(finding.id) == "applied"
    assert ledger.entries()[finding.id]["commit_sha"] == "abc123def"


def test_skipped_reopens_as_proposed_on_next_audit(ledger, make_finding):
    finding = make_finding()
    ledger.record_finding(finding)
    ledger.mark_skipped(finding.id, "gate failure")
    assert ledger.status(finding.id) == "skipped"
    ledger.record_finding(finding)
    assert ledger.status(finding.id) == "proposed"


def test_declined_is_forever(ledger, make_finding):
    finding = make_finding()
    ledger.record_finding(finding)
    ledger.mark_declined(finding.id)
    # Re-auditing must not resurrect it.
    ledger.record_finding(finding)
    assert ledger.status(finding.id) == "declined"
    assert ledger.is_declined(finding.id)
    assert ledger.is_settled(finding.id)


def test_declined_cannot_be_replanned(ledger, make_finding):
    finding = make_finding()
    ledger.record_finding(finding)
    ledger.mark_declined(finding.id)
    with pytest.raises(LedgerError):
        ledger.mark_planned(finding.id)


def test_decline_unknown_id_creates_stub(ledger):
    ledger.mark_declined("deadbeef")
    assert ledger.is_declined("deadbeef")


def test_applied_is_settled_and_not_reopened(ledger, make_finding):
    finding = make_finding()
    ledger.record_finding(finding)
    ledger.mark_planned(finding.id)
    ledger.mark_applied(finding.id, "sha1")
    ledger.record_finding(finding)
    assert ledger.status(finding.id) == "applied"
    assert ledger.is_settled(finding.id)


def test_transition_on_unknown_finding_raises(ledger):
    with pytest.raises(LedgerError):
        ledger.mark_planned("00000000")


def test_invalid_status_raises(ledger, make_finding):
    finding = make_finding()
    ledger.record_finding(finding)
    with pytest.raises(LedgerError):
        ledger._transition(finding.id, "bogus")


def test_persistence_roundtrip(tmp_path, make_finding):
    path = tmp_path / "ledger.json"
    ledger = Ledger(path)
    finding = make_finding()
    ledger.record_finding(finding)
    ledger.mark_declined(finding.id)
    ledger.save()

    reloaded = Ledger(path)
    assert reloaded.is_declined(finding.id)
    assert reloaded.entries()[finding.id]["repo"] == finding.repo


def test_entries_filtered_by_repo_and_status(ledger, make_finding):
    a = make_finding(repo="repo-a", rule_id="has_changelog")
    b = make_finding(repo="repo-b", rule_id="has_tests", improvement_type="test")
    ledger.record_finding(a)
    ledger.record_finding(b)
    ledger.mark_planned(b.id)
    assert set(ledger.entries(repo="repo-a")) == {a.id}
    assert set(ledger.entries(status="planned")) == {b.id}


def test_history_summary_shape(ledger, make_finding):
    finding = make_finding()
    ledger.record_finding(finding)
    (item,) = ledger.history_summary()
    assert item["id"] == finding.id
    assert item["status"] == "proposed"
    assert item["rule"] == finding.rule_id
