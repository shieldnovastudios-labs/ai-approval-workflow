"""Submit an item from the terminal and print Claude's suggestion.

    python submit.py samples/burst-pipe.txt --from "Dana Reyes <dana@example.com>"
    python submit.py note.txt --source internal_note --by "Sam (front desk)"

The item goes into the same review queue as the web form (same database). Nothing is
sent: approve or reject it in the dashboard.
"""

from __future__ import annotations

import argparse
import json
import sys
from email.utils import parseaddr
from pathlib import Path

from workflow import build_workflow

BASE_DIR = Path(__file__).resolve().parent


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Submit an item to the review queue.")
    p.add_argument("file", help="text file with the email, request, quote or note ('-' for stdin)")
    p.add_argument("--from", dest="sender", default="", help='sender, e.g. "Dana Reyes <dana@example.com>"')
    p.add_argument("--subject", default=None)
    p.add_argument("--source", default="tenant_email",
                   choices=["tenant_email", "maintenance_request", "vendor_quote", "internal_note", "other"])
    p.add_argument("--by", default="cli", help="who is submitting (shown in the audit log)")
    args = p.parse_args(argv)

    body = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
    name, email = parseaddr(args.sender)
    item = build_workflow(BASE_DIR).submit(
        body=body, submitted_by=args.by, source=args.source,
        sender_name=name or None, sender_email=email or None, subject=args.subject,
    )
    if item["status"] == "suggestion_failed":
        print(f"Item #{item['id']} saved, but no suggestion: {item['error']}", file=sys.stderr)
        return 1
    s = item["suggestion"]
    print(f"Item #{item['id']} is waiting for review.\n")
    print(f"  Priority:   {s['priority']}  ({s['rule_id']}: \"{s['rule_quote']}\")")
    print(f"  Action:     {s['proposed_action']['type']} - {s['proposed_action']['description']}")
    print(f"  Cost:       {s['estimated_cost'] if s['estimated_cost'] is not None else 'not stated'}")
    print(f"  Confidence: {s['confidence']}")
    for q in s["questions_for_reviewer"]:
        print(f"  Question:   {q}")
    for w in s["warnings"]:
        print(f"  Warning:    {w}")
    if item["needs_manager"]:
        print("  Needs a manager's second approval (above the spending limit).")
    print("\nDraft reply:\n" + json.dumps(s["draft_reply"], indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
