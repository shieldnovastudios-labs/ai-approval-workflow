"""Web server: the review dashboard and a small JSON API.

Run:  uvicorn app:app --port 8000      then open http://localhost:8000
Demo: http://localhost:8000/?demo=1     (sample data in the browser, no API calls)

Note: there is no login. Reviewer name and role are typed into the form. Put real
authentication in front of this before using it with real data (see README).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from workflow import Workflow, WorkflowError, build_workflow

BASE_DIR = Path(__file__).resolve().parent
log = logging.getLogger("approval-workflow")


class SubmitRequest(BaseModel):
    body: str = Field(..., min_length=1, max_length=20000)
    submitted_by: str = Field(..., min_length=1, max_length=100)
    source: str = Field("tenant_email", max_length=40)
    sender_name: Optional[str] = Field(None, max_length=200)
    sender_email: Optional[str] = Field(None, max_length=254)
    subject: Optional[str] = Field(None, max_length=300)


class ApproveRequest(BaseModel):
    reviewer: str = Field(..., min_length=1, max_length=100)
    role: str = "staff"
    edits: Optional[Dict[str, Any]] = None


class RejectRequest(BaseModel):
    reviewer: str = Field(..., min_length=1, max_length=100)
    role: str = "staff"
    reason: str = Field(..., max_length=2000)


def create_app(workflow: Optional[Workflow] = None) -> FastAPI:
    app = FastAPI(title="AI Approval Workflow", docs_url=None, redoc_url=None)
    app.state.wf = workflow  # created lazily so importing the module never touches disk

    def wf() -> Workflow:
        if app.state.wf is None:
            app.state.wf = build_workflow(BASE_DIR)
        return app.state.wf

    def guard(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except WorkflowError as exc:
            raise HTTPException(exc.code, str(exc))

    @app.get("/config")
    def config():
        w = wf()
        return {
            "model": w.suggester.model,
            "spending_limit": w.spending_limit,
            "vendors": w.playbook.vendors,
            "email_mode": "smtp" if w.executors.smtp_host else "outbox files only",
            "webhook": bool(w.executors.webhook_url),
        }

    @app.post("/items")
    def submit(body: SubmitRequest):
        return guard(wf().submit, **body.model_dump())

    @app.get("/items")
    def list_items(status: Optional[str] = None):
        return wf().list(status)

    @app.get("/items/{item_id}")
    def get_item(item_id: int):
        return guard(wf().get, item_id)

    @app.post("/items/{item_id}/approve")
    def approve(item_id: int, body: ApproveRequest):
        return guard(wf().approve, item_id, body.reviewer, body.role, body.edits)

    @app.post("/items/{item_id}/reject")
    def reject(item_id: int, body: RejectRequest):
        return guard(wf().reject, item_id, body.reviewer, body.role, body.reason)

    @app.get("/corrections")
    def corrections(limit: int = 20):
        return wf().corrections(limit=limit)

    @app.get("/audit.csv")
    def audit_csv():
        return PlainTextResponse(
            wf().audit_csv(), media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="audit-log.csv"'},
        )

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(BASE_DIR / "static" / "index.html")

    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
    return app


app = create_app()
