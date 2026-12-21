"""Persistence, constraints, and tabular snapshots."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
 id INTEGER PRIMARY KEY, item TEXT NOT NULL, qty INTEGER NOT NULL CHECK(qty>0),
 due TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','approved','ordered','closed'))
);
CREATE TABLE IF NOT EXISTS quotes (
 id INTEGER PRIMARY KEY, request_id INTEGER NOT NULL REFERENCES requests(id),
 supplier TEXT NOT NULL, cents INTEGER NOT NULL CHECK(cents>0), eta TEXT NOT NULL,
 UNIQUE(request_id,supplier)
);
CREATE TABLE IF NOT EXISTS orders (
 id INTEGER PRIMARY KEY, request_id INTEGER NOT NULL UNIQUE REFERENCES requests(id),
 quote_id INTEGER NOT NULL REFERENCES quotes(id)
);
CREATE TABLE IF NOT EXISTS receipts (
 id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES orders(id),
 ref TEXT NOT NULL, received INTEGER NOT NULL CHECK(received>0),
 damaged INTEGER NOT NULL CHECK(damaged>=0 AND damaged<=received), UNIQUE(order_id,ref)
);
CREATE TABLE IF NOT EXISTS cases (
 id INTEGER PRIMARY KEY, receipt_id INTEGER NOT NULL UNIQUE REFERENCES receipts(id),
 note TEXT NOT NULL, resolution TEXT, state TEXT NOT NULL CHECK(state IN ('open','closed'))
);
CREATE TABLE IF NOT EXISTS sales (
 id INTEGER PRIMARY KEY, request_id INTEGER NOT NULL REFERENCES requests(id),
 customer TEXT NOT NULL, qty INTEGER NOT NULL CHECK(qty>0)
);
CREATE TABLE IF NOT EXISTS shipments (
 id INTEGER PRIMARY KEY, sale_id INTEGER NOT NULL REFERENCES sales(id),
 ref TEXT NOT NULL UNIQUE, qty INTEGER NOT NULL CHECK(qty>0),
 signed INTEGER NOT NULL DEFAULT 0 CHECK(signed IN (0,1))
);
CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY, request_id INTEGER NOT NULL REFERENCES requests(id),
 role TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL,
 at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""

class Store:
    def __init__(self, path):
        self.path = Path(path)
        with self.connect() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def snapshot(self):
        with self.connect() as db:
            db.execute("BEGIN")
            result = {}
            for table in ("requests", "quotes", "orders", "receipts", "cases", "sales", "shipments", "events"):
                result[table] = [dict(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY id DESC")]
            return result

    def audit_csv(self):
        with self.connect() as db:
            return db.execute("SELECT id,request_id,role,action,at FROM events ORDER BY id").fetchall()
