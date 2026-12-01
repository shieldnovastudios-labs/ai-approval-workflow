"""Build the sample data for demo mode, and a static copy of the dashboard for GitHub Pages.

    python make_demo.py

- static/demo-data.json : the sample items from samples/demo_suggestions.py, each checked
  with the same validation as a live suggestion (warnings are computed, not typed in).
- pages/                : index.html + static files, always in demo mode. Upload this folder
  to any static host (GitHub Pages, Netlify...). It never calls an API.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / "samples"))

from demo_suggestions import HISTORY, ITEMS  # noqa: E402
from playbook import Playbook  # noqa: E402
from suggest import DEFAULT_MODEL, validate_suggestion  # noqa: E402

SPENDING_LIMIT = 1000.0
MODEL_LABEL = f"sample data, hand-written (live mode uses {DEFAULT_MODEL})"


def _shift(ts: str, minutes: int) -> str:
    from datetime import datetime, timedelta

    t = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ") + timedelta(minutes=minutes)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def build_items(playbook: Playbook):
    out = []
    for spec in ITEMS + HISTORY:
        body = spec.get("body") or (BASE / "samples" / spec["file"]).read_text(encoding="utf-8").strip()
        sugg = validate_suggestion(spec["suggestion"], body, playbook)
        sugg["model"] = MODEL_LABEL
        cost = sugg["estimated_cost"]
        item = {
            "id": spec["id"], "created_at": spec["created_at"], "source": spec["source"],
            "sender_name": spec["sender_name"], "sender_email": spec["sender_email"], "subject": spec["subject"],
            "body": body, "submitted_by": spec["submitted_by"], "status": "pending", "suggestion": sugg,
            "final": None, "error": None, "needs_manager": cost is not None and cost > SPENDING_LIMIT,
            "approvals": [], "result": None,
        }
        ts = spec["created_at"]
        audit = [
            {"item_id": item["id"], "ts": ts, "event": "submitted", "actor": spec["submitted_by"], "role": None,
             "details": {"source": spec["source"], "chars": len(body)}},
            {"item_id": item["id"], "ts": _shift(ts, 1), "event": "suggested", "actor": "ai", "role": None,
             "details": {"model": MODEL_LABEL, "priority": sugg["priority"], "rule_id": sugg["rule_id"],
                         "action": sugg["proposed_action"]["type"], "estimated_cost": cost,
                         "confidence": sugg["confidence"], "warnings": sugg["warnings"], "corrections_used": 0}},
        ]
        who, role = spec.get("reviewer"), spec.get("role")
        if spec["status"] == "done":
            final = json.loads(json.dumps(sugg))
            final["reply_to"] = spec["sender_email"]
            changes = {}
            if "reply_body" in spec.get("edits", {}):
                import difflib

                before, after = final["draft_reply"]["body"], spec["edits"]["reply_body"]
                final["draft_reply"]["body"] = after
                changes["reply_body"] = {"before": before, "after": after, "diff": "\n".join(difflib.unified_diff(
                    before.splitlines(), after.splitlines(), fromfile="ai_draft", tofile="approved", n=1, lineterm=""))}
                audit.append({"item_id": item["id"], "ts": _shift(ts, 20), "event": "edited", "actor": who, "role": role,
                              "details": {"changes": changes}})
            skip = {"status": "skipped", "reason": "Sample mode: nothing was written, sent or posted."}
            item.update(status="done", final=final, approvals=[{"by": who, "role": role, "at": _shift(ts, 20)}],
                        result={"email": skip, "webhook": skip})
            audit.append({"item_id": item["id"], "ts": _shift(ts, 20), "event": "approved", "actor": who, "role": role,
                          "details": {"stage": "first"}})
            audit.append({"item_id": item["id"], "ts": _shift(ts, 20), "event": "executed", "actor": "system", "role": None,
                          "details": item["result"]})
        elif spec["status"] == "rejected":
            item["status"] = "rejected"
            audit.append({"item_id": item["id"], "ts": _shift(ts, 35), "event": "rejected", "actor": who, "role": role,
                          "details": {"reason": spec["reject_reason"]}})
        item["audit"] = audit
        out.append(item)
    return out


def main() -> None:
    playbook = Playbook.from_folder(BASE / "playbook")
    data = {
        "note": "Sample data for demo mode. Fictional company; suggestions written by hand in the real format, not model output.",
        "config": {"model": MODEL_LABEL, "spending_limit": SPENDING_LIMIT, "vendors": playbook.vendors,
                   "email_mode": "sample", "webhook": False},
        "items": build_items(playbook),
    }
    (BASE / "static" / "demo-data.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    pages = BASE / "pages"
    if pages.exists():
        shutil.rmtree(pages)
    (pages / "static").mkdir(parents=True)
    for name in ("app.js", "style.css", "demo-data.json"):
        shutil.copy(BASE / "static" / name, pages / "static" / name)
    html = (BASE / "static" / "index.html").read_text(encoding="utf-8")
    html = html.replace('<script src="static/app.js">', '<script>window.DEMO_ONLY = true;</script>\n<script src="static/app.js">')
    (pages / "index.html").write_text(html, encoding="utf-8")
    (pages / ".nojekyll").write_text("")
    print(f"Wrote static/demo-data.json ({len(data['items'])} items) and pages/")


if __name__ == "__main__":
    main()
