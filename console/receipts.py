from dataclasses import asdict, dataclass
import json

from console.orders import get_order
from screening_store import Problem, atomic, pack


@dataclass(frozen=True)
class CueReceipt:
    screening_id: str
    cue_id: str
    script_id: str
    edition_id: str
    outcome: str
    delivery: str
    start_beat: int | None = None


def read_receipt(db, screening_id, cue_id):
    row = db.execute('SELECT content FROM cue_receipts WHERE screening_id = ? AND cue_id = ?',
                     (screening_id, cue_id)).fetchone()
    return None if row is None else CueReceipt(**json.loads(row['content']))


def matches_order(order, payload):
    return isinstance(payload, dict) and all(payload.get(key) == value
                                             for key, value in asdict(order).items())


def receipt_from_playout(order, playout):
    if not matches_order(order, playout):
        raise Problem('unconfirmed', 'playout does not match cue identity')
    beat = playout.get('start_beat')
    if type(beat) is not int or beat < 0:
        raise Problem('unconfirmed', 'playout has no valid local start beat')
    return CueReceipt(**asdict(order), outcome='played', delivery='accepted', start_beat=beat)


def rewind_receipt_from_playout(order, playout):
    if not matches_order(order, playout):
        raise Problem('unconfirmed', 'playout does not match cue identity')
    beat = playout.get('start_beat')
    if type(beat) is not int or beat < 0:
        raise Problem('unconfirmed', 'playout has no valid local start beat')
    outcome = 'truncated' if playout.get('truncated') is True else 'played'
    return CueReceipt(**asdict(order), outcome=outcome, delivery='accepted', start_beat=beat)


def playing_receipt(order, playout):
    """A still-playing rewind cue is observable but never a terminal receipt."""
    if not matches_order(order, playout):
        raise Problem('unconfirmed', 'playout does not match cue identity')
    beat = playout.get('start_beat')
    if type(beat) is not int or beat < 0:
        raise Problem('unconfirmed', 'playout has no valid local start beat')
    return CueReceipt(**asdict(order), outcome='playing', delivery='accepted', start_beat=beat)


def remember_receipt(db, receipt):
    with atomic(db):
        order = get_order(db, receipt.screening_id, receipt.cue_id)
        if not matches_order(order, asdict(receipt)):
            raise Problem('unconfirmed', 'receipt does not match the registered cue')
        existing = read_receipt(db, receipt.screening_id, receipt.cue_id)
        if existing is not None:
            if existing != receipt:
                raise Problem('unconfirmed', 'receipt conflicts with the original result')
            return existing
        db.execute('INSERT INTO cue_receipts VALUES (?, ?, ?)',
                   (receipt.screening_id, receipt.cue_id, pack(receipt)))
        return receipt
