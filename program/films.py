from dataclasses import dataclass

from screening_store import Problem, atomic, number, token


@dataclass(frozen=True)
class Film:
    film_id: str
    duration: int
    source: str | None


def register_film(db, film_id, duration, *, source=None):
    film_id = token(film_id, 'film_id')
    if number(duration, 'duration') <= 0:
        raise Problem('invalid', 'duration must be positive')
    with atomic(db):
        row = db.execute('SELECT duration, source FROM films WHERE film_id = ?',
                         (film_id,)).fetchone()
        if row is not None:
            if int(row['duration']) != duration or (source is not None and source != row['source']):
                raise Problem('conflict', 'film duration and provenance are fixed')
            return Film(film_id, duration, row['source'])
        db.execute('INSERT INTO films VALUES (?, ?, ?)', (film_id, str(duration), source))
    return Film(film_id, duration, source)


def get_film(db, film_id):
    film_id = token(film_id, 'film_id')
    row = db.execute('SELECT duration, source FROM films WHERE film_id = ?',
                     (film_id,)).fetchone()
    if row is None:
        raise Problem('not_found', 'unknown film')
    return Film(film_id, int(row['duration']), row['source'])
