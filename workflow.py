"""The approval workflow: submit -> suggest -> review -> (approve | reject) -> act, with an audit log.

The one rule this file exists to enforce: **nothing is sent or done before a person approves.**
- Executors run only from `approve()`, and only when the item is `pending` (or, for
  above-the-limit items, `awaiting_manager` and the second approver is a manager).
- The status change and the check happen in one database statement, so approving twice
  (double click, two reviewers at once) runs the actions once and refuses the second.
- Every step is written to the audit table.

Statuses: suggesting -> pending -> [awaiting_manager ->] executing -> done | done_with_errors
          pending | awaiting_manager | suggestion_failed -> rejected
"""

from __future__ import annotations

import csv
import difflib
import io
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from executors import Executors
from playbook import Playbook
from suggest import ACTIONS, Suggester, SuggestionError

ROLES = ("staff", "manager")
EDITABLE = ("reply_to", "reply_subject", "reply_body", "action_type", "vendor", "action_description", "estimated_cost")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    source TEXT NOT NULL,
    sender_name TEXT,
    sender_email TEXT,
    subject TEXT,
    body TEXT NOT NULL,
    submitted_by TEXT NOT NULL,
    status TEXT NOT NULL,
    suggestion TEXT,
    final TEXT,
    error TEXT,
    needs_manager INTEGER NOT NULL DEFAULT 0,
    approvals TEXT NOT NULL DEFAULT '[]',
    result TEXT
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER NOT NULL,
    ts TEXT NOT NULL,
    event TEXT NOT NULL,
    actor TEXT,
    role TEXT,
    details TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS audit_item ON audit(item_id);
