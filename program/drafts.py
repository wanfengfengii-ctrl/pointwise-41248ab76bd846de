from dataclasses import dataclass
import json

from program.dialogue import DialogueSpan, normalize_dialogue
from program.films import get_film
from program.narration import Narration, validate_narrations
from screening_store import Problem, atomic, pack, token


@dataclass(frozen=True)
class ProgramDraft:
    draft_id: str
    film_id: str
    dialogue: tuple[DialogueSpan, ...]
    narrations: tuple[Narration, ...]
    source: str | None


def save_draft(db, draft_id, film_id, dialogue, narrations, *, source=None):
    draft_id = token(draft_id, 'draft_id')
    with atomic(db):
        film = get_film(db, film_id)
        spans = normalize_dialogue(dialogue, film.duration)
        scripts = validate_narrations(narrations, film.duration)
        existing = db.execute('SELECT source FROM drafts WHERE draft_id = ?',
                              (draft_id,)).fetchone()
        if existing is not None:
            if source is not None and source != existing['source']:
                raise Problem('conflict', 'draft provenance is already assigned')
            source = existing['source']
        content = pack({'dialogue': spans, 'narrations': scripts})
        db.execute('''INSERT INTO drafts VALUES (?, ?, ?, ?)
                      ON CONFLICT(draft_id) DO UPDATE SET
                        film_id = excluded.film_id, content = excluded.content''',
                   (draft_id, film.film_id, content, source))
        return ProgramDraft(draft_id, film.film_id, spans, scripts, source)


def get_draft(db, draft_id):
    draft_id = token(draft_id, 'draft_id')
    row = db.execute('SELECT * FROM drafts WHERE draft_id = ?', (draft_id,)).fetchone()
    if row is None:
        raise Problem('not_found', 'unknown draft')
    film = get_film(db, row['film_id'])
    content = json.loads(row['content'])
    return ProgramDraft(draft_id, film.film_id,
                        normalize_dialogue(content['dialogue'], film.duration),
                        validate_narrations(content['narrations'], film.duration), row['source'])
