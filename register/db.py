"""SQLite storage. One file holds the whole register."""
from __future__ import annotations

import sqlite3

from .version import VERSION

SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (
    id INTEGER PRIMARY KEY,
    key TEXT UNIQUE,
    name TEXT, mobile TEXT, phones TEXT, dob TEXT, sex TEXT,
    address TEXT, profession TEXT, family_history TEXT,
    accompanied_by TEXT, referred_by TEXT, email TEXT,
    first_visit TEXT, last_visit TEXT, n_visits INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS observations (
    patient_id INTEGER, date TEXT, code TEXT,
    value_num REAL, value_text TEXT, unit TEXT, source_id INTEGER
);
CREATE INDEX IF NOT EXISTS obs_patient ON observations(patient_id, code, date);
CREATE TABLE IF NOT EXISTS review (
    id INTEGER PRIMARY KEY, kind TEXT, detail TEXT, patient_ids TEXT
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY, patient_key TEXT NOT NULL, doc_type TEXT NOT NULL, date_written TEXT, note TEXT,
    entered_by TEXT NOT NULL, created_at TEXT NOT NULL, replaces INTEGER, replaced_by INTEGER,
    voided INTEGER NOT NULL DEFAULT 0, void_reason TEXT);
CREATE TABLE IF NOT EXISTS document_pages (
    id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL, page_no INTEGER NOT NULL, sha256 TEXT NOT NULL,
    mime TEXT NOT NULL, original_name TEXT, bytes INTEGER);

-- The patients and their permanent clinic numbers. The patients, observations and search tables above are made
-- from what is typed (entries.materialize); these tables below are the record itself.
CREATE TABLE IF NOT EXISTS registry (
    key TEXT PRIMARY KEY,            -- patients.key: app:<n>
    clinic_id TEXT UNIQUE NOT NULL,  -- permanent clinic number: the clinic's prefix and a number, e.g. C-00042
    origin TEXT NOT NULL,            -- 'app'
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS encounters (
    id INTEGER PRIMARY KEY,
    patient_key TEXT NOT NULL, form TEXT NOT NULL, date TEXT NOT NULL,
    entered_by TEXT, created_at TEXT NOT NULL,
    voided INTEGER NOT NULL DEFAULT 0, void_reason TEXT
);
CREATE INDEX IF NOT EXISTS enc_patient ON encounters(patient_key);
CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY,
    encounter_id INTEGER NOT NULL, concept TEXT NOT NULL, row INTEGER NOT NULL DEFAULT 0,
    value TEXT, value_num REAL,
    entered_by TEXT, created_at TEXT NOT NULL,
    voided INTEGER NOT NULL DEFAULT 0, voided_at TEXT, voided_by TEXT, replaced_by INTEGER
);
CREATE INDEX IF NOT EXISTS ent_encounter ON entries(encounter_id);
-- Changes made on a phone or notebook, taken in from the locked outbox in Google Drive. Kept, never deleted, so a
-- change is applied once only, and one the PC could not apply waits in Review with the reason.
CREATE TABLE IF NOT EXISTS outbox (
    id TEXT PRIMARY KEY,             -- the phone's random id for this change
    made_at TEXT, base TEXT,         -- when it was made; the sync the phone was looking at
    device TEXT, entered_by TEXT, path TEXT NOT NULL, body TEXT NOT NULL,
    patient_key TEXT,                -- the patient it is about (after it was applied: the real key)
    status TEXT NOT NULL,            -- 'applied', 'held' (waits in Review), 'dismissed'
    reason TEXT, result TEXT, taken_at TEXT NOT NULL, done_at TEXT
);
-- Every saved change from the Forms screen (superadmin). Never updated or deleted: the newest version is in use.
CREATE TABLE IF NOT EXISTS dict_versions (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,              -- 'form', 'section' or 'concept'
    key TEXT NOT NULL, version INTEGER NOT NULL, data TEXT NOT NULL,
    saved_by TEXT NOT NULL, saved_at TEXT NOT NULL, note TEXT,
    UNIQUE(kind, key, version)
);
CREATE TABLE IF NOT EXISTS form_drafts (
    name TEXT PRIMARY KEY, data TEXT NOT NULL, revision INTEGER NOT NULL,
    saved_by TEXT NOT NULL, saved_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS clinic_users (
    id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, display_name TEXT NOT NULL,
    role TEXT NOT NULL, pin_hash TEXT NOT NULL, disabled INTEGER NOT NULL DEFAULT 0,
    failures INTEGER NOT NULL DEFAULT 0, locked_until REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS clinic_sessions (
    token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES clinic_users(id), expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS clinic_audit (
    id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, user_id INTEGER,
    actor TEXT NOT NULL, action TEXT NOT NULL, record_key TEXT NOT NULL, detail TEXT
);
CREATE TABLE IF NOT EXISTS patient_shares (
    id INTEGER PRIMARY KEY, patient_key TEXT NOT NULL, fingerprint TEXT NOT NULL,
    messages TEXT NOT NULL, saved_by TEXT NOT NULL, saved_at TEXT NOT NULL,
    UNIQUE(patient_key, fingerprint)
);
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(
    patient_id UNINDEXED, field UNINDEXED, display UNINDEXED, weight UNINDEXED,
    raw, skel, tokenize = 'unicode61 remove_diacritics 2'
);
"""

def connect(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(path, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    try:
        version = con.execute("PRAGMA user_version").fetchone()[0]
        if version > 5:
            raise ValueError("This register needs a newer Aangan version.")
        if version == 0:
            _migrate_1(con)
        if version <= 1:
            _migrate_2(con)
        if version <= 2:
            _migrate_3(con)
        if version <= 3:
            _migrate_4(con)
        if version <= 4:
            _migrate_5(con)
        with con:
            con.execute("INSERT OR REPLACE INTO meta(k,v) VALUES ('app_version',?)", (VERSION,))
    except Exception:
        con.close()
        raise
    return con


def _migrate_5(con):
    """Schema 5 (R5a): plugins the owner added, each with one role and a key Aangan keeps only as a hash."""
    from . import plugins
    try:
        con.execute("BEGIN IMMEDIATE")
        for statement in filter(str.strip, plugins.SCHEMA.split(";")):
            con.execute(statement)
        con.execute("PRAGMA user_version=5")
        con.commit()
    except Exception:
        con.rollback()
        raise


def _migrate_4(con):
    """Schema 4 (R4b, directive 2081 §46(10)): the owner's two-step sign-in (authenticator app), and how long a
    sign-in stays stepped up after a good code."""
    users = {r[1] for r in con.execute("PRAGMA table_info(clinic_users)")}
    sessions = {r[1] for r in con.execute("PRAGMA table_info(clinic_sessions)")}
    columns = (("totp_secret", "TEXT NOT NULL DEFAULT ''"), ("totp_pending", "TEXT NOT NULL DEFAULT ''"),
               ("totp_recovery", "TEXT NOT NULL DEFAULT '[]'"), ("totp_last_step", "INTEGER NOT NULL DEFAULT 0"))
    adds = [f"ALTER TABLE clinic_users ADD COLUMN {col} {ddl}" for col, ddl in columns if col not in users]
    if "verified_until" not in sessions:
        adds.append("ALTER TABLE clinic_sessions ADD COLUMN verified_until REAL NOT NULL DEFAULT 0")
    try:
        con.execute("BEGIN IMMEDIATE")
        for statement in adds:
            con.execute(statement)
        con.execute("PRAGMA user_version=4")
        con.commit()
    except Exception:
        con.rollback()
        raise


def _migrate_3(con):
    """Schema 3 (R4, directive 2081 §35): corrections to saved visits, with their reason and the owner's decision."""
    from .corrections import SCHEMA as CORRECTIONS
    try:
        con.executescript("BEGIN IMMEDIATE;\n" + CORRECTIONS + "\nPRAGMA user_version=3;")
        con.commit()
    except Exception:
        con.rollback()
        raise


def _migrate_2(con):
    """Schema 2 (R3, directive 2081 §22(3)): each account may carry its professional council registration number."""
    try:
        con.execute("BEGIN IMMEDIATE")
        if "council_no" not in {r[1] for r in con.execute("PRAGMA table_info(clinic_users)")}:
            con.execute("ALTER TABLE clinic_users ADD COLUMN council_no TEXT NOT NULL DEFAULT ''")
        con.execute("PRAGMA user_version=2")
        con.commit()
    except Exception:
        con.rollback()
        raise


def _migrate_1(con):
    """Adopt the numbered schema without rewriting existing clinical rows."""
    try:
        con.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
        encounter_columns = {r[1] for r in con.execute("PRAGMA table_info(encounters)")}
        for name, storage in (("form_version", "INTEGER"), ("form_schema", "TEXT"),
                              ("signed_at", "TEXT"), ("signed_by", "TEXT")):
            if name not in encounter_columns:
                con.execute(f"ALTER TABLE encounters ADD COLUMN {name} {storage}")
        con.execute("PRAGMA user_version=1")
        con.commit()
    except Exception:
        con.rollback()
        raise
