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


def from_row(row):
    beat = row['last_beat']
    return LiveScreening(row['screening_id'], parse_edition(json.loads(row['snapshot'])),
                         None if beat is None else int(beat), tuple(json.loads(row['offsets'])),
                         row['final_view'] is not None)


def get_live_screening(db, screening_id):
    screening_id = token(screening_id, 'screening_id')
    row = db.execute('SELECT * FROM live_screenings WHERE screening_id = ?',
                     (screening_id,)).fetchone()
    if row is None:
        raise Problem('not_found', 'screening is not installed at projection')
    return from_row(row)


def install_screening(db, screening_id, edition):
    screening_id = token(screening_id, 'screening_id')
    snapshot = parse_edition(edition)
    with atomic(db):
        row = db.execute('SELECT * FROM live_screenings WHERE screening_id = ?',
                         (screening_id,)).fetchone()
        if row is not None:
            live = from_row(row)
            if live.edition != snapshot:
                raise Problem('conflict', 'installed screening snapshot differs')
            return live
        db.execute('INSERT INTO live_screenings(screening_id, snapshot) VALUES (?, ?)',
                   (screening_id, pack(snapshot)))
        return LiveScreening(screening_id, snapshot, None, (), False)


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
