"""HTTP API: same rules through the web endpoints."""

from fastapi.testclient import TestClient

from app import create_app
from conftest import SAMPLES


def client_for(env):
    return TestClient(create_app(env.wf))


def test_submit_review_approve_over_http(env):
    c = client_for(env)
    r = c.post("/items", json={"body": (SAMPLES / "burst-pipe.txt").read_text(), "submitted_by": "Sam", "sender_email": "dana@example.com"})
    assert r.status_code == 200 and r.json()["status"] == "pending"
    item_id = r.json()["id"]
    assert [i["id"] for i in c.get("/items?status=pending").json()] == [item_id]
    assert env.outbox_files() == []

    r = c.post(f"/items/{item_id}/approve", json={"reviewer": "Jordan", "role": "staff"})
    assert r.status_code == 200 and r.json()["status"] == "done"
    r = c.post(f"/items/{item_id}/approve", json={"reviewer": "Jordan", "role": "staff"})
    assert r.status_code == 409
    assert len(env.outbox_files()) == 1


def test_reject_requires_reason_over_http(env):
    c = client_for(env)
    item_id = c.post("/items", json={"body": "help", "submitted_by": "Sam"}).json()["id"]
    assert c.post(f"/items/{item_id}/reject", json={"reviewer": "Jordan", "reason": ""}).status_code == 400
    r = c.post(f"/items/{item_id}/reject", json={"reviewer": "Jordan", "reason": "Spam"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"


def test_bad_role_and_missing_item(env):
    c = client_for(env)
    item_id = c.post("/items", json={"body": "help", "submitted_by": "Sam"}).json()["id"]
    assert c.post(f"/items/{item_id}/approve", json={"reviewer": "Jordan", "role": "owner"}).status_code == 400
    assert c.get("/items/9999").status_code == 404


def test_csv_and_corrections_and_dashboard(env):
    c = client_for(env)
    item_id = c.post("/items", json={"body": "help", "submitted_by": "Sam"}).json()["id"]
    c.post(f"/items/{item_id}/reject", json={"reviewer": "Jordan", "reason": "Not ours"})
    r = c.get("/audit.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "rejected" in r.text and "Not ours" in r.text
    assert c.get("/corrections").json()[0]["reviewer_rejected_because"] == "Not ours"
    assert "Review queue" in c.get("/").text
    assert c.get("/static/demo-data.json").status_code == 200
    cfg = c.get("/config").json()
    assert cfg["spending_limit"] == 1000 and "Rapid Flow Plumbing" in cfg["vendors"]
