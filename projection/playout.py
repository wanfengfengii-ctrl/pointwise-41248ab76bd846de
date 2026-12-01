from dataclasses import dataclass
import json

from program.narration import resolve_narration
from projection.admission import (AcceptedCue, get_accepted_cue, is_safe_film_start,
                                  is_safe_start)
from projection.calibration import get_official_offsets
from projection.clock import actual_film_beat, advance_clock, get_live_screening, has_reached_film_end
from projection.rewind import get_rewind_request, take_pending_rewind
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
    truncated: bool = False


PLAY_ROWS = '''SELECT p.*, a.script_id, a.edition_id FROM live_plays AS p
               JOIN accepted_cues AS a USING (screening_id, cue_id)'''


def from_play_row(row):
    start = int(row['start_beat'])
    return PlayoutResult(row['screening_id'], row['cue_id'], row['script_id'], row['edition_id'],
                         start, tuple(range(start, int(row['last_beat']) + 1)),
                         bool(row['completed']), bool(row['truncated']))


def serialize_playout(live, result, request=None):
    payload = {
        'screening_id': result.screening_id,
        'cue_id': result.cue_id,
        'script_id': result.script_id,
        'edition_id': result.edition_id,
        'start_beat': result.start_beat,
        'beats': list(result.beats),
        'completed': result.completed,
    }
    if live.rewind_enabled:
        payload['truncated'] = result.truncated
        payload['outcome'] = 'truncated' if result.truncated else 'played'
        payload['film_beats'] = playout_film_beats(live, request, result.beats)
    return payload


def film_beat_for(live, local_beat):
    if live.rewind_applied:
        return local_beat + live.film_origin
    return actual_film_beat(live, local_beat)


def playout_film_beats(live, request, beats):
    """Film beats per spoken local beat, honoring the pre/post rewind boundary."""
    if request is None or request.state != 'applied':
        return [actual_film_beat(live, beat) for beat in beats]
    boundary = request.effective_local_beat
    result = []
    for beat in beats:
        if beat >= boundary:
            result.append(beat + live.film_origin)
        else:
            result.append(actual_film_beat(live, beat))
    return result


def get_playout_result(db, screening_id, cue_id):
    screening_id = token(screening_id, 'screening_id')
    cue_id = token(cue_id, 'cue_id')
    row = db.execute(PLAY_ROWS + ' WHERE p.screening_id = ? AND p.cue_id = ?',
                     (screening_id, cue_id)).fetchone()
    if row is None:
        return None
    live = get_live_screening(db, screening_id)
    result = from_play_row(row)
    if not live.rewind_enabled:
        return result
    request = get_rewind_request(db, live)
    return serialize_playout(live, result, request)


def active_play(db, screening_id):
    return db.execute(PLAY_ROWS + ' WHERE p.screening_id = ? AND p.completed = 0',
                      (screening_id,)).fetchone()


def continue_play(db, live, active, beat):
    narration = resolve_narration(live.edition.narrations, active['script_id'])
    completed = beat - int(active['start_beat']) + 1 == narration.length
    db.execute('''UPDATE live_plays SET last_beat = ?, completed = ?
                  WHERE screening_id = ? AND cue_id = ?''',
               (str(beat), completed, live.screening_id, active['cue_id']))
    return from_play_row(db.execute(
        PLAY_ROWS + ' WHERE p.screening_id = ? AND p.cue_id = ?',
        (live.screening_id, active['cue_id'])).fetchone())


def truncate_active(db, live, active):
    db.execute('UPDATE live_plays SET completed = 1, truncated = 1 WHERE screening_id = ? AND cue_id = ?',
               (live.screening_id, active['cue_id']))
    return from_play_row(db.execute(
        PLAY_ROWS + ' WHERE p.screening_id = ? AND p.cue_id = ?',
        (live.screening_id, active['cue_id'])).fetchone())


