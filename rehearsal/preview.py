from dataclasses import dataclass
import json

from program.dialogue import DialogueSpan
from program.narration import resolve_narration
from program.releases import get_edition
from rehearsal.windows import eligible_start_ranges, quiet_gaps
from screening_store import atomic, pack, token


@dataclass(frozen=True)
class PreviewResult:
    edition_id: str
    script_id: str
    quiet_gaps: tuple[DialogueSpan, ...]
    eligible_start_ranges: tuple[DialogueSpan, ...]
    eligible: bool


def get_preview(db, edition_id, script_id):
    edition_id = token(edition_id, 'edition_id')
    script_id = token(script_id, 'script_id')
    row = db.execute('SELECT content FROM previews WHERE edition_id = ? AND script_id = ?',
                     (edition_id, script_id)).fetchone()
    if row is None:
        return None
    body = json.loads(row['content'])
    return PreviewResult(edition_id, script_id,
                         tuple(DialogueSpan(*span) for span in body['quiet_gaps']),
                         tuple(DialogueSpan(*span) for span in body['eligible_start_ranges']),
                         body['eligible'])


def preview(db, edition_id, script_id):
    with atomic(db):
        edition = get_edition(db, edition_id)
        narration = resolve_narration(edition.narrations, script_id)
        existing = get_preview(db, edition_id, script_id)
        if existing is not None:
            return existing
        gaps = quiet_gaps(edition.duration, edition.dialogue)
        starts = eligible_start_ranges(gaps, narration)
        result = PreviewResult(edition_id, script_id, gaps, starts, bool(starts))
        db.execute('INSERT INTO previews VALUES (?, ?, ?)', (edition_id, script_id, pack(result)))
        return result
