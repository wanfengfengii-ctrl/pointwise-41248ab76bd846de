from dataclasses import dataclass

from projection.clock import current_film_beats, get_live_screening
from screening_store import Problem, atomic, number, token


PENDING = 'pending'
APPLIED = 'applied'


@dataclass(frozen=True)
class RewindRequest:
    screening_id: str
    edition_id: str
    rewind_id: str
    target_film_beat: int
    state: str
    effective_local_beat: int | None


def _as_request(row, edition_id):
    effective = row['effective_local_beat']
    return RewindRequest(row['screening_id'], edition_id, row['rewind_id'],
                         row['target_film_beat'], row['state'],
                         None if effective is None else int(effective))


def get_rewind_row(db, screening_id):
    return db.execute('SELECT * FROM rewind_requests WHERE screening_id = ?',
                      (screening_id,)).fetchone()


def get_rewind_request(db, live):
    row = get_rewind_row(db, live.screening_id)
    return None if row is None else _as_request(row, live.edition.edition_id)


def to_payload(request):
    return {
        'screening_id': request.screening_id,
        'edition_id': request.edition_id,
        'rewind_id': request.rewind_id,
        'target_film_beat': request.target_film_beat,
        'state': request.state,
        'effective_local_beat': request.effective_local_beat,
    }


def rewind(db, screening_id, rewind_id, target_film_beat):
    screening_id = token(screening_id, 'screening_id')
    rewind_id = token(rewind_id, 'rewind_id')
    target = number(target_film_beat, 'target_film_beat')
    with atomic(db):
        live = get_live_screening(db, screening_id)
        if not live.rewind_enabled:
            raise Problem('rewind_disabled', 'this screening was not opened with rewind enabled')
        existing = get_rewind_row(db, screening_id)
        if existing is not None:
            # One accepted request per screening; only the identical request may be reclaimed.
            if existing['rewind_id'] != rewind_id or existing['target_film_beat'] != target:
                raise Problem('conflict', 'the screening already accepts another rewind request')
            return to_payload(_as_request(existing, live.edition.edition_id))
        if live.finished:
            raise Problem('finished', 'screening has finished')
        if target < 0:
            raise Problem('rewind_ineligible', 'target film beat must be a shown picture beat')
        shown = current_film_beats(live)
        if not shown or not all(target < beat for beat in shown):
            raise Problem('rewind_ineligible',
                          'target film beat must be strictly earlier than the current picture')
        db.execute('INSERT INTO rewind_requests VALUES (?, ?, ?, ?, ?)',
                   (screening_id, rewind_id, target, PENDING, None))
        return to_payload(RewindRequest(screening_id, live.edition.edition_id, rewind_id,
                                        target, PENDING, None))


def take_pending_rewind(db, live, effective_local_beat):
    """Apply the pending rewind at the next local beat after it was accepted."""
    row = get_rewind_row(db, live.screening_id)
    if row is None or row['state'] != PENDING:
        return None
    target = row['target_film_beat']
    db.execute('''UPDATE rewind_requests SET state = ?, effective_local_beat = ?
                  WHERE screening_id = ? AND rewind_id = ? AND state = ?''',
               (APPLIED, str(effective_local_beat), live.screening_id,
                row['rewind_id'], PENDING))
    # Local beats stay monotonic; from now on local beat b plays film beat b + origin.
    origin = target - effective_local_beat
    db.execute('''UPDATE live_screenings SET film_origin = ?, rewind_applied = 1
                  WHERE screening_id = ?''', (str(origin), live.screening_id))
    return _as_request(
        db.execute('SELECT * FROM rewind_requests WHERE screening_id = ?',
                   (live.screening_id,)).fetchone(), live.edition.edition_id)
