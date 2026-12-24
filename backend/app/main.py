import json
import time
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Path, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import agent, apps, fixes, sync, turso, visitors
from .config import settings
from .db import connect, count, forget_old, used

app = FastAPI(title="Integration Agent", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.allowed_origins.split(",") if o.strip()],
                   allow_methods=["GET", "POST"], allow_headers=["content-type"], allow_credentials=True)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=[h.strip() for h in settings.allowed_hosts.split(",")])


@app.exception_handler(turso.DatabaseError)
def database_down(request, error) -> JSONResponse:
    print("Database problem:", error)  # for the server's log
    return JSONResponse({"detail": "The demo's database isn't answering. Please try again in a minute."}, 503)


@app.exception_handler(RequestValidationError)
def bad_request(request, error) -> JSONResponse:
    return JSONResponse({"detail": "That request isn't valid."}, 422)


class NewOrder(BaseModel):
    kind: Literal["normal", "new_code", "new_field", "text_prices", "lost_reply", "empty_stock"] = "normal"


class Problem(BaseModel):
    app: Literal["stock", "accounts"]
    number: int = Field(ge=1, le=10**9)


class Decision(BaseModel):
    decision: Literal["approve", "reject", "undo"]


def _state(demo: str | None) -> dict:
    ai = "Groq" if settings.groq_api_key else None
    if demo is None:
        return {"started": False, "ai": ai}
    with connect(write=False) as db:
        found = db.execute("SELECT changes FROM demos WHERE id = ?", (demo,)).fetchone()
        if not found:
            return {"started": False, "ai": ai}
        jobs: dict[int, dict] = {}
        problems: dict[tuple, dict] = {}
        for r in db.execute("SELECT number, app, status, attempts, sent, reply, repeated FROM jobs WHERE demo = ? ORDER BY number", (demo,)).fetchall():
            reply = apps.load(r["reply"])
            jobs.setdefault(r["number"], {})[r["app"]] = {"status": r["status"], "attempts": r["attempts"], "sent": apps.load(r["sent"]),
                                                          "reply": reply, "repeated": bool(r["repeated"])}
            if r["status"] == "failed":
                p = problems.setdefault((r["app"], reply["message"]), {"app": r["app"], "error": reply["error"], "message": reply["message"], "orders": [], "fix": None})
                p["orders"].append(r["number"])
        orders = [{**json.loads(r["body"]), "jobs": jobs.get(r["number"], {})}
                  for r in db.execute("SELECT number, body FROM orders WHERE demo = ? ORDER BY number DESC", (demo,)).fetchall()]
        in_use = []
        for r in db.execute("SELECT * FROM fixes WHERE demo = ? AND status IN ('suggested', 'approved') ORDER BY id", (demo,)).fetchall():
            fix = {k: r[k] for k in ("id", "app", "kind", "old", "new", "explanation", "source", "notice")} | {"test": json.loads(r["test"])}
            if r["status"] == "approved":
                in_use.append(fix)
            elif (r["app"], r["problem"]) in problems:
                problems[(r["app"], r["problem"])]["fix"] = fix
        stock = [dict(zip(("code", "name", "quantity"), r)) for r in
                 db.execute("SELECT code, name, quantity FROM stock WHERE demo = ? ORDER BY name", (demo,)).fetchall()]
        invoices, amount = db.execute("SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM invoices WHERE demo = ?", (demo,)).fetchone()
    return {"started": True, "ai": ai, "changes": json.loads(found[0]), "orders": orders, "problems": list(problems.values()), "rules": in_use,
            "stock": stock, "invoices": invoices, "invoiced": amount, "full": len(orders) >= settings.max_orders}


@app.get("/api/state")
def state(request: Request) -> dict:
    return _state(visitors.known(request))


@app.post("/api/start", status_code=201)
def start(request: Request, response: Response) -> dict:
    """A fresh demo with three orders that already went through. Any earlier demo in this browser is erased."""
    old, network = visitors.known(request), visitors.network(request)
    demo = visitors.new(response)
    with connect() as db:
        forget_old(db)
        if used(db, "demo", network=network) >= settings.network_demos:
            raise HTTPException(429, "Too many demos were started from this connection today. Please come back tomorrow.")
        count(db, "demo", demo, network)
        if old:
            for table in ("orders", "stock", "reservations", "invoices", "jobs", "fixes"):
                db.execute(f"DELETE FROM {table} WHERE demo = ?", (old,))
            db.execute("DELETE FROM demos WHERE id = ?", (old,))
            db.execute("UPDATE usage SET demo = ? WHERE demo = ?", (demo, old))  # starting over doesn't reset the AI limit
        db.execute("INSERT INTO demos (id, created_at) VALUES (?, ?)", (demo, time.time()))
        apps.set_up(db, demo)
        numbers = [sync.add_order(db, demo, item, n) for item, n in (("LAMP-CER", 1), ("CUSH-COT", 4), ("TRAY-WOOD", 1))]
    _send(demo, numbers)
    return _state(demo)


