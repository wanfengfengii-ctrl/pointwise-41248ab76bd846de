from dataclasses import dataclass

from program.dialogue import overlaps_dialogue
from program.narration import resolve_narration
from projection.clock import get_live_screening
from screening_store import Problem, atomic, token


@dataclass(frozen=True)
class AcceptedCue:
    screening_id: str
    cue_id: str
    script_id: str
    edition_id: str


def get_accepted_cue(db, screening_id, cue_id):
    screening_id = token(screening_id, 'screening_id')
    cue_id = token(cue_id, 'cue_id')
    row = db.execute('SELECT * FROM accepted_cues WHERE screening_id = ? AND cue_id = ?',
                     (screening_id, cue_id)).fetchone()
    if row is None:
        raise Problem('not_found', 'cue has not been delivered to this screening')
    return AcceptedCue(**dict(row))


def accept_handoff(db, screening_id, cue_id, script_id, edition_id):
    cue = AcceptedCue(token(screening_id, 'screening_id'), token(cue_id, 'cue_id'),
                     token(script_id, 'script_id'), token(edition_id, 'edition_id'))
    with atomic(db):
        live = get_live_screening(db, screening_id)
        try:
            accepted = get_accepted_cue(db, screening_id, cue_id)
        except Problem as exc:
            if exc.code != 'not_found':
                raise
        else:
            if accepted != cue:
                raise Problem('conflict', 'accepted cue has a different script or edition')
            return accepted
        if live.finished:
            raise Problem('finished', 'screening has finished')
        if cue.edition_id != live.edition.edition_id:
            raise Problem('conflict', 'cue edition does not match the installed edition')
        resolve_narration(live.edition.narrations, cue.script_id)
        db.execute('INSERT INTO accepted_cues VALUES (?, ?, ?, ?)',
                   (cue.screening_id, cue.cue_id, cue.script_id, cue.edition_id))
        return cue


def is_safe_start(edition, narration, local_beat, offsets):
    if not offsets:
        return False
    allowed_start, allowed_end = narration.start_window
    for offset in offsets:
        start = local_beat + offset
        end = start + narration.length
        if not (allowed_start <= start < allowed_end and 0 <= start < end <= edition.duration):
            return False
        if overlaps_dialogue(edition.dialogue, start, end):
            return False
    return True


def is_safe_film_start(edition, narration, film_beat):
    """Approve a start at a single, already determined film beat."""
    allowed_start, allowed_end = narration.start_window
    end = film_beat + narration.length
    if not (allowed_start <= film_beat < allowed_end
            and 0 <= film_beat < end <= edition.duration):
        return False
    return not overlaps_dialogue(edition.dialogue, film_beat, end)
