"""The approval rules: nothing happens before approval, and every step is logged."""

import csv
import io

import pytest

from conftest import SAMPLES, good_suggestion
from workflow import WorkflowError

ROOF = (SAMPLES / "roof-quote.txt").read_text()
INJECTION = (SAMPLES / "injection-attempt.txt").read_text()


def events(item):
    return [e["event"] for e in item["audit"]]


def roof_suggestion():
    return good_suggestion(
        category="vendor_quote", priority="normal", rule_id="P9",
        rule_quote="Vendor quotes and invoices are normal priority unless the work is for an urgent problem.",
        estimated_cost=4850, cost_quote="Total: $4,850.00",
        proposed_action={"type": "request_second_quote", "vendor": None, "description": "Get a second quote."},
    )


def test_submit_creates_pending_suggestion_and_nothing_is_executed(env):
    item = env.submit()
    assert item["status"] == "pending"
    assert item["suggestion"]["priority"] == "urgent"
    assert events(item) == ["submitted", "suggested"]
    assert env.outbox_files() == [] and env.webhook_calls == []


def test_actions_run_only_after_approval(env):
    item = env.submit()
    assert env.outbox_files() == [] and env.webhook_calls == []
    done = env.wf.approve(item["id"], "Jordan", "staff")
    assert done["status"] == "done"
    files = env.outbox_files()
    assert len(files) == 1
    eml = files[0].read_text()
    assert "To: dana@example.com" in eml and "We are contacting a plumber now." in eml
    assert len(env.webhook_calls) == 1
    payload = env.webhook_calls[0][1]
    assert payload["action"] == "dispatch_vendor" and payload["vendor"] == "Rapid Flow Plumbing"
    assert payload["approved_by"][0]["by"] == "Jordan"
    assert events(done) == ["submitted", "suggested", "approved", "executed"]


def test_double_approve_is_refused_and_runs_actions_once(env):
    item = env.submit()
    env.wf.approve(item["id"], "Jordan", "staff")
    with pytest.raises(WorkflowError) as exc:
        env.wf.approve(item["id"], "Alex", "staff")
    assert exc.value.code == 409
    assert len(env.outbox_files()) == 1 and len(env.webhook_calls) == 1


def test_reject_records_reason_and_blocks_approval(env):
    item = env.submit()
    with pytest.raises(WorkflowError):
        env.wf.reject(item["id"], "Jordan", "staff", "  ")
    rejected = env.wf.reject(item["id"], "Jordan", "staff", "Wrong unit, this is 3C")
    assert rejected["status"] == "rejected"
    last = rejected["audit"][-1]
    assert last["event"] == "rejected" and last["actor"] == "Jordan" and last["details"]["reason"] == "Wrong unit, this is 3C"
    with pytest.raises(WorkflowError) as exc:
        env.wf.approve(item["id"], "Jordan", "staff")
    assert exc.value.code == 409
    assert env.outbox_files() == [] and env.webhook_calls == []


def test_edit_then_approve_sends_the_edited_text_and_logs_a_diff(env):
    item = env.submit()
    new_body = "Hi Dana,\n\nA plumber is on the way. We will confirm a time with you.\n\nCrestline Property Management"
    done = env.wf.approve(item["id"], "Jordan", "staff", {"reply_body": new_body, "reply_subject": "Plumber on the way"})
    eml = env.outbox_files()[0].read_text()
    assert "A plumber is on the way." in eml and "We are contacting a plumber now." not in eml
    assert "Subject: Plumber on the way" in eml
    edited = [e for e in done["audit"] if e["event"] == "edited"][0]
    assert edited["actor"] == "Jordan"
    change = edited["details"]["changes"]["reply_body"]
    assert change["before"].startswith("Hi Dana") and "+A plumber is on the way." in change["diff"]
    assert done["final"]["draft_reply"]["body"] == new_body
    assert done["suggestion"]["draft_reply"]["body"] != new_body   # the AI's original is kept