def _send(demo: str, numbers: list[int], only: tuple[str, ...] = sync.APPS) -> None:
    for number in numbers:
        for name in only:
            sync.deliver(demo, number, name)


def _demo(request: Request) -> str:
    demo = visitors.required(request)
    with connect(write=False) as db:
        if not db.execute("SELECT 1 FROM demos WHERE id = ?", (demo,)).fetchone():
            raise HTTPException(404, "This demo has ended. Reload the page to start a new one.")
    return demo


@app.post("/api/orders", status_code=201)
def new_order(body: NewOrder, request: Request) -> dict:
    """Place an order, after the change the visitor asked for."""
    demo = _demo(request)
    with connect() as db:
        total = db.execute("SELECT COUNT(*) FROM orders WHERE demo = ?", (demo,)).fetchone()[0]
        if total >= settings.max_orders:
            raise HTTPException(429, f"This demo holds up to {settings.max_orders} orders. Start over to place more.")
        changes = sync.changes(db, demo)
        if body.kind in ("new_code", "new_field", "text_prices") and body.kind not in changes:
            db.execute("UPDATE demos SET changes = ? WHERE id = ?", (json.dumps([*changes, body.kind]), demo))
        item = {"new_code": "LAMP-CER", "new_field": "CUSH-COT", "text_prices": "LAMP-CER", "lost_reply": "CLOCK-WALL",
                "empty_stock": "TRAY-WOOD"}.get(body.kind, list(apps.ITEMS)[total % len(apps.ITEMS)])
        if body.kind == "lost_reply":
            db.execute("UPDATE demos SET lose_reply = 1 WHERE id = ?", (demo,))
        if body.kind == "empty_stock":
            db.execute("UPDATE stock SET quantity = 0 WHERE demo = ? AND code = ?", (demo, item))
        number = sync.add_order(db, demo, item)
    _send(demo, [number])
    return _state(demo)


@app.post("/api/resume")
def resume(request: Request) -> dict:
    """Finish orders that were interrupted, for example because the server stopped. Sending one again is safe."""
    demo = _demo(request)
    with connect(write=False) as db:
        waiting = db.execute("SELECT number, app FROM jobs WHERE demo = ? AND status = 'waiting' ORDER BY number", (demo,)).fetchall()
    for number, name in waiting:
        sync.deliver(demo, number, name)
    return _state(demo)


@app.post("/api/diagnose")
def diagnose(body: Problem, request: Request) -> dict:
    demo = _demo(request)
    agent.diagnose(demo, visitors.network(request), body.app, body.number)
    return _state(demo)


@app.post("/api/retry")
def retry(body: Problem, request: Request) -> dict:
    demo = _demo(request)
    with connect(write=False) as db:
        numbers = sync.failed(db, demo, body.app)
    _send(demo, [n for n in numbers if n == body.number], (body.app,))
    return _state(demo)


@app.post("/api/restock")
def restock(request: Request) -> dict:
    """The person's own fix for an empty shelf, followed by a retry."""
    demo = _demo(request)
    with connect() as db:
        db.execute("UPDATE stock SET quantity = 10 WHERE demo = ? AND quantity < 10", (demo,))
        numbers = sync.failed(db, demo, "stock")
    _send(demo, numbers, ("stock",))
    return _state(demo)


@app.post("/api/fixes/{fix_id}")
def decide(fix_id: Annotated[int, Path(ge=1, le=10**15)], body: Decision, request: Request) -> dict:
    demo = _demo(request)
    numbers: list[int] = []
    with connect() as db:
        fix = db.execute("SELECT * FROM fixes WHERE id = ? AND demo = ?", (fix_id, demo)).fetchone()
        if not fix or fix["status"] != ("approved" if body.decision == "undo" else "suggested"):
            raise HTTPException(409, "This was already decided.")
        if body.decision == "approve":
            if fix["kind"] == "person":
                raise HTTPException(409, "There is no fix to approve here.")
            try:  # things may have changed since it was suggested
                fixes.test(db, demo, fix["app"], fix["number"], {k: fix[k] for k in ("kind", "old", "new")})
            except fixes.BadFix as e:
                raise HTTPException(409, f"This fix no longer passes its test. {e}") from e
            numbers = sync.failed(db, demo, fix["app"])
        status = {"approve": "approved", "reject": "rejected", "undo": "undone"}[body.decision]
        db.execute("UPDATE fixes SET status = ? WHERE id = ?", (status, fix_id))
    _send(demo, numbers, (fix["app"],))
    return _state(demo)
