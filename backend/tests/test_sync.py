"""No real AI is used here: `ai` plays its part, including a careless or tricked one."""
import json
import os
import threading

import httpx
import pytest
from fastapi.testclient import TestClient

from app import agent, apps, sync
from app.config import settings
from app.db import connect
from app.main import app

from . import turso_stand_in

CAPS = ("network_demos", "visitor_ai", "network_ai", "daily_ai")


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "database_path", str(tmp_path / "sync.sqlite"))
    monkeypatch.setattr(settings, "turso_database_url", "")
    monkeypatch.setattr(settings, "groq_api_key", "")
    for name in CAPS:
        monkeypatch.setattr(settings, name, 1000)
    if os.environ.get("TEST_TURSO"):  # run every test through the online database's code
        online(tmp_path, monkeypatch)


def online(tmp_path, monkeypatch):
    server = turso_stand_in.start(str(tmp_path / "online.sqlite"))
    monkeypatch.setattr(settings, "turso_database_url", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setattr(settings, "turso_auth_token", "test-token")
    return server


@pytest.fixture
def who():
    return visitor()


def visitor(**kw):
    c = TestClient(app, base_url="http://localhost", **kw)
    assert c.post("/api/start").status_code == 201
    return c


def place(c, kind="normal"):
    r = c.post("/api/orders", json={"kind": kind})
    assert r.status_code == 201, r.text
    return r.json()


def ask(c, state=None):
    """Ask about the first problem and return its suggestion."""
    p = (state or c.get("/api/state").json())["problems"][0]
    r = c.post("/api/diagnose", json={"app": p["app"], "number": p["orders"][0]})
    assert r.status_code == 200, r.text
    return next(q["fix"] for q in r.json()["problems"] if q["message"] == p["message"])


def decide(c, fix, decision="approve"):
    return c.post(f"/api/fixes/{fix['id']}", json={"decision": decision})


def left(state, code):
    return next(i["quantity"] for i in state["stock"] if i["code"] == code)


@pytest.fixture
def ai(monkeypatch):
    """Answers in order; each is (tool name, arguments), a status code or an exception. Records what it was sent."""
    monkeypatch.setattr(settings, "groq_api_key", "test-key")
    seen, answers = [], []

    def post(url, json=None, **kw):
        seen.append(__import__("copy").deepcopy(json))
        a = answers.pop(0)
        request = httpx.Request("POST", url)
        if isinstance(a, Exception):
            raise a
        if isinstance(a, int):
            return httpx.Response(a, request=request, json={"error": "x"})
        call = {"id": "c1", "type": "function", "function": {"name": a[0], "arguments": a[1] if isinstance(a[1], str) else __import__("json").dumps(a[1])}}
        return httpx.Response(200, request=request, json={"choices": [{"message": {"tool_calls": [call]}}]})

    monkeypatch.setattr(agent.httpx, "post", post)
    return seen, answers


GOOD = ("suggest_fix", {"kind": "map_code", "old": apps.NEW_CODE, "new": "LAMP-CER", "explanation": "The shop renamed the lamp."})


# --- syncing

def test_a_new_demo_has_three_orders_in_both_apps(who):
    s = who.get("/api/state").json()
    assert len(s["orders"]) == 3 and s["invoices"] == 3 and s["problems"] == [] and s["invoiced"] == 1299 + 4 * 499 + 899
    assert (left(s, "LAMP-CER"), left(s, "CUSH-COT"), left(s, "TRAY-WOOD")) == (11, 26, 7)
    assert all(j["status"] == "done" for o in s["orders"] for j in o["jobs"].values())


def test_a_lost_reply_is_sent_again_without_reserving_twice(who):
    s = place(who, "lost_reply")
    job = s["orders"][0]["jobs"]["stock"]
    assert job["status"] == "done" and job["attempts"] == 2 and job["repeated"] and left(s, "CLOCK-WALL") == 5


def test_an_app_that_never_answers_can_be_retried_later(who):
    demo = the_demo()
    with connect() as db:
        db.execute("UPDATE demos SET lose_reply = 3")
        number = sync.add_order(db, demo, "CLOCK-WALL")
    sync.deliver(demo, number, "stock")
    s = who.get("/api/state").json()
    assert s["problems"][0]["error"] == "no_reply" and left(s, "CLOCK-WALL") == 5
    assert ask(who)["kind"] == "person"
    s = who.post("/api/retry", json={"app": "stock", "number": number}).json()
    assert s["problems"] == [] and left(s, "CLOCK-WALL") == 5  # it had been reserved the first time


@pytest.mark.parametrize("app_did_it", [False, True])
def test_an_order_interrupted_halfway_is_finished_once(who, app_did_it):
    demo = the_demo()
    with connect() as db:
        number = sync.add_order(db, demo, "CLOCK-WALL")
        if app_did_it:  # the server stopped after the stock app saved it, before the sync noted that down
            apps.receive(db, demo, "stock", f"{number}-stock", {"order": number, "code": "CLOCK-WALL", "quantity": 1}, [])
    assert who.get("/api/state").json()["orders"][0]["jobs"]["stock"]["status"] == "waiting"
    s = who.post("/api/resume").json()
    assert {j["status"] for j in s["orders"][0]["jobs"].values()} == {"done"} and left(s, "CLOCK-WALL") == 5 and s["invoices"] == 4


def the_demo():
    with connect(write=False) as db:
        return db.execute("SELECT id FROM demos ORDER BY created_at DESC").fetchone()[0]


def test_sending_the_same_order_many_times_at_once_counts_once(who):
    demo = the_demo()
    with connect() as db:
        number = sync.add_order(db, demo, "LAMP-CER", 2)
    threads = [threading.Thread(target=sync.deliver, args=(demo, number, a)) for a in sync.APPS * 4]
    [t.start() for t in threads], [t.join() for t in threads]
    s = who.get("/api/state").json()
    assert left(s, "LAMP-CER") == 9 and s["invoices"] == 4 and s["problems"] == []


# --- the whole story, without AI

@pytest.mark.parametrize("kind, name, fix", [
    ("new_code", "stock", ("map_code", apps.NEW_CODE, "LAMP-CER")),
    ("new_field", "accounts", ("rename_field", "customer", "party_name")),
    ("text_prices", "accounts", ("read_prices", None, None))])
def test_break_suggest_approve_and_undo(who, kind, name, fix):
    s = place(who, kind)
    assert [(p["app"], p["orders"]) for p in s["problems"]] == [(name, [5004])]
    place(who, kind)
    f = ask(who)
    assert (f["kind"], f["old"], f["new"]) == fix and f["source"] == "rules" and f["test"]["fixed"] == 2 and f["test"]["warning"] == ""
    before = who.get("/api/state").json()
    assert len(before["problems"]) == 1 and before["rules"] == []  # nothing changes until a person approves
    s = decide(who, f).json()
    assert s["problems"] == [] and len(s["rules"]) == 1 and s["invoices"] == 5
    assert place(who, kind)["problems"] == []  # the next order goes straight through
    decide(who, f, "undo")
    s = place(who, kind)
    assert len(s["problems"]) == 1 and s["rules"] == [] and s["invoices"] == (7 if name == "stock" else 6)


def test_every_change_at_once_is_solved_step_by_step(who):
    for kind in ("new_code", "new_field", "text_prices"):
        place(who, kind)
    for _ in range(6):
        s = who.get("/api/state").json()
        if not s["problems"]:
            break
        assert decide(who, ask(who, s)).status_code == 200
    s = who.get("/api/state").json()
    assert s["problems"] == [] and s["invoices"] == 6 and len(s["rules"]) == 3
    assert s["invoiced"] == 1299 + 4 * 499 + 899 + 1299 + 499 + 1299


def test_an_empty_shelf_goes_to_a_person_without_using_ai(who, ai):
    s = place(who, "empty_stock")
    f = ask(who, s)
    assert f["kind"] == "person" and ai[0] == [] and decide(who, f).status_code == 409
    s = who.post("/api/restock").json()
    assert s["problems"] == [] and left(s, "TRAY-WOOD") == 9


# --- with AI

def test_ai_suggestion_is_tested_and_waits_for_a_person(who, ai):
    seen, answers = ai
    s = place(who, "new_code")
    answers.append(GOOD)
    f = ask(who, s)
    assert f["source"] == "ai" and f["test"]["after"]["code"] == "LAMP-CER" and len(seen) == 1
    ask(who)  # asking again reuses the open suggestion
    assert len(seen) == 1 and who.get("/api/state").json()["rules"] == []


def test_ai_hears_why_a_fix_failed_and_tries_again(who, ai):
    seen, answers = ai
    place(who, "new_code")
    answers += [("suggest_fix", {"kind": "map_code", "old": apps.NEW_CODE, "new": "LAMP-2026", "explanation": "x"}), GOOD]
    assert ask(who)["new"] == "LAMP-CER"
    assert "no item with the code" in seen[1]["messages"][-1]["content"]


@pytest.mark.parametrize("bad", [
    ("suggest_fix", {"kind": "read_prices", "explanation": "x"}),  # wrong kind for this error
    ("suggest_fix", {"kind": "map_code", "old": "CUSH-COT", "new": "LAMP-CER", "explanation": "x"}),  # a code that works
    ("suggest_fix", {"kind": "delete_all", "explanation": "x"}),
    ("suggest_fix", {}),
    ("drop_tables", {"explanation": "x"}),
    ("suggest_fix", {"kind": ["map_code"], "old": {"a": 1}, "new": None, "explanation": 5})])
def test_a_careless_ai_ends_with_a_person(who, ai, bad):
    place(who, "new_code")
    ai[1].extend([bad] * 5)
    f = ask(who)
    assert f["kind"] == "person" and len(ai[0]) == agent.STEPS and decide(who, f).status_code == 409


def test_a_fix_to_the_wrong_item_carries_a_warning(who, ai):
    place(who, "new_code")
    ai[1].append(("suggest_fix", {"kind": "map_code", "old": apps.NEW_CODE, "new": "CUSH-COT", "explanation": "Same thing."}))
    assert "names don't match" in ask(who)["test"]["warning"]


def test_a_rejected_fix_is_not_offered_again(who, ai):
    place(who, "new_code")
    ai[1].append(GOOD)
    assert decide(who, ask(who), "reject").json()["problems"][0]["fix"] is None
    ai[1].extend([GOOD, ("needs_person", {"explanation": "Not sure."})])
    assert ask(who)["kind"] == "person" and "already rejected" in ai[0][2]["messages"][-1]["content"]


@pytest.mark.parametrize("failure", [429, 500, 401, httpx.ConnectError("x"), ("suggest_fix", "not json"), ("suggest_fix", "[1]")])
def test_when_ai_fails_the_fixed_rules_take_over_and_say_so(who, ai, failure):
    place(who, "new_code")
    ai[1].extend([failure] * 2)
    f = ask(who)
    assert f["source"] == "rules" and f["new"] == "LAMP-CER" and "fixed rules" in f["notice"]


def test_ai_limits(monkeypatch, ai):
    seen, answers = ai
    a, b = visitor(), visitor()
    monkeypatch.setattr(settings, "visitor_ai", 1)
    for c in (a, b):
        place(c, "new_code")
    answers += [GOOD] * 9
    f = ask(a)
    decide(a, f, "reject")
    assert "limit for today" in ask(a)["notice"] and len(seen) == 1
    assert ask(b)["source"] == "ai"
    a.post("/api/start")  # starting over doesn't help
    place(a, "new_code")
    assert ask(a)["source"] == "rules" and len(seen) == 2
    monkeypatch.setattr(settings, "daily_ai", 2)
    c = visitor()
    place(c, "new_code")
    assert ask(c)["source"] == "rules" and len(seen) == 2


def test_the_key_is_never_shown(who, ai):
    monkey = who.get("/api/state").text
    assert "test-key" not in monkey and who.get("/api/state").json()["ai"] == "Groq"


# --- decisions

def test_double_clicking_approve_changes_nothing_twice(who):
    place(who, "new_code")
    f = ask(who)
    codes = []
    threads = [threading.Thread(target=lambda: codes.append(decide(who, f).status_code)) for _ in range(4)]
    [t.start() for t in threads], [t.join() for t in threads]
    s = who.get("/api/state").json()
    assert sorted(codes) == [200, 409, 409, 409] and left(s, "LAMP-CER") == 10 and len(s["rules"]) == 1


def test_a_fix_is_tested_again_when_approved(who):
    place(who, "new_code")
    f = ask(who)
    with connect() as db:
        db.execute("UPDATE stock SET code = 'LAMP-2' WHERE code = 'LAMP-CER'")
    r = decide(who, f)
    assert r.status_code == 409 and "no longer passes" in r.json()["detail"] and who.get("/api/state").json()["rules"] == []


def test_visitors_cannot_reach_each_other(who):
    place(who, "new_code")
    f, other = ask(who), visitor()
    assert decide(other, f).status_code == 409
    assert other.post("/api/diagnose", json={"app": "stock", "number": 5004}).json()["problems"] == []
    s = other.get("/api/state").json()
    assert len(s["orders"]) == 3 and left(s, "LAMP-CER") == 11
    assert len(who.get("/api/state").json()["problems"]) == 1


def test_no_cookie_or_an_old_one_gets_a_clear_answer():
    c = TestClient(app, base_url="http://localhost")
    assert c.get("/api/state").json()["started"] is False
    assert c.post("/api/orders", json={}).status_code == 404
    c.cookies.set("demo", "x" * 43, path="/api")
    assert c.get("/api/state").json()["started"] is False and c.post("/api/orders", json={}).status_code == 404


def test_limits_on_orders_and_demos(who, monkeypatch):
    monkeypatch.setattr(settings, "max_orders", 4)
    assert place(who)["full"] and who.post("/api/orders", json={}).status_code == 429
    monkeypatch.setattr(settings, "network_demos", 1)
    assert who.post("/api/start").status_code == 429
    assert len(who.get("/api/state").json()["orders"]) == 4  # the demo is kept


def test_starting_over_erases_the_old_demo(who):
    place(who, "new_code")
    s = who.post("/api/start").json()
    assert len(s["orders"]) == 3 and s["changes"] == [] and s["problems"] == []
    with connect(write=False) as db:
        assert db.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 3


def test_old_demos_are_erased(who):
    with connect() as db:
        db.execute("UPDATE demos SET created_at = 0")
    visitor()
    assert who.get("/api/state").json()["started"] is False
    with connect(write=False) as db:
        assert db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 6


@pytest.mark.parametrize("path, body", [
    ("/api/orders", {"kind": "free_stuff"}), ("/api/orders", []), ("/api/diagnose", {"app": "bank", "number": 1}),
    ("/api/diagnose", {"app": "stock"}), ("/api/fixes/1", {"decision": "yes"}), ("/api/fixes/abc", {"decision": "undo"})])
def test_bad_requests_are_refused(who, path, body):
    r = who.post(path, json=body)
    assert r.status_code == 422 and r.json()["detail"] == "That request isn't valid."


def test_huge_numbers_do_not_crash(who):
    for path in ("/api/diagnose", "/api/retry"):
        assert who.post(path, json={"app": "stock", "number": 10 ** 30}).status_code in (200, 422), path
    assert who.post(f"/api/fixes/{10 ** 30}", json={"decision": "undo"}).status_code in (409, 422)


@pytest.mark.parametrize("text, number", [("₹1,299.00", 1299), ("499.50", 499.5), ("free", "free"), ("nan", "nan"), ("inf", "inf"), ("-5", "-5"), ("", ""), (7, 7)])
def test_prices(text, number):
    assert sync.read_price(text) == number


# --- online

def test_online_cookie_connection_and_closed_connections(tmp_path, monkeypatch):
    server = online(tmp_path, monkeypatch)
    monkeypatch.setattr(settings, "vercel", "1")
    monkeypatch.setattr(settings, "network_demos", 1)
    start = lambda ip: TestClient(app, base_url="https://localhost", headers={"x-vercel-forwarded-for": ip}).post("/api/start")
    r = start("1.1.1.1")
    assert r.status_code == 201 and all(w in r.headers["set-cookie"].lower() for w in ("secure", "httponly", "samesite=strict"))
    assert [start(ip).status_code for ip in ("1.1.1.1", "2.2.2.2")] == [429, 201] and server.streams == {}
    monkeypatch.setattr(settings, "turso_database_url", "")
    assert "isn't connected yet" in start("3.3.3.3").json()["detail"]