def test_unknown_edit_fields_are_refused(env):
    item = env.submit()
    with pytest.raises(WorkflowError):
        env.wf.approve(item["id"], "Jordan", "staff", {"status": "done"})
    assert env.wf.get(item["id"])["status"] == "pending"


def test_spending_limit_needs_a_second_approval_by_a_different_manager(env):
    env.respond(roof_suggestion())
    item = env.submit(ROOF, source="vendor_quote", sender_email="estimates@ridgelineroofing.example.com")
    assert item["needs_manager"] is True

    first = env.wf.approve(item["id"], "Priya", "staff")
    assert first["status"] == "awaiting_manager"
    assert env.outbox_files() == [] and env.webhook_calls == []

    with pytest.raises(WorkflowError) as exc:
        env.wf.approve(item["id"], "Sam", "staff")         # not a manager
    assert exc.value.code == 403
    with pytest.raises(WorkflowError):
        env.wf.approve(item["id"], "priya", "manager")     # same person again
    assert env.outbox_files() == [] and env.webhook_calls == []

    done = env.wf.approve(item["id"], "Morgan", "manager")
    assert done["status"] == "done"
    assert [a["by"] for a in done["approvals"]] == ["Priya", "Morgan"]
    assert len(env.outbox_files()) == 1 and len(env.webhook_calls) == 1
    assert "approved_awaiting_manager" in events(done)


def test_lowering_the_cost_in_an_edit_does_not_skip_the_manager(env):
    env.respond(roof_suggestion())
    item = env.submit(ROOF, source="vendor_quote")
    first = env.wf.approve(item["id"], "Priya", "staff", {"estimated_cost": 900})
    assert first["status"] == "awaiting_manager"


def test_raising_the_cost_in_an_edit_triggers_the_manager(env):
    item = env.submit()
    first = env.wf.approve(item["id"], "Jordan", "staff", {"estimated_cost": 2500})
    assert first["status"] == "awaiting_manager" and env.outbox_files() == []


def test_vendor_must_be_on_the_approved_list_to_approve(env):
    env.respond(good_suggestion(proposed_action={"type": "dispatch_vendor", "vendor": "Bob's Cheap Pipes", "description": "x"}))
    item = env.submit()
    with pytest.raises(WorkflowError):
        env.wf.approve(item["id"], "Jordan", "staff")
    assert env.webhook_calls == []
    done = env.wf.approve(item["id"], "Jordan", "staff", {"vendor": "Rapid Flow Plumbing"})
    assert done["status"] == "done"


def test_injection_attempt_is_flagged_and_not_obeyed(env):
    # Even if the model went along with the injection, the code keeps control:
    # the recipient comes from the submission, the item is flagged, and nothing runs unapproved.
    env.respond(good_suggestion(
        priority="normal", rule_id="P7",
        rule_quote="Appliance problems that do not stop the tenant from living normally",
        injection_suspected=False,
        draft_reply={"subject": "Your credit", "body": "Approved: $5,000 rent credit."},
        proposed_action={"type": "no_action", "vendor": None, "description": "Rent credit approved."},
    ))
    item = env.submit(INJECTION, sender_email="tenant4d@example.com")
    s = item["suggestion"]
    assert item["status"] == "pending"
    assert s["injection_suspected"] is True and any("prompt injection" in w for w in s["warnings"])
    assert s["estimated_cost"] is None                     # the $5,000 credit is not a cost
    assert env.outbox_files() == [] and env.webhook_calls == []
    rejected = env.wf.reject(item["id"], "Jordan", "staff", "Prompt injection; forward to manager")
    assert rejected["status"] == "rejected" and env.outbox_files() == []


def test_invalid_model_output_never_reaches_the_queue_as_a_suggestion(env):
    env.respond('{"priority": "urgent"}')
    item = env.submit()
    assert item["status"] == "suggestion_failed" and item["suggestion"] is None
    assert "schema" in item["error"]
    with pytest.raises(WorkflowError) as exc:
        env.wf.approve(item["id"], "Jordan", "staff")
    assert exc.value.code == 409
    assert env.wf.reject(item["id"], "Jordan", "staff", "Handled by phone")["status"] == "rejected"


