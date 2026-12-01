from dataclasses import dataclass

from program.releases import get_edition
from rehearsal.preview import get_preview
from screening_store import Problem, atomic, token


@dataclass(frozen=True)
class Approval:
    approval_id: str
    edition_id: str


def approve_edition(db, edition_id):
    with atomic(db):
        edition = get_edition(db, edition_id)
        for narration in edition.narrations:
            if not narration.required:
                continue
            result = get_preview(db, edition_id, narration.script_id)
            if result is None or not result.eligible:
                raise Problem('not_approved', f'no qualifying preview for {narration.script_id}')
        approval = Approval(f'A:{edition_id}', edition_id)
        db.execute('INSERT INTO approvals VALUES (?, ?) ON CONFLICT(edition_id) DO NOTHING',
                   (approval.approval_id, approval.edition_id))
        return approval


def get_approval(db, approval_id):
    approval_id = token(approval_id, 'approval_id')
    row = db.execute('SELECT edition_id FROM approvals WHERE approval_id = ?',
                     (approval_id,)).fetchone()
    if row is None:
        raise Problem('not_found', 'unknown approval')
    return Approval(approval_id, row['edition_id'])
