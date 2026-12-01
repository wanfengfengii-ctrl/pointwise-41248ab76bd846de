from contextlib import contextmanager
from dataclasses import asdict
import json
import sqlite3


CONSOLE_SCHEMA = '''
CREATE TABLE IF NOT EXISTS films (
    film_id TEXT PRIMARY KEY, duration TEXT NOT NULL, source TEXT
);
CREATE TABLE IF NOT EXISTS drafts (
    draft_id TEXT PRIMARY KEY, film_id TEXT NOT NULL REFERENCES films,
    content TEXT NOT NULL, source TEXT
);
CREATE TABLE IF NOT EXISTS editions (
    ordinal INTEGER PRIMARY KEY, edition_id TEXT NOT NULL UNIQUE,
    film_id TEXT NOT NULL REFERENCES films, content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sample_catalog (
    sample_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,
    film_id TEXT NOT NULL REFERENCES films, draft_id TEXT NOT NULL REFERENCES drafts,
    edition_id TEXT NOT NULL REFERENCES editions(edition_id)
);
CREATE TABLE IF NOT EXISTS previews (
    edition_id TEXT NOT NULL REFERENCES editions(edition_id), script_id TEXT NOT NULL,
    content TEXT NOT NULL, PRIMARY KEY (edition_id, script_id)
);
CREATE TABLE IF NOT EXISTS approvals (
    approval_id TEXT PRIMARY KEY, edition_id TEXT NOT NULL UNIQUE REFERENCES editions(edition_id)
);
CREATE TABLE IF NOT EXISTS screenings (
    screening_id TEXT PRIMARY KEY, approval_id TEXT NOT NULL REFERENCES approvals,
    edition_id TEXT NOT NULL REFERENCES editions(edition_id),
    opened INTEGER NOT NULL DEFAULT 0, closed INTEGER NOT NULL DEFAULT 0,
    rewind_enabled INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS cue_orders (
    screening_id TEXT NOT NULL REFERENCES screenings, cue_id TEXT NOT NULL,
    script_id TEXT NOT NULL, edition_id TEXT NOT NULL REFERENCES editions(edition_id),
    PRIMARY KEY (screening_id, cue_id)
);
CREATE TABLE IF NOT EXISTS cue_receipts (
    screening_id TEXT NOT NULL, cue_id TEXT NOT NULL, content TEXT NOT NULL,
    PRIMARY KEY (screening_id, cue_id),
    FOREIGN KEY (screening_id, cue_id) REFERENCES cue_orders
);
CREATE TABLE IF NOT EXISTS reports (
    report_id TEXT PRIMARY KEY, screening_id TEXT NOT NULL UNIQUE REFERENCES screenings,
    content TEXT NOT NULL
);
'''

PROJECTION_SCHEMA = '''
CREATE TABLE IF NOT EXISTS live_screenings (
    screening_id TEXT PRIMARY KEY, snapshot TEXT NOT NULL,
    last_beat TEXT, offsets TEXT NOT NULL DEFAULT '[]', final_view TEXT,
    rewind_enabled INTEGER NOT NULL DEFAULT 0,
    film_origin TEXT NOT NULL DEFAULT '0',
    rewind_applied INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS rewind_requests (
    screening_id TEXT NOT NULL REFERENCES live_screenings, rewind_id TEXT NOT NULL,
    target_film_beat INTEGER NOT NULL, state TEXT NOT NULL,
    effective_local_beat TEXT, PRIMARY KEY (screening_id, rewind_id)
);
CREATE TABLE IF NOT EXISTS calibration_evidence (
    screening_id TEXT NOT NULL REFERENCES live_screenings, evidence_id TEXT NOT NULL,
    candidates TEXT NOT NULL, PRIMARY KEY (screening_id, evidence_id)
);
CREATE TABLE IF NOT EXISTS accepted_cues (
    screening_id TEXT NOT NULL REFERENCES live_screenings, cue_id TEXT NOT NULL,
    script_id TEXT NOT NULL, edition_id TEXT NOT NULL, PRIMARY KEY (screening_id, cue_id)
);
CREATE TABLE IF NOT EXISTS live_plays (
    screening_id TEXT NOT NULL, cue_id TEXT NOT NULL,
    start_beat TEXT NOT NULL, last_beat TEXT NOT NULL, completed INTEGER NOT NULL,
    truncated INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (screening_id, cue_id),
    FOREIGN KEY (screening_id, cue_id) REFERENCES accepted_cues
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_play
    ON live_plays(screening_id) WHERE completed = 0;
'''


class Problem(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def token(value, field):
    if not isinstance(value, str) or not value.strip():
        raise Problem('invalid', f'{field} requires nonempty text')
    try:
        value.encode('utf-8')
    except UnicodeError as exc:
        raise Problem('invalid', f'{field} is not valid UTF-8 text') from exc
    return value


def number(value, field):
    if type(value) is not int:
        raise Problem('invalid', f'{field} requires an integer')
    return value


def pack(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), default=asdict)


@contextmanager
def connect(path):
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA foreign_keys = ON')
        yield db
    finally:
        db.close()


def initialize(path, schema):
    with connect(path) as db:
        db.executescript(schema)


@contextmanager
def atomic(db):
    nested = db.in_transaction
    db.execute('SAVEPOINT business_operation' if nested else 'BEGIN IMMEDIATE')
    try:
        yield
        if nested:
            db.execute('RELEASE business_operation')
        else:
            db.commit()
    except BaseException:
        if nested:
            db.execute('ROLLBACK TO business_operation')
            db.execute('RELEASE business_operation')
        else:
            db.rollback()
        raise
