import json

from projection.clock import get_live_screening
from screening_store import Problem, atomic, number, pack, token


def get_official_offsets(db, screening_id):
    screening_id = token(screening_id, 'screening_id')
    row = db.execute('SELECT offsets FROM live_screenings WHERE screening_id = ?',
                     (screening_id,)).fetchone()
    if row is None:
        raise Problem('not_found', 'screening is not installed at projection')
    return tuple(json.loads(row['offsets']))


def calibrate(db, screening_id, evidence_id, offsets):
    evidence_id = token(evidence_id, 'evidence_id')
    if not isinstance(offsets, (tuple, list)) or not offsets:
        raise Problem('invalid', 'offsets must be a nonempty array of integers')
    candidates = sorted({number(value, 'offset') for value in offsets})
    with atomic(db):
        live = get_live_screening(db, screening_id)
        original = db.execute('''SELECT candidates FROM calibration_evidence
                                 WHERE screening_id = ? AND evidence_id = ?''',
                              (screening_id, evidence_id)).fetchone()
        if original is not None:
            if json.loads(original['candidates']) != candidates:
                raise Problem('conflict', 'evidence identifier has different offsets')
            return {'screening_id': screening_id, 'offsets': live.offsets}
        if live.finished:
            raise Problem('finished', 'screening has finished')
        official = sorted(set(live.offsets).intersection(candidates)) if live.offsets else candidates
        if not official:
            raise Problem('conflict', 'evidence contradicts the official offsets')
        db.execute('INSERT INTO calibration_evidence VALUES (?, ?, ?)',
                   (screening_id, evidence_id, pack(candidates)))
        db.execute('UPDATE live_screenings SET offsets = ? WHERE screening_id = ?',
                   (pack(official), screening_id))
        return {'screening_id': screening_id, 'offsets': official}
