"""Three made-up apps that know nothing about each other or the sync.

The shop writes orders its own way. The stock and accounts apps are strict: they check every request and refuse
anything that doesn't match their own rules, as real ones do.
"""
import json
from datetime import date

ITEMS = {  # what the stock app calls each item: name, price, starting quantity
    "LAMP-CER": ("Ceramic table lamp", 1299, 12),
    "TRAY-WOOD": ("Wooden serving tray", 899, 8),
    "CUSH-COT": ("Cotton cushion cover", 499, 30),
    "CLOCK-WALL": ("Wall clock", 1599, 6),
}
CUSTOMERS = ["Meera Nair", "Kabir Rao", "Tara Das", "Rohan Iyer", "Isha Sen"]
NEW_CODE = "CL-2026-LAMP"  # the shop's new code for the lamp, after it changes
NAMES = {"stock": "Stock app", "accounts": "Accounts app"}


# --- the shop

def write_order(number: int, item: str, quantity: int, changes: list[str]) -> dict:
    name, price, _ = ITEMS[item]
    total = price * quantity
    return {
        "order": number,
        "placed_on": date.today().isoformat(),
        "customer": CUSTOMERS[number % len(CUSTOMERS)],
        "code": NEW_CODE if item == "LAMP-CER" and "new_code" in changes else item,
        "item": name,
        "quantity": quantity,
        "total": f"₹{total:,}.00" if "text_prices" in changes else total,
    }


# --- what each app accepts

def customer_field(changes: list[str]) -> str:
    return "party_name" if "new_field" in changes else "customer"


def docs(app: str, changes: list[str]) -> dict:
    """The app's own instructions, as its makers would publish them."""
    if app == "stock":
        return {"order": "whole number", "code": "one of this app's item codes", "quantity": "whole number, 1 or more"}
    return {"order": "whole number", customer_field(changes): "the customer's name", "amount": "a number, in rupees", "date": "YYYY-MM-DD"}


def problem(app: str, body: dict, changes: list[str], codes) -> dict | None:
    """Why the app would refuse this request, or None. It only looks; nothing is saved."""
    fields = docs(app, changes)
    for name in fields:
        if name not in body:
            return {"error": "missing_field", "field": name, "message": f"The field {name} is required."}
    for name in body:
        if name not in fields:
            return {"error": "unknown_field", "field": name, "message": f"The field {name} isn't known."}
    if app == "stock":
        if body["code"] not in codes:
            return {"error": "unknown_code", "message": f"No item has the code {body['code']}."}
        if type(body["quantity"]) is not int or body["quantity"] < 1:
            return {"error": "bad_quantity", "message": "The quantity must be a whole number, 1 or more."}
    elif type(body["amount"]) not in (int, float):
        return {"error": "not_a_number", "message": "The amount must be a number."}
    return None


# --- the stock and accounts apps receiving a request

def receive(db, demo: str, app: str, receipt: str, body: dict, changes: list[str]) -> dict:
    """Carry out a request once. The same receipt again gets the first answer back and changes nothing."""
    table = "reservations" if app == "stock" else "invoices"
    if db.execute(f"SELECT 1 FROM {table} WHERE demo = ? AND receipt = ?", (demo, receipt)).fetchone():
        return {"ok": True, "message": "Already done. Nothing was changed.", "repeated": True}
    codes = {r["code"]: r for r in db.execute("SELECT code, name, quantity FROM stock WHERE demo = ?", (demo,)).fetchall()}
    refused = problem(app, body, changes, codes)
    if refused:
        return refused
    if app == "accounts":
        db.execute("INSERT INTO invoices VALUES (?, ?, ?, ?)", (demo, receipt, str(body[customer_field(changes)]), body["amount"]))
        return {"ok": True, "message": f"Invoice saved for ₹{body['amount']:,}."}
    item = codes[body["code"]]
    if item["quantity"] < body["quantity"]:
        return {"error": "out_of_stock", "message": f"Only {item['quantity']} left of {item['name']}, and the order needs {body['quantity']}."}
    db.execute("UPDATE stock SET quantity = quantity - ? WHERE demo = ? AND code = ?", (body["quantity"], demo, body["code"]))
    db.execute("INSERT INTO reservations VALUES (?, ?, ?, ?)", (demo, receipt, body["code"], body["quantity"]))
    return {"ok": True, "message": f"Reserved {body['quantity']} of {item['name']}."}


def set_up(db, demo: str) -> None:
    db.execute("INSERT INTO stock VALUES " + ", ".join(["(?, ?, ?, ?)"] * len(ITEMS)),
               [v for code, (name, _, quantity) in ITEMS.items() for v in (demo, code, name, quantity)])


def load(text: str | None):
    return json.loads(text) if text else None
