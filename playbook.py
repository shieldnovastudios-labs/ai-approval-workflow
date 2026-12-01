"""Load the company's rules ("playbook") from Markdown files and answer simple questions about them.

The playbook is sent to Claude with every item, and it is also used by the code to
double-check Claude's answer: the rule it quotes must really exist, and the vendor it
proposes must be on the approved list.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

RULE_RE = re.compile(r"\*\*([A-Z]\d+):\*\*\s*(.+)")


def normalize(text: str) -> str:
    """Lower-case, unify quotes/dashes and collapse whitespace, for forgiving quote matching."""
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = text.replace("–", "-").replace("—", "-").replace("**", "")
    return re.sub(r"\s+", " ", text).strip().lower()


@dataclass
class Playbook:
    text: str                 # all files joined, exactly as sent to Claude
    rules: Dict[str, str]     # "P1" -> "No heat in a unit between ..."
    vendors: List[str]        # exact names from the vendor table

    @classmethod
    def from_folder(cls, folder: Path) -> "Playbook":
        parts = []
        rules: Dict[str, str] = {}
        vendors: List[str] = []
        files = sorted(p for p in Path(folder).iterdir() if p.suffix in (".md", ".txt"))
        if not files:
            raise RuntimeError(f"No playbook files found in {folder}")
        for path in files:
            content = path.read_text(encoding="utf-8")
            parts.append(f"=== {path.name} ===\n{content.strip()}")
            for line in content.splitlines():
                m = RULE_RE.search(line)
                if m:
                    rules[m.group(1)] = m.group(2).strip()
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if line.lstrip().startswith("|") and len(cells) >= 2:
                    name = cells[0]
                    if name and name.lower() != "vendor" and not set(name) <= set("-: "):
                        vendors.append(name)
        return cls(text="\n\n".join(parts), rules=rules, vendors=vendors)

    def quote_is_real(self, rule_id: str, quote: str) -> bool:
        """True if `rule_id` exists and `quote` is a (normalized) piece of that rule's text."""
        rule = self.rules.get((rule_id or "").strip().upper())
        if not rule or not quote or len(quote.strip()) < 8:
            return False
        q = normalize(quote).strip(" .\"'")
        return q in normalize(rule)

    def has_vendor(self, name: str) -> bool:
        return normalize(name or "") in {normalize(v) for v in self.vendors}
