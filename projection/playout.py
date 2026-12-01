from dataclasses import dataclass
import json

from program.narration import resolve_narration
from projection.admission import AcceptedCue, get_accepted_cue, is_safe_start
from projection.calibration import get_official_offsets
from projection.clock import advance_clock, get_live_screening, has_reached_film_end
from screening_store import atomic, pack, token


@dataclass(frozen=True)
class PlayoutResult:
    screening_id: str
    cue_id: str
    script_id: str
    edition_id: str
    start_beat: int
    beats: tuple[int, ...]
    completed: bool


PLAY_ROWS = '''SELECT p.*, a.script_id, a.edition_id FROM live_plays AS p
               JOIN accepted_cues AS a USING (screening_id, cue_id)'''


def from_play_row(row):
    start = int(row['start_beat'])
    return PlayoutResult(row['screening_id'], row['cue_id'], row['script_id'], row['edition_id'],
                         start, tuple(range(start, int(row['last_beat']) + 1)), bool(row['completed']))


def get_playout_result(db, screening_id, cue_id):
    screening_id = token(screening_id, 'screening_id')
    cue_id = token(cue_id, 'cue_id')
    row = db.execute(PLAY_ROWS + ' WHERE p.screening_id = ? AND p.cue_id = ?',
                     (screening_id, cue_id)).fetchone()
    return None if row is None else from_play_row(row)


def active_play(db, screening_id):
    return db.execute(PLAY_ROWS + ' WHERE p.screening_id = ? AND p.completed = 0',
                      (screening_id,)).fetchone()


def continue_play(db, live, active, beat):
    narration = resolve_narration(live.edition.narrations, active['script_id'])
    completed = beat - int(active['start_beat']) + 1 == narration.length
    db.execute('''UPDATE live_plays SET last_beat = ?, completed = ?
                  WHERE screening_id = ? AND cue_id = ?''',
               (str(beat), completed, live.screening_id, active['cue_id']))
    return get_playout_result(db, live.screening_id, active['cue_id'])


def try_start(db, live, cue, beat, offsets):
    played = db.execute('SELECT 1 FROM live_plays WHERE screening_id = ? AND cue_id = ?',
                        (live.screening_id, cue.cue_id)).fetchone()
    if played is not None:
        return None
    narration = resolve_narration(live.edition.narrations, cue.script_id)
    if not is_safe_start(live.edition, narration, beat, offsets):
        return None
    completed = narration.length == 1
    db.execute('INSERT INTO live_plays VALUES (?, ?, ?, ?, ?)',
               (live.screening_id, cue.cue_id, str(beat), str(beat), completed))
    return PlayoutResult(live.screening_id, cue.cue_id, cue.script_id, cue.edition_id,
                         beat, (beat,), completed)


def freeze_final(db, live, beat, offsets):
    screening_id = live.screening_id
    accepted = db.execute('SELECT * FROM accepted_cues WHERE screening_id = ? ORDER BY cue_id',
                          (screening_id,))
    plays = db.execute(PLAY_ROWS + ' WHERE p.screening_id = ?', (screening_id,))
    final = {
        'screening_id': screening_id, 'edition_id': live.edition.edition_id,
        'last_beat': beat, 'offsets': offsets,
        'accepted': [AcceptedCue(**dict(row)) for row in accepted],
        'playouts': sorted(map(from_play_row, plays), key=lambda result: result.start_beat),
    }
    db.execute('UPDATE live_screenings SET final_view = ? WHERE screening_id = ?',
               (pack(final), screening_id))


def tick(db, screening_id, local_beat, cue_id=None):
    with atomic(db):
        live = get_live_screening(db, screening_id)
        cue = None if cue_id is None else get_accepted_cue(db, screening_id, cue_id)
        beat = advance_clock(db, live, local_beat)
        offsets = get_official_offsets(db, screening_id)
        active = active_play(db, screening_id)
        action, result = 'idle', None
        if active is not None:
            result = continue_play(db, live, active, beat)
            action = 'continued'
        elif cue is not None:
            result = try_start(db, live, cue, beat, offsets)
            if result is not None:
                action = 'started'

        finished = ((result is None or result.completed)
                    and has_reached_film_end(live.edition.duration, beat, offsets))
        if finished:
            freeze_final(db, live, beat, offsets)
        return {'screening_id': screening_id, 'local_beat': beat, 'action': action,
                'playout': result, 'finished': finished}


def read_final_screening(db, screening_id):
    live = get_live_screening(db, screening_id)
    if not live.finished:
        return None
    row = db.execute('SELECT final_view FROM live_screenings WHERE screening_id = ?',
                     (screening_id,)).fetchone()
    return json.loads(row['final_view'])
