from dataclasses import dataclass

from console.orders import list_screening_orders
from console.receipts import CueReceipt, matches_order, read_receipt, receipt_from_playout
from program.narration import resolve_narration
from program.releases import Edition, get_edition
from rehearsal.sessions import get_screening
from screening_store import Problem


@dataclass(frozen=True)
class CloseoutFacts:
    screening_id: str
    edition: Edition
    last_beat: int
    playouts: tuple[dict, ...]
    receipts: tuple[CueReceipt, ...]


def require(condition, message):
    if not condition:
        raise Problem('unconfirmed', message)


def collect_closeout_facts(db, screening_id, final):
    screening = get_screening(db, screening_id)
    if final is None or not screening.opened:
        raise Problem('not_finished', 'no completed projection view for this screening')
    require(isinstance(final, dict) and final.get('screening_id') == screening_id
            and final.get('edition_id') == screening.edition_id,
            'terminal view belongs to a different screening or edition')
    edition = get_edition(db, screening.edition_id)
    last = final.get('last_beat')
    offsets = final.get('offsets')
    require(type(last) is int and last >= 0 and isinstance(offsets, list) and offsets
            and all(type(offset) is int for offset in offsets) and last + 1 + min(offsets) >= edition.duration,
            'terminal view does not establish the film end')
    accepted_rows, play_rows = final.get('accepted'), final.get('playouts')
    require(isinstance(accepted_rows, list) and isinstance(play_rows, list),
            'terminal view is missing delivery or playout records')
    orders = {cue.cue_id: cue for cue in list_screening_orders(db, screening_id)}
    accepted = set()
    for row in accepted_rows:
        require(isinstance(row, dict) and isinstance(row.get('cue_id'), str),
                'invalid terminal delivery record')
        cue_id = row['cue_id']
        require(cue_id in orders and cue_id not in accepted and matches_order(orders[cue_id], row),
                'terminal delivery cannot be matched uniquely')
        accepted.add(cue_id)

    playouts, confirmed = [], {}
    prior_end = 0
    for row in play_rows:
        require(isinstance(row, dict) and isinstance(row.get('cue_id'), str),
                'invalid terminal playout record')
        cue_id = row['cue_id']
        require(cue_id in accepted and cue_id not in confirmed,
                'playout has no unique accepted cue')
        cue = orders[cue_id]
        receipt = receipt_from_playout(cue, row)
        narration = resolve_narration(edition.narrations, cue.script_id)
        start = receipt.start_beat
        end = start + narration.length
        beats = row.get('beats')
        require(row.get('completed') is True and isinstance(beats, list)
                and len(beats) == narration.length and start >= prior_end and end - 1 <= last
                and all(type(beat) is int and beat == start + index for index, beat in enumerate(beats)),
                'terminal playout is incomplete, out of order, or discontinuous')
        prior_end = end
        confirmed[cue_id] = receipt
        playouts.append({**row, 'text': narration.text})

    receipts = []
    for cue_id, cue in orders.items():
        receipt = confirmed.get(cue_id)
        if receipt is None:
            delivery = 'accepted' if cue_id in accepted else 'undelivered'
            receipt = CueReceipt(screening_id, cue_id, cue.script_id, cue.edition_id,
                                 'not_played', delivery)
        known = read_receipt(db, screening_id, cue_id)
        require(known is None or known == receipt, 'terminal view contradicts the original receipt')
        receipts.append(receipt)
    return CloseoutFacts(screening_id, edition, last, tuple(playouts), tuple(receipts))
