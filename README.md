# AI Approval Workflow (human in the loop)

**Live demo (sample data, no AI calls):** https://shieldnovastudios-labs.github.io/ai-approval-workflow/

**AI suggests, a person approves, only then it happens.**

Staff paste in an incoming item (a tenant email, a maintenance request, a vendor quote, a note). The Claude API reads it together with the company's own rules and suggests what to do: how urgent it is and why, a draft reply, and the next action. A person reviews the suggestion in a simple dashboard and approves it, edits it, or rejects it. Only an approved suggestion is acted on, and every step is written to an audit log.

Built by **ShieldNova Studios** as a working demo. The sample business, **Crestline Property Management**, is fictional, and so are its rules, vendors, people, addresses, phone numbers (555) and email addresses (example.com).

![The review dashboard in sample mode: a queue of incoming items on the left, and the AI's suggestion for a $4,850 roofing quote on the right, with the playbook rule it used, the cost copied from the quote, a question for the reviewer and a note that a manager must also approve](docs-img/dashboard.png)

## What it does, in plain words

1. **Submit.** Someone pastes an item into the web form (or sends it from the terminal or another system).
2. **Suggest.** Claude reads the item and your playbook (priority rules, approved vendors, spending limits, how you reply) and returns a suggestion in a fixed format:
   - a category and a priority, **with the exact playbook rule it used, quoted**;
   - a draft reply to the tenant or vendor, in their language;
   - a proposed action (dispatch a listed vendor, ask for a second quote, forward to the manager, reply only, or nothing);
   - the cost, **only if the item states one** (otherwise "not stated");
   - how confident it is, and questions for the reviewer when information is missing.
3. **Review.** The suggestion waits in the review queue. The reviewer can approve it, edit any part and then approve, or reject it with a reason.
4. **Act.** After approval, and only then: the reply is written as an email file (and sent, if you connect your mail server), and the action is posted to your other tools (Slack, Make, n8n, Zapier) if you connect a webhook. Jobs above the spending limit need a **second approval from a manager** first.
5. **Audit log.** Who submitted it, what the AI suggested and with which model, what the reviewer changed (word by word), who approved or rejected and when, and what was sent. Viewable per item and downloadable as a CSV file.
6. **Learning from corrections.** Edits and rejections are listed under "What reviewers changed", and the most recent few are shown to Claude with each new item as examples of what your team prefers.

## Why a person in the loop

AI is good at reading a messy email and drafting a sensible first answer. It can still misread a situation, pick the wrong vendor, or be tricked by text in the email. In this workflow none of that can leave the building on its own: the AI has no way to send an email or call a vendor. It writes suggestions; people make decisions.

## How it stays honest

- **Approval is enforced in code, not just in the screen.** Emails and webhooks run only from the approve step, only for an item that is waiting for review, and the status change happens in a single database step, so a double click or two reviewers at once cannot send twice. There are tests for this.
- **Fixed format, checked twice.** The API is asked for JSON in an exact schema (structured outputs), and the answer is validated again in code. An answer that does not fit is refused and the item is marked "No suggestion" for a person to handle; it is never shown as a half-valid suggestion.
- **It shows its reasoning source.** Every priority cites a playbook rule by ID with the rule's words. The code checks that quote against the playbook and warns the reviewer if it does not match.
- **No invented costs.** A cost must be copied from the item. If the quoted words are not in the item, or the number does not match them, the cost is removed and the reviewer is told.
- **Approved vendors only.** A "dispatch vendor" action cannot be approved unless the vendor is on your list.
- **The AI never chooses who gets an email.** Replies go to the sender's address from the submission (or the address the reviewer types), never to an address the AI wrote.
- **Prompt injection.** Item text is passed to Claude as data inside tags, with instructions never to follow commands found in it. A simple keyword check flags suspicious text as well, independent of the model. Flagged items are shown in red. Even if a trick worked, the result would still be only a suggestion waiting for a person.
- **Spending limit.** Above `SPENDING_LIMIT` (default $1,000), a different person with the manager role must approve as well. Lowering the cost in an edit does not skip this.
- **Everything is logged** in the audit table, including which model made each suggestion.

## Cost

You pay for your own API usage on your own Anthropic account (pay-as-you-go, billed by Anthropic). There is no fee from this code.

**Rough estimate, not a quote.** The default model is Claude Sonnet 5.5, listed at $2 per million input tokens and $10 per million output tokens at the time of writing. One item sends about 3,000–4,000 input tokens (the instructions and playbook, a few recent reviewer corrections, and the item) and gets roughly 1,000–1,500 output tokens back (the suggestion plus the model's internal reasoning). That is about **1.5 to 2.5 cents per item**, or roughly **$15–25 per 1,000 items**. Longer playbooks, long emails and more correction examples cost more.

To spend much less, set `SUGGEST_MODEL=claude-haiku-5-5` (listed at $0.10 / $0.50 per million tokens: well under a cent per item). It is less careful on unclear or tricky items, so try it on a week of your real items before switching. Check current prices on [Anthropic's pricing page](https://www.anthropic.com/pricing) and set a monthly spend limit in the Anthropic Console.

The instructions and playbook are marked for **prompt caching**. With the short sample playbook this may be below the minimum size the API caches, so expect no saving until your playbook is longer.

## Quick start

Requires Python 3.9 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

uvicorn app:app --port 8000
```

- **Sample mode, no API key needed:** open http://localhost:8000/?demo=1. Six sample items (a burst pipe, a noisy neighbour, a roofing quote above the limit, a vague request, a Spanish-language email, and a prompt-injection attempt) plus two finished ones. The suggestions in sample mode were written by hand in the exact format the code produces; they are not recorded model output. Approving and rejecting there only changes the page.
- **Live mode:** copy `.env.example` to `.env`, add your Anthropic API key, load it (`export $(grep -v '^#' .env | xargs)`) and restart. Open http://localhost:8000 and use **+ New item**.

From the terminal:

```bash
python submit.py samples/burst-pipe.txt --from "Dana Reyes <dana@example.com>"
python submit.py samples/roof-quote.txt --source vendor_quote --by "Priya"
```

The item lands in the same review queue; approve or reject it in the dashboard.

From another system (a form, an inbox rule, Zapier): `POST /items` with JSON `{"body": "...", "submitted_by": "...", "sender_email": "..."}`.

## Connecting email and other tools

- **Email.** Approved replies are always saved as `.eml` files in `outbox/` (open them in any mail program). To also send them, set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` and `MAIL_FROM`. Off by default.
- **Webhook.** Set `WEBHOOK_URL` to a Slack incoming webhook, or a Make / n8n / Zapier webhook. Each approved action is posted as JSON (item, priority, action, vendor, description, cost, who approved, and a `text` line Slack displays). That is where you connect your own tools: create the work order, text the vendor, update the property system. Off by default.

## Using your own playbook

The rules live in plain Markdown files in `playbook/`. Edit them, or replace them with your own:

- Give each rule an ID in bold at the start of a line, like `- **P1:** No heat ... is urgent.` The AI must quote these, and the code checks the quotes.
- Keep the vendor table format (`| Vendor | Trade | ... |`): the first column is the list of vendors that can be approved.
- Keep the spending limit in the playbook and `SPENDING_LIMIT` the same number.

Restart the server after changes. To use another folder: `PLAYBOOK_DIR=/path/to/rules`.

## How the "learning" works (and its limits)

This does not train or fine-tune a model. It is simpler: the last few edits and rejections (5 by default, `LEARNING_EXAMPLES`) are added to the request for each new item as examples, without reviewer names. If reviewers keep shortening replies or keep rejecting a certain vendor, new suggestions tend to follow. It is a nudge, not a guarantee, and the playbook always wins. When you notice the same correction again and again, write it into the playbook as a rule; that is more reliable. Set `LEARNING_EXAMPLES=0` to turn it off.

## Settings

| Variable | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | (needed for live mode) | Your key. Read only from the environment, never stored in code. |
| `SUGGEST_MODEL` | `claude-sonnet-5-5` | Which Claude model writes the suggestions. `claude-haiku-5-5` is the cheaper option. |
| `SUGGEST_EFFORT` | `medium` | How much the model thinks: `low`, `medium` or `high`. Higher is slower and costs more. |
| `SPENDING_LIMIT` | `1000` | Above this cost a manager must also approve. |
| `LEARNING_EXAMPLES` | `5` | Recent reviewer corrections added to each request. `0` turns it off. |
| `PLAYBOOK_DIR` | `playbook` | Folder with your rules. |
| `DB_PATH` | `approvals.sqlite3` | SQLite database (items and audit log). |
| `OUTBOX_DIR` | `outbox` | Where approved emails are saved. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | off | Send approved emails through your mail server. |
| `WEBHOOK_URL` | off | Post approved actions to Slack, Make, n8n or Zapier. |

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

No API key or network needed: the Claude client is replaced by a mock that returns prepared answers. The tests cover: bad model output is rejected by the schema check, nothing is sent before approval, approving twice is refused, rejecting records the reason, edit-then-approve sends the edited text and logs the difference, the spending limit needs a different manager, unlisted vendors cannot be approved, the injection sample is flagged and nothing runs from it, invented costs are removed, the audit log and CSV export, and that reviewer corrections reach the next prompt. Because the model is mocked, the tests prove the code's rules, not the quality of the AI's suggestions; judge that on your own items in live mode.

## No-code version

The same pattern can be built without code in n8n or Make: a form or inbox trigger, an AI step that returns JSON, an approval step (for example a Slack message with Approve / Reject buttons), then the action. That is quicker to set up and easy to change, but the approval rules live in the tool's settings rather than in tested code. This repository is the code version; it does not include an n8n or Make workflow file.

## Before using it with real data

- **Add real login.** There is no authentication: reviewers type their name and pick "staff" or "manager". That is fine for a demo, not for real use. Put the dashboard behind your company login (for example an identity-aware proxy or SSO) and take the role from there.
- **Privacy.** Items are stored in the SQLite file and sent to Anthropic's API to produce suggestions. See Anthropic's privacy and data-retention terms for your account, and keep the database somewhere backed up and private.
- **One server process.** SQLite with a single process is right for a small office. For several servers, move to a proper database.
- **AI suggestions can be wrong.** That is the reason for the review step. Read the original item before approving, especially when the dashboard shows a warning or low confidence.
- Not for legal, medical or financial advice.

## Project layout

```
app.py              web server: review dashboard and JSON API
workflow.py         the approval rules, status changes, audit log, CSV, corrections
suggest.py          the Claude request, output schema and checks (validation, costs, rules, injection)
executors.py        what happens after approval: .eml outbox, optional SMTP, optional webhook
playbook.py         loads the rules, vendor list and rule IDs from playbook/
submit.py           submit an item from the terminal
make_demo.py        builds the sample data and the static demo in pages/
playbook/           sample company rules (fictional)
samples/            sample items and the hand-written demo suggestions
static/             the dashboard (HTML, CSS, vanilla JS, no build step)
pages/              static copy of the dashboard in sample mode, for GitHub Pages or any static host
tests/              pytest tests, Claude client mocked
```

## License

MIT. See [LICENSE](LICENSE). Copyright (c) 2026 ShieldNova Studios.
