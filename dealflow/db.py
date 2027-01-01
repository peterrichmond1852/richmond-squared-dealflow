"""SQLite deal database. One row per deal, one row per decision ever made."""

import csv
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS deals (
    id INTEGER PRIMARY KEY,
    business TEXT NOT NULL,
    notes TEXT,
    years_in_business INTEGER,
    owner_tenure_years INTEGER,
    employee_count INTEGER,
    location TEXT,
    in_radius TEXT,              -- yes | no | unknown
    drive_minutes INTEGER,
    asking_price REAL,
    real_estate_value REAL,      -- part of asking_price, when the listing states it
    stated_earnings REAL,
    earnings_kind TEXT,          -- cash_flow | ebitda | unknown
    revenue REAL,
    lane INTEGER,                -- 1 home audio, 2 controls adjacent, 3 general
    source TEXT,                 -- inbound | census | labeled_set
    source_url TEXT,
    status TEXT DEFAULT 'new'
);

-- Every human or machine decision is kept, so criteria changes can be
-- re-run against history and compared.
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY,
    deal_id INTEGER NOT NULL REFERENCES deals(id),
    decided_by TEXT NOT NULL,    -- pete | sara | baseline | model name
    decided_at TEXT DEFAULT CURRENT_TIMESTAMP,
    decision TEXT NOT NULL,      -- Pursue | Low priority | Need info | Pass
    attraction TEXT,
    concern TEXT,
    why TEXT,
    change_mind TEXT
);
"""

DEAL_COLS = [
    "id", "business", "notes", "years_in_business", "location", "in_radius",
    "asking_price", "stated_earnings", "earnings_kind", "revenue", "lane", "source_url",
]
NUMERIC = {"id", "years_in_business", "asking_price", "stated_earnings", "revenue", "lane",
           "drive_minutes", "employee_count", "real_estate_value"}
WHOLE = {"id", "years_in_business", "lane", "drive_minutes", "employee_count"}


def connect(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def _clean(row: dict) -> dict:
    out = {}
    for key, val in row.items():
        val = val.strip() if val else ""
        if key in NUMERIC:
            out[key] = float(val) if val else None
            if out[key] is not None and key in WHOLE:
                out[key] = int(out[key])
        else:
            out[key] = val
    return out


def read_labeled_csv(path: str) -> list:
    with open(path, newline="", encoding="utf-8") as f:
        return [_clean(r) for r in csv.DictReader(f)]


def load_labeled_set(con: sqlite3.Connection, path: str, labeler: str = "pete") -> int:
    rows = read_labeled_csv(path)
    for r in rows:
        con.execute(
            f"INSERT OR REPLACE INTO deals ({', '.join(DEAL_COLS)}, source) "
            f"VALUES ({', '.join('?' for _ in DEAL_COLS)}, 'labeled_set')",
            [r[c] for c in DEAL_COLS],
        )
        con.execute("DELETE FROM decisions WHERE deal_id = ? AND decided_by = ?", (r["id"], labeler))
        con.execute(
            "INSERT INTO decisions (deal_id, decided_by, decision, attraction, concern, why, change_mind) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (r["id"], labeler, r["label_decision"], r["label_attraction"], r["label_concern"],
             r["label_why"], r["label_change_mind"]),
        )
    con.commit()
    return len(rows)
