import copy
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from executors import Executors  # noqa: E402
from playbook import Playbook  # noqa: E402
from suggest import Suggester  # noqa: E402
from workflow import Workflow  # noqa: E402

PLAYBOOK = Playbook.from_folder(ROOT / "playbook")
SAMPLES = ROOT / "samples"


def good_suggestion(**overrides):
    s = {
        "category": "maintenance",
        "priority": "urgent",
        "rule_id": "P2",
        "rule_quote": "An active water leak (water coming through a ceiling, wall or floor, a burst pipe, or an overflowing toilet that will not stop) is urgent.",
        "priority_reason": "A burst pipe is leaking into the unit below.",
        "language": "en",
        "summary": "Burst pipe in 3B",
        "draft_reply": {"subject": "Re: Burst pipe", "body": "Hi Dana,\n\nWe are contacting a plumber now.\n\nCrestline Property Management"},
        "proposed_action": {"type": "dispatch_vendor", "vendor": "Rapid Flow Plumbing", "description": "Emergency plumber to 3B."},
        "estimated_cost": None,
        "cost_quote": None,
        "confidence": "high",
        "questions_for_reviewer": [],
        "injection_suspected": False,
        "injection_note": None,
    }
    for k, v in overrides.items():
        s[k] = v
    return copy.deepcopy(s)


def fake_response(payload, stop_reason="end_turn", model="claude-sonnet-5-5"):
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        stop_reason=stop_reason,
        model=model,
    )


class Env:
    """A workflow wired to a mocked Claude client, a temp database and a recording webhook."""

    def __init__(self, tmp_path):
        self.client = MagicMock()
        self.client.beta.messages.create.return_value = fake_response(good_suggestion())
        self.webhook_calls = []
        self.executors = Executors(
            tmp_path / "outbox",
            smtp_host="",
            webhook_url="https://hooks.example.com/test",
            webhook_post=lambda url, payload: self.webhook_calls.append((url, payload)) or 200,
        )
        self.outbox = tmp_path / "outbox"
        self.wf = Workflow(
            str(tmp_path / "test.sqlite3"),
            Suggester(PLAYBOOK, client=self.client, model="claude-sonnet-5-5"),
            self.executors,
            spending_limit=1000,
            learning_examples=5,
        )

    def respond(self, payload, **kw):
        self.client.beta.messages.create.return_value = fake_response(payload, **kw)

    def submit(self, body=None, **kw):
        body = body or (SAMPLES / "burst-pipe.txt").read_text()
        kw.setdefault("submitted_by", "Sam")
        kw.setdefault("sender_email", "dana@example.com")
        return self.wf.submit(body=body, **kw)

    def outbox_files(self):
        return sorted(self.outbox.glob("*.eml")) if self.outbox.exists() else []


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)
