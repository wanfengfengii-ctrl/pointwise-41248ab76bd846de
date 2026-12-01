from dataclasses import dataclass
import json

from closeout.discrepancies import Discrepancy, build_discrepancies
from closeout.reconcile import collect_closeout_facts
from console.orders import mark_screening_closed
from console.receipts import remember_receipt
from rehearsal.sessions import get_screening
from screening_http import Unreachable
from screening_store import Problem, atomic, pack, token


@dataclass(frozen=True)
class ScreeningReport:
    report_id: str
    screening_id: str
    film_id: str
    edition_id: str
    edition_source: str | None
    last_beat: int
    playouts: tuple[dict, ...]
    discrepancies: tuple[Discrepancy, ...]


def report_from_row(row):
    body = json.loads(row['content'])
    body['playouts'] = tuple(body['playouts'])
    body['discrepancies'] = tuple(Discrepancy(**item) for item in body['discrepancies'])
    return ScreeningReport(**body)


def get_sealed_report(db, screening_id):
    screening_id = token(screening_id, 'screening_id')
    row = db.execute('SELECT content FROM reports WHERE screening_id = ?',
                     (screening_id,)).fetchone()
    return None if row is None else report_from_row(row)


def seal(db, screening_id, projection):
    original = get_sealed_report(db, screening_id)
    if original is not None:
        return original
    screening = get_screening(db, screening_id)
    if not screening.opened:
        raise Problem('not_finished', 'screening is not confirmed open')
    try:
        final = projection.final(screening_id)
    except (Problem, Unreachable) as exc:
        original = get_sealed_report(db, screening_id)
        if original is not None:
            return original
        raise Problem('unconfirmed', 'terminal projection view is unavailable') from exc

    with atomic(db):
        original = get_sealed_report(db, screening_id)
        if original is not None:
            return original
        facts = collect_closeout_facts(db, screening_id, final)
        edition = facts.edition
        report = ScreeningReport(f'R:{screening_id}', screening_id, edition.film_id,
                                 edition.edition_id, edition.source, facts.last_beat,
                                 facts.playouts, build_discrepancies(facts))
        for receipt in facts.receipts:
            remember_receipt(db, receipt)
        db.execute('INSERT INTO reports VALUES (?, ?, ?)', (report.report_id, screening_id, pack(report)))
        mark_screening_closed(db, screening_id)
        return report
