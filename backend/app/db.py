"""The database: a local SQLite file, or Turso online. Every visitor has a separate demo (`demo` in each table)."""
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import HTTPException

from . import turso
from .config import settings

DAY = 24 * 3600
SCHEMA = [
    "CREATE TABLE IF NOT EXISTS demos (id TEXT PRIMARY KEY, changes TEXT NOT NULL DEFAULT '[]', lose_reply INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL)",
    # The shop's orders
    "CREATE TABLE IF NOT EXISTS orders (demo TEXT NOT NULL, number INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY (demo, number))",
    # The stock app's own data. `receipt` is the sync's key, so the same request can't be carried out twice.
    "CREATE TABLE IF NOT EXISTS stock (demo TEXT NOT NULL, code TEXT NOT NULL, name TEXT NOT NULL, quantity INTEGER NOT NULL CHECK (quantity >= 0), PRIMARY KEY (demo, code))",
    "CREATE TABLE IF NOT EXISTS reservations (demo TEXT NOT NULL, receipt TEXT NOT NULL, code TEXT NOT NULL, quantity INTEGER NOT NULL, PRIMARY KEY (demo, receipt))",
    # The accounts app's own data
    "CREATE TABLE IF NOT EXISTS invoices (demo TEXT NOT NULL, receipt TEXT NOT NULL, customer TEXT NOT NULL, amount REAL NOT NULL, PRIMARY KEY (demo, receipt))",
    # The sync: one job per order and app
    """CREATE TABLE IF NOT EXISTS jobs (demo TEXT NOT NULL, number INTEGER NOT NULL, app TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'waiting',
        attempts INTEGER NOT NULL DEFAULT 0, sent TEXT, reply TEXT, repeated INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (demo, number, app))""",
    """CREATE TABLE IF NOT EXISTS fixes (id INTEGER PRIMARY KEY AUTOINCREMENT, demo TEXT NOT NULL, app TEXT NOT NULL, number INTEGER NOT NULL,
        problem TEXT NOT NULL, kind TEXT NOT NULL, old TEXT, new TEXT, explanation TEXT NOT NULL, test TEXT NOT NULL, source TEXT NOT NULL,
        notice TEXT NOT NULL DEFAULT '', status TEXT NOT NULL)""",
    "CREATE TABLE IF NOT EXISTS usage (at REAL NOT NULL, kind TEXT NOT NULL, demo TEXT NOT NULL, network TEXT NOT NULL)",
]
ready: set[str] = set()  # databases whose tables are known to exist


@contextmanager
def connect(write: bool = True) -> Iterator[sqlite3.Connection]:
    """One transaction: everything inside is saved together, or not at all."""
    if settings.vercel and not settings.turso_database_url:
        raise HTTPException(503, "The demo's database isn't connected yet.")
    where = settings.turso_database_url or settings.database_path
    if where not in ready:
        with _transaction("BEGIN IMMEDIATE") as db:
            for statement in SCHEMA:
                db.execute(statement)
        ready.add(where)
    with _transaction("BEGIN IMMEDIATE" if write else "BEGIN") as db:
        yield db


@contextmanager
def _transaction(begin: str) -> Iterator[sqlite3.Connection]:
    if settings.turso_database_url:
        db = turso.Connection()
    else:
        db = sqlite3.connect(settings.database_path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
    try:
        db.begin(begin) if settings.turso_database_url else db.execute(begin)
        try:
            yield db
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")
    finally:
        db.close()


def forget_old(db) -> None:
    """Demos are erased after a day, the next time anyone starts one."""
    old = time.time() - DAY
    for table in ("orders", "stock", "reservations", "invoices", "jobs", "fixes"):
        db.execute(f"DELETE FROM {table} WHERE demo IN (SELECT id FROM demos WHERE created_at < ?)", (old,))
    db.execute("DELETE FROM demos WHERE created_at < ?", (old,))
    db.execute("DELETE FROM usage WHERE at < ?", (old,))


def used(db, kind: str, demo: str | None = None, network: str | None = None) -> int:
    where, args = "", [kind, time.time() - DAY]
    if demo is not None:
        where, args = where + " AND demo = ?", [*args, demo]
    if network is not None:
        where, args = where + " AND network = ?", [*args, network]
    return db.execute("SELECT COUNT(*) FROM usage WHERE kind = ? AND at > ?" + where, args).fetchone()[0]


def count(db, kind: str, demo: str, network: str) -> None:
    db.execute("INSERT INTO usage VALUES (?, ?, ?, ?)", (time.time(), kind, demo, network))
