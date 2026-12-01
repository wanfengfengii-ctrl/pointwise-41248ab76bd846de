from dataclasses import dataclass

from program.releases import get_edition
from rehearsal.approval import get_approval
from screening_http import Unreachable
from screening_store import Problem, atomic, pack, token


@dataclass(frozen=True)
class Screening:
    screening_id: str
    approval_id: str
    edition_id: str
    opened: bool
    closed: bool
    rewind_enabled: bool = False

    def as_payload(self):
        payload = {
            'screening_id': self.screening_id,
            'approval_id': self.approval_id,
            'edition_id': self.edition_id,
            'opened': self.opened,
            'closed': self.closed,
        }
        if self.rewind_enabled:
            payload['rewind_enabled'] = True
        return payload


def find_screening(db, screening_id):
    screening_id = token(screening_id, 'screening_id')
    row = db.execute('SELECT * FROM screenings WHERE screening_id = ?',
                     (screening_id,)).fetchone()
    if row is None:
        return None
    if not row['rewind_enabled']:
        return Screening(screening_id, row['approval_id'], row['edition_id'],
                         bool(row['opened']), bool(row['closed']))
    return Screening(screening_id, row['approval_id'], row['edition_id'],
                     bool(row['opened']), bool(row['closed']), True)


def get_screening(db, screening_id):
    screening = find_screening(db, screening_id)
    if screening is None:
        raise Problem('not_found', 'unknown screening')
    return screening


def open_screening(db, approval_id, screening_id, install, rewind_enabled=False):
    if type(rewind_enabled) is not bool:
        raise Problem('invalid', 'rewind_enabled requires a boolean')
    with atomic(db):
        approval = get_approval(db, approval_id)
        edition = get_edition(db, approval.edition_id)
        existing = find_screening(db, screening_id)
        if existing is None:
            db.execute('''INSERT INTO screenings(screening_id, approval_id, edition_id, rewind_enabled)
                          VALUES (?, ?, ?, ?)''',
                       (screening_id, approval_id, edition.edition_id,
                        1 if rewind_enabled else 0))
        elif (existing.approval_id, existing.edition_id) != (approval_id, edition.edition_id):
            raise Problem('conflict', 'screening is bound to another approval')
        elif existing.rewind_enabled != rewind_enabled:
            raise Problem('conflict', 'the rewind mode of this screening is already fixed')
        elif existing.opened:
            return existing.as_payload()

    try:
        confirmed = install(screening_id, edition, rewind_enabled)
    except Unreachable:
        return get_screening(db, screening_id).as_payload()
    if (not isinstance(confirmed, dict) or confirmed.get('screening_id') != screening_id
            or pack(confirmed.get('edition')) != pack(edition)):
        raise Problem('unconfirmed', 'projection did not confirm the specified edition')
    with atomic(db):
        db.execute('UPDATE screenings SET opened = 1 WHERE screening_id = ?', (screening_id,))
        return get_screening(db, screening_id).as_payload()
