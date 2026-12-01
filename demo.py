from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from console.http import serve_console
from projection.http import serve_projection
from screening_http import LocalClient, running_server, server_url
from screening_store import pack


def main():
    with TemporaryDirectory(prefix='screening-demo-') as folder, ExitStack() as stack:
        root = Path(folder)
        projection = stack.enter_context(running_server(serve_projection(root / 'live.db', 0)))
        console = stack.enter_context(running_server(serve_console(
            root / 'console.db', server_url(projection), 0)))
        control = LocalClient(server_url(console))
        live = LocalClient(server_url(projection))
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
        print(pack({'preview': preview, 'opening': opened, 'order': ordered,
                    '现场动作': actions[:2], 'receipt': receipt, 'report': readback}))


if __name__ == '__main__':
    main()
