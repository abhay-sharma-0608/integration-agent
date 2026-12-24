"""Sends each shop order to the stock and accounts apps, in the shape each one wants."""
import json

from . import apps
from .db import connect

APPS = ("stock", "accounts")
TRIES = 3


def read_price(value):
    """'₹1,299.00' becomes 1299. Anything unclear stays as it was, so the accounts app can refuse it."""
    if not isinstance(value, str):
        return value
    bare = value.replace("₹", "").replace(",", "").strip()
    try:
        number = float(bare)
    except ValueError:
        return value
    if not 0 <= number < 1e12:  # also refuses nan and inf
        return value
    return int(number) if number == int(number) else number


def translate(order: dict, app: str, rules: list[dict]) -> dict:
    """The shop's order, rewritten for one app. Rules are the fixes a person approved, oldest first."""
    code, total = order["code"], order["total"]
    for r in rules:
        if r["kind"] == "map_code" and code == r["old"]:
            code = r["new"]
        elif r["kind"] == "read_prices":
            total = read_price(total)
    if app == "stock":
        body = {"order": order["order"], "code": code, "quantity": order["quantity"]}
    else:
        body = {"order": order["order"], "customer": order["customer"], "amount": total, "date": order["placed_on"]}
    for r in rules:
        if r["kind"] == "rename_field" and r["app"] == app and r["old"] in body:
            body = {r["new"] if k == r["old"] else k: v for k, v in body.items()}
    return body


def rules(db, demo: str) -> list[dict]:
    return [dict(zip(("id", "app", "kind", "old", "new"), r)) for r in
            db.execute("SELECT id, app, kind, old, new FROM fixes WHERE demo = ? AND status = 'approved' ORDER BY id", (demo,)).fetchall()]


def changes(db, demo: str) -> list[str]:
    return json.loads(db.execute("SELECT changes FROM demos WHERE id = ?", (demo,)).fetchone()[0])


def deliver(demo: str, number: int, app: str) -> None:
    """Send one order to one app. The app saves its side first; if its reply is lost, sending again is safe
    because the receipt stays the same."""
    reply = body = None
    attempts = 0
    while reply is None and attempts < TRIES:
        attempts += 1
        with connect() as db:
            row = db.execute("SELECT body FROM orders WHERE demo = ? AND number = ?", (demo, number)).fetchone()
            if row is None:
                return  # the visitor started over meanwhile
            order = json.loads(row[0])
            body = translate(order, app, rules(db, demo))
            reply = apps.receive(db, demo, app, f"{number}-{app}", body, changes(db, demo))
            lost = db.execute("UPDATE demos SET lose_reply = lose_reply - 1 WHERE id = ? AND lose_reply > 0 AND ? = 'stock'", (demo, app)).rowcount
        if lost:
            reply = None  # the app did the work, but its answer never arrived
    reply = reply or {"error": "no_reply", "message": "The app didn't answer."}
    with connect() as db:
        # A slower, older attempt must not turn a finished job back into a failed one.
        db.execute("""UPDATE jobs SET status = ?, attempts = attempts + ?, sent = ?, reply = ?, repeated = MAX(repeated, ?)
                      WHERE demo = ? AND number = ? AND app = ? AND status != 'done'""",
                   ("done" if reply.get("ok") else "failed", attempts, json.dumps(body, ensure_ascii=False),
                    json.dumps(reply, ensure_ascii=False), int(attempts > 1 and bool(reply.get("repeated"))), demo, number, app))


def add_order(db, demo: str, item: str, quantity: int = 1) -> int:
    number = db.execute("SELECT COALESCE(MAX(number), 5000) + 1 FROM orders WHERE demo = ?", (demo,)).fetchone()[0]
    order = apps.write_order(number, item, quantity, changes(db, demo))
    db.execute("INSERT INTO orders VALUES (?, ?, ?)", (demo, number, json.dumps(order, ensure_ascii=False)))
    db.execute("INSERT INTO jobs (demo, number, app) VALUES (?, ?, 'stock'), (?, ?, 'accounts')", (demo, number, demo, number))
    return number


def failed(db, demo: str, app: str) -> list[int]:
    return [r[0] for r in db.execute("SELECT number FROM jobs WHERE demo = ? AND app = ? AND status != 'done' ORDER BY number", (demo, app)).fetchall()]