def try_start(db, live, cue, beat, offsets):
    played = db.execute('SELECT 1 FROM live_plays WHERE screening_id = ? AND cue_id = ?',
                        (live.screening_id, cue.cue_id)).fetchone()
    if played is not None:
        return None
    narration = resolve_narration(live.edition.narrations, cue.script_id)
    if live.rewind_applied:
        film_beat = beat + live.film_origin
        if not is_safe_film_start(live.edition, narration, film_beat):
            return None
    elif not is_safe_start(live.edition, narration, beat, offsets):
        return None
    completed = narration.length == 1
    db.execute('INSERT INTO live_plays VALUES (?, ?, ?, ?, ?, ?)',
               (live.screening_id, cue.cue_id, str(beat), str(beat), completed, 0))
    return from_play_row(db.execute(
        PLAY_ROWS + ' WHERE p.screening_id = ? AND p.cue_id = ?',
        (live.screening_id, cue.cue_id)).fetchone())


def freeze_final(db, live, beat, offsets):
    screening_id = live.screening_id
    accepted = db.execute('SELECT * FROM accepted_cues WHERE screening_id = ? ORDER BY cue_id',
                          (screening_id,))
    plays = db.execute(PLAY_ROWS + ' WHERE p.screening_id = ?', (screening_id,))
    request = get_rewind_request(db, live) if live.rewind_enabled else None
    final = {
        'screening_id': screening_id, 'edition_id': live.edition.edition_id,
        'last_beat': beat, 'offsets': offsets,
        'accepted': [AcceptedCue(**dict(row)) for row in accepted],
        'playouts': sorted(
            (serialize_playout(live, from_play_row(row), request) for row in plays),
            key=lambda result: result['start_beat']),
    }
    if live.rewind_enabled:
        final['rewind'] = None if request is None else {
            'rewind_id': request.rewind_id,
            'target_film_beat': request.target_film_beat,
            'state': request.state,
            'effective_local_beat': request.effective_local_beat,
        }
    db.execute('UPDATE live_screenings SET final_view = ? WHERE screening_id = ?',
               (pack(final), screening_id))


def tick(db, screening_id, local_beat, cue_id=None):
    with atomic(db):
        live = get_live_screening(db, screening_id)
        cue = None if cue_id is None else get_accepted_cue(db, screening_id, cue_id)
        beat = advance_clock(db, live, local_beat)
        live = get_live_screening(db, screening_id)
        offsets = get_official_offsets(db, screening_id)
        action, result, truncated = 'idle', None, False
        applied = take_pending_rewind(db, live, beat) if live.rewind_enabled else None
        if applied is not None:
            live = get_live_screening(db, screening_id)
            active = active_play(db, screening_id)
            if active is not None:
                result = truncate_active(db, live, active)
                truncated = True
        else:
            active = active_play(db, screening_id)
            if active is not None:
                result = continue_play(db, live, active, beat)
                action = 'continued'
            elif cue is not None:
                result = try_start(db, live, cue, beat, offsets)
                if result is not None:
                    action = 'started'

        request = get_rewind_request(db, live) if live.rewind_enabled else None
        pending = request is not None and request.state == 'pending'
        if live.rewind_applied:
            at_end = beat + live.film_origin + 1 >= live.edition.duration
        else:
            at_end = has_reached_film_end(live.edition.duration, beat, offsets)
        finished = not pending and (result is None or result.completed) and at_end
        if finished:
            freeze_final(db, live, beat, offsets)
            request = get_rewind_request(db, live) if live.rewind_enabled else None
        response = {'screening_id': screening_id, 'local_beat': beat, 'action': action,
                    'playout': None if result is None else (
                        serialize_playout(live, result, request) if live.rewind_enabled else result),
                    'finished': finished}
        if live.rewind_enabled:
            if pending:
                # A waiting rewind means the picture position is about to change; do not fix
                # a film beat that the next tick will invalidate.
                response['film_beat'] = None
            else:
                response['film_beat'] = film_beat_for(live, beat)
            response['rewind_truncated'] = truncated
        return response


def read_final_screening(db, screening_id):
    live = get_live_screening(db, screening_id)
    if not live.finished:
        return None
    row = db.execute('SELECT final_view FROM live_screenings WHERE screening_id = ?',
                     (screening_id,)).fetchone()
    return json.loads(row['final_view'])