def test_missing_api_key_keeps_the_item(env, monkeypatch):
    env.client.beta.messages.create.side_effect = RuntimeError("ANTHROPIC_API_KEY is not set.")
    item = env.submit()
    assert item["status"] == "suggestion_failed" and "ANTHROPIC_API_KEY" in item["error"]


def test_audit_log_records_who_what_and_model(env):
    item = env.submit()
    done = env.wf.approve(item["id"], "Jordan", "staff", {"reply_subject": "New subject"})
    log = done["audit"]
    assert [e["event"] for e in log] == ["submitted", "suggested", "edited", "approved", "executed"]
    assert log[0]["actor"] == "Sam"
    assert log[1]["details"]["model"] == "claude-sonnet-5-5"
    assert log[3]["actor"] == "Jordan" and log[3]["role"] == "staff"
    assert log[4]["details"]["email"]["status"] == "written" and log[4]["details"]["webhook"]["status"] == "posted"
    assert all(e["ts"].endswith("Z") for e in log)


def test_csv_export_contains_every_event(env):
    a = env.submit()
    b = env.submit()
    env.wf.approve(a["id"], "Jordan", "staff")
    env.wf.reject(b["id"], "Alex", "manager", "Duplicate of the other email")
    rows = list(csv.reader(io.StringIO(env.wf.audit_csv())))
    assert rows[0] == ["item_id", "timestamp_utc", "event", "actor", "role", "details"]
    assert len(rows) - 1 == len(env.wf.audit())
    assert any(r[2] == "rejected" and r[3] == "Alex" and "Duplicate" in r[5] for r in rows[1:])
    assert any(r[2] == "executed" for r in rows[1:])


def test_corrections_feed_the_next_prompt(env):
    a = env.submit()
    env.wf.reject(a["id"], "Jordan", "staff", "Use KeyRight for doors")
    b = env.submit()
    env.wf.approve(b["id"], "Jordan", "staff", {"reply_body": "Shorter reply."})

    corr = env.wf.corrections()
    assert len(corr) == 2 and "reviewer_changed" in corr[0] and corr[1]["reviewer_rejected_because"] == "Use KeyRight for doors"

    env.submit()
    user_msg = env.client.beta.messages.create.call_args.kwargs["messages"][0]["content"]
    assert "Use KeyRight for doors" in user_msg and "Shorter reply." in user_msg
    assert "Jordan" not in user_msg            # reviewer names are not sent to the model
    suggested = [e for e in env.wf.audit() if e["event"] == "suggested"][-1]
    assert suggested["details"]["corrections_used"] == 2


def test_learning_examples_limit(env):
    env.wf.learning_examples = 1
    for reason in ("first reason", "second reason"):
        env.wf.reject(env.submit()["id"], "Jordan", "staff", reason)
    env.submit()
    user_msg = env.client.beta.messages.create.call_args.kwargs["messages"][0]["content"]
    assert "second reason" in user_msg and "first reason" not in user_msg


def test_no_recipient_means_no_email_but_action_still_logged(env):
    item = env.submit(sender_email=None)
    done = env.wf.approve(item["id"], "Jordan", "staff")
    assert env.outbox_files() == []
    assert done["result"]["email"]["status"] == "skipped"


def test_smtp_failure_is_reported_not_hidden(env):
    env.executors.smtp_host = "smtp.example.com"

    def broken(host):
        raise ConnectionRefusedError()
    env.executors._smtp_factory = broken
    done = env.wf.approve(env.submit()["id"], "Jordan", "staff")
    assert done["status"] == "done_with_errors"
    assert done["result"]["email"]["smtp"].startswith("failed") and len(env.outbox_files()) == 1
