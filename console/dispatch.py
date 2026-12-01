from dataclasses import asdict

from console.orders import register_order
from console.receipts import matches_order
from console.reconcile import pending_result, resolve_cue_result
from screening_http import Unreachable
from screening_store import Problem


def dispatch_pending(db, cue, projection):
    receipt = resolve_cue_result(db, cue, projection)
    if receipt is not None:
        return receipt
    try:
        accepted = projection.accept(asdict(cue))
    except Unreachable:
        return pending_result(cue)
    except Problem as exc:
        if exc.code == 'finished':
            return resolve_cue_result(db, cue, projection) or pending_result(cue)
        if exc.code in ('not_found', 'conflict', 'unconfirmed'):
            return pending_result(cue)
        raise
    delivery = 'accepted' if matches_order(cue, accepted) else 'unknown'
    return pending_result(cue, delivery)


def order(db, screening_id, cue_id, script_id, projection):
    cue = register_order(db, screening_id, cue_id, script_id)
    return dispatch_pending(db, cue, projection)
