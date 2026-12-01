import json
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from console.http import serve_console
from projection.http import serve_projection
from screening_http import LocalClient, running_server, server_url
from screening_store import pack


def ordinary_screening(control, live):
    sample = control.call('/seed', {})
    edition = {'edition_id': sample['edition_id']}
    preview = control.call('/preview', {**edition, 'script_id': 'AD1'})
    approval = control.call('/approve', edition)
    scene = {'screening_id': 'evening'}
    opened = control.call('/open', {**scene, 'approval_id': approval['approval_id']})
    cue = {**scene, 'cue_id': 'Q1'}
    ordered = control.call('/order', {**cue, 'script_id': 'AD1'})
    control.call('/order', {**scene, 'cue_id': 'Q2', 'script_id': 'AD2'})
    live.call('/calibrate', {**scene, 'evidence_id': 'walk-in', 'offsets': [0, 1]})
    for beat in (0, 1):
        live.call('/tick', {**scene, 'local_beat': beat})
    live.call('/calibrate', {**scene, 'evidence_id': 'leader', 'offsets': [0]})
    actions = [live.call('/tick', {**cue, 'local_beat': 2})]
    actions.extend(live.call('/tick', {**scene, 'local_beat': beat}) for beat in range(3, 8))
    receipt = control.call('/status', cue)
    sealed = control.call('/seal', scene)
    readback = control.call('/read', {'report_id': sealed['report_id']})
    assert opened['opened'] and ordered['delivery'] == 'accepted'
    assert preview['eligible_start_ranges'] == [[2, 3]]
    assert [action['action'] for action in actions[:2]] == ['started', 'continued']
    assert receipt['start_beat'] == 2 and receipt['outcome'] == 'played'
    assert actions[-1]['finished'] and readback == sealed
    assert [row['cue_id'] for row in readback['playouts']] == ['Q1']
    assert [(row['cue_id'], row['reason']) for row in readback['discrepancies']] == [
        ('Q2', 'accepted_not_started')]
    return {'preview': preview, 'opening': opened, 'order': ordered,
            '现场动作': actions[:2], 'receipt': receipt, 'report': readback}


def rewind_screening(control, live):
    material = json.loads((Path(__file__).resolve().parent / 'samples' / 'rewind.json')
                          .read_text(encoding='utf-8'))
    film = material['films'][0]
    scene = {'screening_id': film['film_id']}
    control.call('/film/register', film)
    edition = control.call('/release', {'film_id': film['film_id'],
                                        'dialogue': material['dialogue'],
                                        'narrations': material['narrations']})
    control.call('/preview', {'edition_id': edition['edition_id'], 'script_id': 'AD1'})
    approval = control.call('/approve', {'edition_id': edition['edition_id']})
    opened = control.call('/open', {**scene, 'approval_id': approval['approval_id'],
                                    'rewind_enabled': True})
    control.call('/order', {**scene, 'cue_id': 'Q1', 'script_id': 'AD1'})
    control.call('/order', {**scene, 'cue_id': 'Q2', 'script_id': 'AD1'})
    live.call('/calibrate', {**scene, 'evidence_id': 'walk-in', 'offsets': [0]})
    live.call('/tick', {**scene, 'local_beat': 0})
    live.call('/tick', {**scene, 'local_beat': 1})
    started = live.call('/tick', {**scene, 'cue_id': 'Q1', 'local_beat': 2})
    # The sentence is still playing; ask to return to film beat 1, then truncate next beat.
    pending = live.call('/rewind', {**scene, 'rewind_id': 'RW1', 'target_film_beat': 1})
    applied = live.call('/tick', {**scene, 'local_beat': 3})
    restarted = live.call('/tick', {**scene, 'cue_id': 'Q2', 'local_beat': 4})
    ticks = [applied, restarted]
    for beat in range(5, 12):
        tick = live.call('/tick', {**scene, 'local_beat': beat})
        ticks.append(tick)
        if tick['finished']:
            break
    statuses = {cue_id: control.call('/status', {**scene, 'cue_id': cue_id})
                for cue_id in ('Q1', 'Q2')}
    sealed = control.call('/seal', scene)
    readback = control.call('/read', {'report_id': sealed['report_id']})
    assert opened['rewind_enabled'] and pending['state'] == 'pending'
    assert applied['rewind_truncated'] and applied['film_beat'] == 1
    assert statuses['Q1']['outcome'] == 'truncated'
    assert statuses['Q2']['outcome'] == 'played'
    assert readback == sealed and readback['rewind']['state'] == 'applied'
    assert [row['film_beats'] for row in readback['playouts']] == [[2], [2, 3]]
    return {'opening': opened, 'started': started, 'rewind_request': pending,
            '回片生效拍': applied, 'restart': restarted, '现场走拍': ticks,
            'status': statuses, 'report': readback}


def main():
    with TemporaryDirectory(prefix='screening-demo-') as folder, ExitStack() as stack:
        root = Path(folder)
        projection = stack.enter_context(running_server(serve_projection(root / 'live.db', 0)))
        console = stack.enter_context(running_server(serve_console(
            root / 'console.db', server_url(projection), 0)))
        control = LocalClient(server_url(console))
        live = LocalClient(server_url(projection))
        print(pack({'普通场': ordinary_screening(control, live),
                    '回片场': rewind_screening(control, live)}))


if __name__ == '__main__':
    main()
