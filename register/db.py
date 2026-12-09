"""SQLite storage. One file holds the whole register."""
from __future__ import annotations

import sqlite3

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
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(
    patient_id UNINDEXED, field UNINDEXED, display UNINDEXED, weight UNINDEXED,
    raw, skel, tokenize = 'unicode61 remove_diacritics 2'
);
"""

def connect(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(path, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    if "form_version" not in [r[1] for r in con.execute("PRAGMA table_info(encounters)")]:
        con.execute("ALTER TABLE encounters ADD COLUMN form_version INTEGER")  # which version of the form was filled
    return con
