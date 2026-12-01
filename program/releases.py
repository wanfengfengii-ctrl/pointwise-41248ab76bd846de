from dataclasses import dataclass
import json

from program.dialogue import DialogueSpan, normalize_dialogue
from program.films import get_film
from program.narration import Narration, validate_narrations
from screening_store import Problem, atomic, number, pack, token


@dataclass(frozen=True)
class Edition:
    edition_id: str
    film_id: str
    duration: int
    dialogue: tuple[DialogueSpan, ...]
    narrations: tuple[Narration, ...]
    source: str | None


def parse_edition(data):
    fields = {'edition_id', 'film_id', 'duration', 'dialogue', 'narrations', 'source'}
    if not isinstance(data, dict) or data.keys() != fields:
        raise Problem('invalid', 'edition snapshot is incomplete')
    duration = number(data['duration'], 'duration')
    if duration <= 0:
        raise Problem('invalid', 'duration must be positive')
    source = data['source']
    if source is not None:
        token(source, 'source')
    return Edition(token(data['edition_id'], 'edition_id'), token(data['film_id'], 'film_id'),
                   duration, normalize_dialogue(data['dialogue'], duration),
                   validate_narrations(data['narrations'], duration), source)


def release(db, film_id, dialogue, narrations, *, edition_id=None, source=None):
    with atomic(db):
        film = get_film(db, film_id)
        spans = normalize_dialogue(dialogue, film.duration)
        scripts = validate_narrations(narrations, film.duration)
        ordinal, = db.execute('SELECT COALESCE(MAX(ordinal), 0) + 1 FROM editions').fetchone()
        if edition_id is None:
            edition_id = f'E{ordinal}'
        else:
            token(edition_id, 'edition_id')
        if db.execute('SELECT 1 FROM editions WHERE edition_id = ?', (edition_id,)).fetchone():
            raise Problem('conflict', 'edition identifier is already in use')
        edition = Edition(edition_id, film.film_id, film.duration, spans, scripts, source)
        db.execute('INSERT INTO editions VALUES (?, ?, ?, ?)',
                   (ordinal, edition_id, film.film_id, pack(edition)))
        return edition


def get_edition(db, edition_id):
    edition_id = token(edition_id, 'edition_id')
    row = db.execute('SELECT content FROM editions WHERE edition_id = ?',
                     (edition_id,)).fetchone()
    if row is None:
        raise Problem('not_found', 'unknown edition')
    return parse_edition(json.loads(row['content']))
