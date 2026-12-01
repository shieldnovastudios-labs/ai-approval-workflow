"""The things that actually happen after a person approves: write the email, post the action.

Only workflow.Workflow.approve() calls run_all(). Nothing here is reachable from the
suggestion step.

- Email: always written as an .eml file to the outbox folder (open it in any mail program).
  It is also sent by SMTP only if SMTP_HOST is set. Off by default.
- Webhook: the approved action is POSTed as JSON to WEBHOOK_URL (Slack incoming webhook,
  Make, n8n, Zapier...) only if that variable is set. Off by default.
"""

from __future__ import annotations

import json
import os
import re
import smtplib
import urllib.request
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from typing import Any, Dict, Optional


class Executors:
    def __init__(
        self,
        outbox_dir: Path,
        from_address: Optional[str] = None,
        smtp_host: Optional[str] = None,
        webhook_url: Optional[str] = None,
        webhook_post=None,
        smtp_factory=None,
    ):
        self.outbox_dir = Path(outbox_dir)
        self.from_address = from_address or os.environ.get("MAIL_FROM", "office@crestline.example.com")
        self.smtp_host = smtp_host if smtp_host is not None else os.environ.get("SMTP_HOST", "")
        self.webhook_url = webhook_url if webhook_url is not None else os.environ.get("WEBHOOK_URL", "")
        self._webhook_post = webhook_post or _post_json
        self._smtp_factory = smtp_factory or _smtp_connect

    def build_email(self, item_id: int, to: str, subject: str, body: str) -> EmailMessage:
        msg = EmailMessage()
        msg["From"] = self.from_address
        msg["To"] = to
        msg["Subject"] = subject
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain="crestline.example.com")
        msg["X-Approval-Item"] = str(item_id)
        msg.set_content(body)
        return msg

    def send_email(self, item_id: int, to: Optional[str], subject: str, body: str) -> Dict[str, Any]:
        if not to:
            return {"status": "skipped", "reason": "No recipient address. Nothing was written or sent."}
        msg = self.build_email(item_id, to, subject, body)
        self.outbox_dir.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^a-z0-9]+", "-", subject.lower()).strip("-")[:40] or "reply"
        path = self.outbox_dir / f"item-{item_id:04d}-{safe}.eml"
        path.write_bytes(bytes(msg))
        result: Dict[str, Any] = {"status": "written", "file": str(path), "to": to, "smtp": "off"}
        if self.smtp_host:
            try:
                with self._smtp_factory(self.smtp_host) as smtp:
                    smtp.send_message(msg)
                result["smtp"] = "sent"
            except Exception as exc:  # report, don't crash: the .eml file is still there
                result["smtp"] = f"failed: {type(exc).__name__}"
                result["status"] = "error"
        return result

    def post_webhook(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not self.webhook_url:
            return {"status": "skipped", "reason": "WEBHOOK_URL is not set."}
        try:
            code = self._webhook_post(self.webhook_url, payload)
        except Exception as exc:
            return {"status": "error", "error": type(exc).__name__}
        return {"status": "posted" if 200 <= code < 300 else "error", "http_status": code}

    def run_all(self, item: Dict[str, Any], final: Dict[str, Any], approvals: list) -> Dict[str, Any]:
        reply = final["draft_reply"]
        action = final["proposed_action"]
        email_result = self.send_email(item["id"], final.get("reply_to"), reply["subject"], reply["body"])
        if action["type"] == "no_action":
            hook_result = {"status": "skipped", "reason": "Action is no_action."}
        else:
            hook_result = self.post_webhook({
                "item_id": item["id"],
                "summary": final.get("summary"),
                "priority": final.get("priority"),
                "action": action["type"],
                "vendor": action.get("vendor"),
                "description": action["description"],
                "estimated_cost": final.get("estimated_cost"),
                "approved_by": approvals,
                # Slack incoming webhooks display the "text" field.
                "text": f"[Approved] #{item['id']} {final.get('priority', '').upper()}: {action['description']}",
            })
        return {"email": email_result, "webhook": hook_result}


def _post_json(url: str, payload: Dict[str, Any]) -> int:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status


def _smtp_connect(host: str):
    port = int(os.environ.get("SMTP_PORT", "587"))
    smtp = smtplib.SMTP(host, port, timeout=15)
    smtp.starttls()
    user, password = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASSWORD")
    if user and password:
        smtp.login(user, password)
    return smtp
