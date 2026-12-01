from dataclasses import dataclass

from program.narration import resolve_narration
from program.releases import get_edition
from rehearsal.sessions import get_screening
from screening_store import Problem, atomic, token


@dataclass(frozen=True)
class CueOrder:
    screening_id: str
    cue_id: str
    script_id: str
    edition_id: str


def find_order(db, screening_id, cue_id):
    screening_id = token(screening_id, 'screening_id')
    cue_id = token(cue_id, 'cue_id')
    row = db.execute('SELECT * FROM cue_orders WHERE screening_id = ? AND cue_id = ?',
                     (screening_id, cue_id)).fetchone()
    return None if row is None else CueOrder(**dict(row))


def get_order(db, screening_id, cue_id):
    cue = find_order(db, screening_id, cue_id)
    if cue is None:
        raise Problem('not_found', 'unknown cue order')
    return cue


def register_order(db, screening_id, cue_id, script_id):
    script_id = token(script_id, 'script_id')
    with atomic(db):
        screening = get_screening(db, screening_id)
        existing = find_order(db, screening_id, cue_id)
        if existing is not None:
            if existing.script_id != script_id or existing.edition_id != screening.edition_id:
                raise Problem('conflict', 'cue order has a different script or edition')
            return existing
        if not screening.opened or screening.closed:
            raise Problem('conflict', 'screening is not open for new cue orders')
        edition = get_edition(db, screening.edition_id)
        resolve_narration(edition.narrations, script_id)
        cue = CueOrder(screening_id, cue_id, script_id, screening.edition_id)
        db.execute('INSERT INTO cue_orders VALUES (?, ?, ?, ?)',
                   (cue.screening_id, cue.cue_id, cue.script_id, cue.edition_id))
        return cue


def list_screening_orders(db, screening_id):
    rows = db.execute('SELECT * FROM cue_orders WHERE screening_id = ? ORDER BY cue_id',
                      (token(screening_id, 'screening_id'),))
    return tuple(CueOrder(**dict(row)) for row in rows)


def mark_screening_closed(db, screening_id):
    screening = get_screening(db, screening_id)
    if not screening.opened:
        raise Problem('conflict', 'screening was not confirmed open')
    db.execute('UPDATE screenings SET closed = 1 WHERE screening_id = ?', (screening_id,))
