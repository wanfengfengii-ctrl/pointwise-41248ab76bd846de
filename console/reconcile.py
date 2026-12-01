from dataclasses import asdict

from closeout.reconcile import collect_closeout_facts
from console.orders import get_order
from console.receipts import (CueReceipt, playing_receipt, read_receipt,
                              receipt_from_playout, rewind_receipt_from_playout,
                              remember_receipt)
from rehearsal.sessions import get_screening
from screening_http import Unreachable
from screening_store import Problem, atomic


def pending_result(cue, delivery='unknown'):
    return CueReceipt(**asdict(cue), outcome='pending', delivery=delivery)


def resolve_cue_result(db, cue, projection):
    known = read_receipt(db, cue.screening_id, cue.cue_id)
    if known is not None:
        return known
    screening = get_screening(db, cue.screening_id)
    try:
        actual = projection.playout(cue.screening_id, cue.cue_id)
        if actual is not None:
            if screening.rewind_enabled:
                if actual.get('completed') is not True:
                    return playing_receipt(cue, actual)
                return remember_receipt(db, rewind_receipt_from_playout(cue, actual))
            return remember_receipt(db, receipt_from_playout(cue, actual))
        final = projection.final(cue.screening_id)
        if final is None:
            return None
        with atomic(db):
            facts = collect_closeout_facts(db, cue.screening_id, final)
            for receipt in facts.receipts:
                if receipt.cue_id == cue.cue_id:
                    return remember_receipt(db, receipt)
    except (Unreachable, Problem):
        return read_receipt(db, cue.screening_id, cue.cue_id)
    return None


def status(db, screening_id, cue_id, projection):
    cue = get_order(db, screening_id, cue_id)
    return resolve_cue_result(db, cue, projection) or pending_result(cue)
