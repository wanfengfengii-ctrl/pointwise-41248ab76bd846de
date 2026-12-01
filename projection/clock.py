from dataclasses import dataclass
import json

from program.releases import Edition, parse_edition
from screening_store import Problem, atomic, number, pack, token


@dataclass(frozen=True)
class LiveScreening:
    screening_id: str
    edition: Edition
    last_beat: int | None
    offsets: tuple[int, ...]
    finished: bool
    rewind_enabled: bool = False
    film_origin: int = 0
    rewind_applied: bool = False

    def as_payload(self):
        payload = {
            'screening_id': self.screening_id,
            'edition': self.edition,
            'last_beat': self.last_beat,
            'offsets': list(self.offsets),
            'finished': self.finished,
        }
        if self.rewind_enabled:
            payload['rewind_enabled'] = True
            payload['film_origin'] = self.film_origin
            payload['rewind_applied'] = self.rewind_applied
        return payload


def from_row(row):
    beat = row['last_beat']
    return LiveScreening(
        row['screening_id'], parse_edition(json.loads(row['snapshot'])),
        None if beat is None else int(beat), tuple(json.loads(row['offsets'])),
        row['final_view'] is not None, bool(row['rewind_enabled']),
        int(row['film_origin']), bool(row['rewind_applied']))


def get_live_screening(db, screening_id):
    screening_id = token(screening_id, 'screening_id')
    row = db.execute('SELECT * FROM live_screenings WHERE screening_id = ?',
                     (screening_id,)).fetchone()
    if row is None:
        raise Problem('not_found', 'screening is not installed at projection')
    return from_row(row)


def describe_live_screening(db, screening_id):
    return get_live_screening(db, screening_id).as_payload()


def install_screening(db, screening_id, edition, rewind_enabled=False):
    screening_id = token(screening_id, 'screening_id')
    if type(rewind_enabled) is not bool:
        raise Problem('invalid', 'rewind_enabled requires a boolean')
    snapshot = parse_edition(edition)
    with atomic(db):
        row = db.execute('SELECT * FROM live_screenings WHERE screening_id = ?',
                         (screening_id,)).fetchone()
        if row is not None:
            live = from_row(row)
            if live.edition != snapshot or live.rewind_enabled != rewind_enabled:
                raise Problem('conflict', 'installed screening snapshot or mode differs')
            return live
        db.execute('''INSERT INTO live_screenings(screening_id, snapshot, rewind_enabled)
                      VALUES (?, ?, ?)''',
                   (screening_id, pack(snapshot), 1 if rewind_enabled else 0))
        return LiveScreening(screening_id, snapshot, None, (), False, rewind_enabled, 0)


def advance_clock(db, live, local_beat):
    beat = number(local_beat, 'local_beat')
    if live.finished:
        raise Problem('finished', 'screening has finished')
    expected = 0 if live.last_beat is None else live.last_beat + 1
    if beat != expected:
        raise Problem('invalid', f'expected local beat {expected}')
    changed = db.execute('''UPDATE live_screenings SET last_beat = ?
                            WHERE screening_id = ? AND last_beat IS ? AND final_view IS NULL''',
                         (str(beat), live.screening_id,
                          None if live.last_beat is None else str(live.last_beat)))
    if changed.rowcount != 1:
        raise Problem('conflict', 'local clock already advanced')
    return beat


def has_reached_film_end(duration, local_beat, offsets):
    return bool(offsets) and local_beat + 1 + min(offsets) >= duration


def candidate_film_beats(live, local_beat):
    """Film beats a local beat may map to under the still-uncertain calibration."""
    if local_beat is None:
        return ()
    return tuple(local_beat + offset for offset in live.offsets)


def actual_film_beat(live, local_beat):
    """The deterministic film beat for a local beat, or None while calibration is ambiguous."""
    candidates = candidate_film_beats(live, local_beat)
    if len(candidates) != 1:
        return None
    return candidates[0]


def current_film_beats(live):
    """Film beats already shown on screen, keyed to the latest processed local beat."""
    if live.last_beat is None:
        return ()
    if live.film_origin:
        return (live.last_beat + live.film_origin,)
    return candidate_film_beats(live, live.last_beat)
