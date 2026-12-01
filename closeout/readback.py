from closeout.seal import report_from_row
from screening_store import Problem, token


def read(db, report_id):
    report_id = token(report_id, 'report_id')
    row = db.execute('SELECT content FROM reports WHERE report_id = ?', (report_id,)).fetchone()
    if row is None:
        raise Problem('not_found', 'unknown report')
    return report_from_row(row)
