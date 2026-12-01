from dataclasses import dataclass

from closeout.reconcile import CloseoutFacts


@dataclass(frozen=True)
class Discrepancy:
    screening_id: str
    cue_id: str
    script_id: str
    edition_id: str
    reason: str


def build_discrepancies(facts: CloseoutFacts):
    result = []
    for receipt in sorted(facts.receipts, key=lambda item: item.cue_id):
        if receipt.outcome != 'not_played':
            continue
        reason = 'accepted_not_started' if receipt.delivery == 'accepted' else 'not_delivered'
        result.append(Discrepancy(receipt.screening_id, receipt.cue_id, receipt.script_id,
                                  receipt.edition_id, reason))
    return tuple(result)
