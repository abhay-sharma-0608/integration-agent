"""The only changes a fix can make, and the test every fix must pass before a person sees it.

A fix is data, never code: map one item code, rename one field, or read prices written as text.
"""
import json

from . import apps, sync

FITS = {"map_code": ("unknown_code",), "rename_field": ("missing_field", "unknown_field"), "read_prices": ("not_a_number",)}


class BadFix(ValueError):
    """The fix can't be used. The message is shown to the AI so it can try again."""


def job(db, demo: str, app: str, number: int) -> dict | None:
    row = db.execute("""SELECT j.sent, j.reply, o.body FROM jobs j JOIN orders o ON o.demo = j.demo AND o.number = j.number
                        WHERE j.demo = ? AND j.app = ? AND j.number = ? AND j.status = 'failed'""", (demo, app, number)).fetchone()
    return {"sent": json.loads(row[0]), "reply": json.loads(row[1]), "order": json.loads(row[2])} if row else None


def test(db, demo: str, app: str, number: int, fix: dict) -> dict:
    """Try a fix on the stored orders without sending anything. Raises BadFix unless it solves this problem."""
    kind, old, new = fix["kind"], fix.get("old"), fix.get("new")
    this = job(db, demo, app, number)
    if this is None:
        raise BadFix("This order isn't failing any more.")
    error = this["reply"]["error"]
    if error not in FITS.get(kind, ()):
        raise BadFix(f"The fix {kind!r} doesn't apply to the error {error!r}.")
    changes, rules = sync.changes(db, demo), sync.rules(db, demo)
    items = {r["code"]: r["name"] for r in db.execute("SELECT code, name FROM stock WHERE demo = ?", (demo,)).fetchall()}
    warning = ""
    if kind == "map_code":
        if old != this["sent"]["code"]:
            raise BadFix(f"The code that failed is {this['sent']['code']!r}, not {old!r}.")
        if new not in items:
            raise BadFix(f"The stock app has no item with the code {new!r}.")
        if items[new].lower() != this["order"]["item"].lower():
            warning = f"The names don't match: the shop sold {this['order']['item']}, but {new} is {items[new]}."
    elif kind == "rename_field":
        if old not in this["sent"] or old in apps.docs(app, changes):
            raise BadFix(f"{old!r} isn't a field that needs renaming.")
        if new not in apps.docs(app, changes) or new in this["sent"]:
            raise BadFix(f"{new!r} isn't a field the app is missing.")
        if old != "customer" or new != apps.customer_field(changes):  # the docs describe this field as the customer's name
            warning = f"Check that {old} and {new} mean the same thing."

    after = [*rules, {"kind": kind, "app": app, "old": old, "new": new}]

    def refused(order: dict, with_rules: list[dict]) -> dict | None:
        return apps.problem(app, sync.translate(order, app, with_rules), changes, items)

    now = refused(this["order"], after)
    if now and now["message"] == this["reply"]["message"]:
        raise BadFix(f"The app would still refuse the order: {now['message']}")
    fixed = broken = 0
    for r in db.execute("""SELECT o.body, j.status, j.reply FROM jobs j JOIN orders o ON o.demo = j.demo AND o.number = j.number
                           WHERE j.demo = ? AND j.app = ?""", (demo, app)).fetchall():
        order = json.loads(r[0])
        before, then = refused(order, rules), refused(order, after)
        if r[1] == "failed" and json.loads(r[2])["message"] == this["reply"]["message"]:
            fixed += then is None or then["message"] != this["reply"]["message"]
        broken += before is None and then is not None
    if broken:
        raise BadFix(f"This fix would break {broken} order(s) that work now.")
    return {"fixed": fixed, "broken": broken, "warning": warning, "next": now["message"] if now else "",
            "before": this["sent"], "after": sync.translate(this["order"], app, after)}