"""


class WorkflowError(Exception):
    """A request that is not allowed. `code` is the HTTP status the web app returns."""

    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Workflow:
    def __init__(
        self,
        db_path: str,
        suggester: Suggester,
        executors: Executors,
        spending_limit: Optional[float] = None,
        learning_examples: Optional[int] = None,
    ):
        self.suggester = suggester
        self.playbook: Playbook = suggester.playbook
        self.executors = executors
        self.spending_limit = float(spending_limit if spending_limit is not None else os.environ.get("SPENDING_LIMIT", "1000"))
        self.learning_examples = int(learning_examples if learning_examples is not None else os.environ.get("LEARNING_EXAMPLES", "5"))
        self._lock = threading.RLock()
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA_SQL)

    # ---------- storage helpers ----------

    def _log(self, item_id: int, event: str, actor: Optional[str] = None, role: Optional[str] = None, **details) -> None:
        self.db.execute(
            "INSERT INTO audit (item_id, ts, event, actor, role, details) VALUES (?, ?, ?, ?, ?, ?)",
            (item_id, now(), event, actor, role, json.dumps(details, ensure_ascii=False)),
        )

    def _row(self, item_id: int) -> Dict[str, Any]:
        row = self.db.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise WorkflowError("Item not found.", 404)
        item = dict(row)
        for key in ("suggestion", "final", "result"):
            item[key] = json.loads(item[key]) if item[key] else None
        item["approvals"] = json.loads(item["approvals"])
        item["needs_manager"] = bool(item["needs_manager"])
        return item

    def get(self, item_id: int) -> Dict[str, Any]:
        with self._lock:
            item = self._row(item_id)
            item["audit"] = self.audit(item_id)
            return item

    def list(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock:
            if status:
                ids = self.db.execute("SELECT id FROM items WHERE status = ? ORDER BY id DESC", (status,)).fetchall()
            else:
                ids = self.db.execute("SELECT id FROM items ORDER BY id DESC").fetchall()
            return [self.get(r["id"]) for r in ids]

    def audit(self, item_id: Optional[int] = None) -> List[Dict[str, Any]]:
        with self._lock:
            if item_id is None:
                rows = self.db.execute("SELECT * FROM audit ORDER BY id").fetchall()
            else:
                rows = self.db.execute("SELECT * FROM audit WHERE item_id = ? ORDER BY id", (item_id,)).fetchall()
            return [{**dict(r), "details": json.loads(r["details"])} for r in rows]

    # ---------- 1. submit + 2. suggest ----------

    def submit(
        self,
        body: str,
        submitted_by: str,
        source: str = "tenant_email",
        sender_name: Optional[str] = None,
        sender_email: Optional[str] = None,
        subject: Optional[str] = None,
    ) -> Dict[str, Any]:
        body = (body or "").strip()
        if not body:
            raise WorkflowError("The item is empty.")
        if not (submitted_by or "").strip():
            raise WorkflowError("Say who is submitting the item.")
        with self._lock:
            cur = self.db.execute(
                "INSERT INTO items (created_at, source, sender_name, sender_email, subject, body, submitted_by, status)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, 'suggesting')",
                (now(), source, sender_name, sender_email, subject, body, submitted_by.strip()),
            )
            item_id = cur.lastrowid
            self._log(item_id, "submitted", submitted_by.strip(), None, source=source, chars=len(body))
            self.db.commit()
            item = self._row(item_id)
            corrections = self.corrections(for_prompt=True)

        # The API call happens outside the lock so other reviewers are not blocked.
        try:
            suggestion = self.suggester.suggest(item, corrections)
        except SuggestionError as exc:
            return self._suggestion_failed(item_id, str(exc))
        except RuntimeError as exc:  # missing API key
            return self._suggestion_failed(item_id, str(exc))
        except Exception as exc:  # API/network errors: keep the item, let a person handle it
            return self._suggestion_failed(item_id, f"Claude API error: {type(exc).__name__}")

        cost = suggestion.get("estimated_cost")
        needs_manager = cost is not None and cost > self.spending_limit
        with self._lock:
            self.db.execute(
                "UPDATE items SET status = 'pending', suggestion = ?, needs_manager = ? WHERE id = ?",
                (json.dumps(suggestion, ensure_ascii=False), int(needs_manager), item_id),
            )
            self._log(
                item_id, "suggested", "ai", None,
                model=suggestion.get("model"),
                priority=suggestion["priority"],
                rule_id=suggestion["rule_id"],
                action=suggestion["proposed_action"]["type"],
                estimated_cost=cost,
                confidence=suggestion["confidence"],
                warnings=suggestion["warnings"],
                corrections_used=len(corrections),
            )
            self.db.commit()
            return self.get(item_id)

    def _suggestion_failed(self, item_id: int, error: str) -> Dict[str, Any]:
        with self._lock:
            self.db.execute("UPDATE items SET status = 'suggestion_failed', error = ? WHERE id = ?", (error, item_id))
            self._log(item_id, "suggestion_failed", "ai", None, error=error)
            self.db.commit()
            return self.get(item_id)

    # ---------- 3. review: approve / edit-then-approve / reject ----------

    def _apply_edits(self, item: Dict[str, Any], base: Dict[str, Any], edits: Dict[str, Any]):
        final = json.loads(json.dumps(base))  # deep copy
        final.setdefault("reply_to", item.get("sender_email"))
        unknown = set(edits) - set(EDITABLE)
        if unknown:
            raise WorkflowError(f"These fields cannot be edited: {', '.join(sorted(unknown))}")
        targets = {
            "reply_to": (final, "reply_to"),
            "reply_subject": (final["draft_reply"], "subject"),
            "reply_body": (final["draft_reply"], "body"),
            "action_type": (final["proposed_action"], "type"),
            "vendor": (final["proposed_action"], "vendor"),
            "action_description": (final["proposed_action"], "description"),
            "estimated_cost": (final, "estimated_cost"),
        }
        changes: Dict[str, Any] = {}
        for field, value in edits.items():
            if value is None and field not in ("vendor", "estimated_cost", "reply_to"):
                continue
            if isinstance(value, str):
                value = value.strip()
                if field in ("vendor", "reply_to") and not value:
                    value = None
            if field == "estimated_cost" and value is not None:
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    raise WorkflowError("Cost must be a number.") from None
                if value < 0:
                    raise WorkflowError("Cost cannot be negative.")
            if field == "action_type" and value not in ACTIONS:
                raise WorkflowError(f"Unknown action type: {value}")
            if field in ("reply_subject", "reply_body", "action_description") and not value:
                raise WorkflowError(f"{field} cannot be empty.")
            obj, key = targets[field]
            before = obj.get(key)
            if before != value:
                obj[key] = value
                change: Dict[str, Any] = {"before": before, "after": value}
                if field == "reply_body":
                    change["diff"] = "\n".join(difflib.unified_diff(
                        (before or "").splitlines(), (value or "").splitlines(),
                        fromfile="ai_draft", tofile="approved", n=1, lineterm="",
                    ))
                changes[field] = change
        if final.get("estimated_cost") is None:
            final["cost_quote"] = None
        return final, changes

    def approve(self, item_id: int, reviewer: str, role: str, edits: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        reviewer = (reviewer or "").strip()
        if not reviewer:
            raise WorkflowError("Reviewer name is required.")
        if role not in ROLES:
            raise WorkflowError(f"Role must be one of: {', '.join(ROLES)}")
        with self._lock:
            item = self._row(item_id)
            status = item["status"]
            if status == "pending":
                stage = "first"
                base = item["suggestion"]
            elif status == "awaiting_manager":
                stage = "manager"
                base = item["final"]
                if role != "manager":
                    raise WorkflowError("This item is above the spending limit and needs a manager's approval.", 403)
                first = item["approvals"][0]["by"] if item["approvals"] else ""
                if reviewer.lower() == first.lower():
                    raise WorkflowError("The second approval must come from a different person.", 403)
            elif status == "suggestion_failed":
                raise WorkflowError("There is no suggestion to approve. Handle this item by hand or reject it.", 409)
            else:
                raise WorkflowError(f"This item cannot be approved (status: {status}). Nothing was done.", 409)

            final, changes = self._apply_edits(item, base, edits or {})
            if final["proposed_action"]["type"] == "dispatch_vendor" and not self.playbook.has_vendor(final["proposed_action"].get("vendor") or ""):
                raise WorkflowError("Choose a vendor from the approved vendor list before approving.", 400)

            costs = [c for c in (item["suggestion"].get("estimated_cost"), final.get("estimated_cost")) if c is not None]
            above_limit = any(c > self.spending_limit for c in costs)
            approvals = item["approvals"] + [{"by": reviewer, "role": role, "at": now()}]

            if changes:
                self._log(item_id, "edited", reviewer, role, changes=changes)

            if stage == "first" and above_limit:
                # Atomic check-and-set: only one first approval can win.
                cur = self.db.execute(
                    "UPDATE items SET status = 'awaiting_manager', final = ?, approvals = ?, needs_manager = 1"
                    " WHERE id = ? AND status = 'pending'",
                    (json.dumps(final, ensure_ascii=False), json.dumps(approvals), item_id),
                )
                if cur.rowcount != 1:
                    self.db.rollback()
                    raise WorkflowError("This item was already approved. Nothing was done.", 409)
                self._log(item_id, "approved_awaiting_manager", reviewer, role,
                          estimated_cost=final.get("estimated_cost"), spending_limit=self.spending_limit)
                self.db.commit()
                return self.get(item_id)

            cur = self.db.execute(
                "UPDATE items SET status = 'executing', final = ?, approvals = ? WHERE id = ? AND status = ?",
                (json.dumps(final, ensure_ascii=False), json.dumps(approvals), item_id, status),
            )
            if cur.rowcount != 1:
                self.db.rollback()
                raise WorkflowError("This item was already approved. Nothing was done.", 409)
            self._log(item_id, "approved", reviewer, role, stage=stage)
            self.db.commit()

        # 4. act: runs only here, after the status moved to 'executing' exactly once.
        result = self.executors.run_all(item, final, approvals)
        ok = all(r.get("status") != "error" for r in result.values())
        with self._lock:
            self.db.execute(
                "UPDATE items SET status = ?, result = ? WHERE id = ?",
                ("done" if ok else "done_with_errors", json.dumps(result), item_id),
            )
            self._log(item_id, "executed", "system", None, **result)
            self.db.commit()
            return self.get(item_id)

    def reject(self, item_id: int, reviewer: str, role: str, reason: str) -> Dict[str, Any]:
        reviewer, reason = (reviewer or "").strip(), (reason or "").strip()
        if not reviewer:
            raise WorkflowError("Reviewer name is required.")
        if role not in ROLES:
            raise WorkflowError(f"Role must be one of: {', '.join(ROLES)}")
        if len(reason) < 3:
            raise WorkflowError("Please give a reason for rejecting. It helps the AI learn.")
        with self._lock:
            cur = self.db.execute(
                "UPDATE items SET status = 'rejected' WHERE id = ? AND status IN ('pending', 'awaiting_manager', 'suggestion_failed')",
                (item_id,),
            )
            if cur.rowcount != 1:
                status = self._row(item_id)["status"]  # raises 404 if missing
                raise WorkflowError(f"This item cannot be rejected (status: {status}).", 409)
            self._log(item_id, "rejected", reviewer, role, reason=reason)
            self.db.commit()
            return self.get(item_id)

    # ---------- 5. audit export + 6. learning loop ----------

    def audit_csv(self) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["item_id", "timestamp_utc", "event", "actor", "role", "details"])
        for e in self.audit():
            writer.writerow([e["item_id"], e["ts"], e["event"], e["actor"] or "", e["role"] or "",
                             json.dumps(e["details"], ensure_ascii=False)])
        return buf.getvalue()

    def corrections(self, limit: Optional[int] = None, for_prompt: bool = False) -> List[Dict[str, Any]]:
        """Recent reviewer edits and rejections, newest first.

        With for_prompt=True the list is shortened and included in the next suggestion
        request, so Claude sees how reviewers corrected it recently."""
        limit = self.learning_examples if limit is None else limit
        if limit <= 0:
            return []
        with self._lock:
            rows = self.db.execute(
                "SELECT a.*, i.body, i.suggestion FROM audit a JOIN items i ON i.id = a.item_id"
                " WHERE a.event IN ('edited', 'rejected') ORDER BY a.id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        out = []
        for r in rows:
            details = json.loads(r["details"])
            sugg = json.loads(r["suggestion"]) if r["suggestion"] else {}
            entry: Dict[str, Any] = {
                "item_id": r["item_id"],
                "when": r["ts"],
                "reviewer": r["actor"],
                "item_excerpt": r["body"][:300],
                "ai_suggested": {
                    "priority": sugg.get("priority"),
                    "action": (sugg.get("proposed_action") or {}).get("type"),
                    "action_description": (sugg.get("proposed_action") or {}).get("description"),
                } if sugg else None,
            }
            if r["event"] == "rejected":
                entry["reviewer_rejected_because"] = details.get("reason")
            else:
                entry["reviewer_changed"] = {
                    k: {"before": _short(v.get("before")), "after": _short(v.get("after"))}
                    for k, v in details.get("changes", {}).items()
                }
            if for_prompt:
                entry.pop("when", None)
                entry.pop("reviewer", None)
                entry.pop("item_id", None)
            out.append(entry)
        return out


def _short(value: Any, n: int = 400) -> Any:
    if isinstance(value, str) and len(value) > n:
        return value[:n] + "..."
    return value


def build_workflow(base_dir: Path) -> Workflow:
    playbook = Playbook.from_folder(Path(os.environ.get("PLAYBOOK_DIR", base_dir / "playbook")))
    return Workflow(
        db_path=os.environ.get("DB_PATH", str(base_dir / "approvals.sqlite3")),
        suggester=Suggester(playbook),
        executors=Executors(Path(os.environ.get("OUTBOX_DIR", base_dir / "outbox"))),
    )
