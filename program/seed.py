from hashlib import sha256
import json
from pathlib import Path

from program.drafts import save_draft
from program.films import register_film
from program.releases import release
from screening_store import Problem, atomic, pack, token


SAMPLE = Path(__file__).resolve().parents[1] / 'samples' / 'river-lanterns.json'


def seed_sample_catalog(db):
    sample = json.loads(SAMPLE.read_text(encoding='utf-8'))
    sample_id = token(sample['sample_id'], 'sample_id')
    fingerprint = sha256(pack(sample).encode('utf-8')).hexdigest()
    identity = {key: sample[key] for key in ('film_id', 'draft_id', 'edition_id')}
    with atomic(db):
        existing = db.execute('SELECT * FROM sample_catalog WHERE sample_id = ?',
                              (sample_id,)).fetchone()
        if existing is not None:
            if (existing['fingerprint'] != fingerprint
                    or any(existing[key] != value for key, value in identity.items())):
                raise Problem('conflict', 'sample identity or provenance changed')
            return {'sample_id': sample_id, **identity}

        film_id, draft_id, edition_id = (identity[key] for key in ('film_id', 'draft_id', 'edition_id'))
        collisions = (
            ('SELECT 1 FROM films WHERE film_id = ?', film_id),
            ('SELECT 1 FROM drafts WHERE draft_id = ?', draft_id),
            ('SELECT 1 FROM editions WHERE edition_id = ?', edition_id),
        )
        for query, identifier in collisions:
            if db.execute(query, (identifier,)).fetchone() is not None:
                raise Problem('conflict', f'sample identifier is occupied: {identifier}')

        register_film(db, film_id, sample['duration'], source=sample_id)
        save_draft(db, draft_id, film_id, sample['dialogue'], sample['narrations'], source=sample_id)
        release(db, film_id, sample['dialogue'], sample['narrations'],
                edition_id=edition_id, source=sample_id)
        db.execute('INSERT INTO sample_catalog VALUES (?, ?, ?, ?, ?)',
                   (sample_id, fingerprint, film_id, draft_id, edition_id))
        return {'sample_id': sample_id, **identity}
