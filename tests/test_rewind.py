import json
from pathlib import Path

from tests.support import VenueTest, scenario


def rewind_material(venue, film_id, duration):
    source = Path(__file__).resolve().parents[1] / 'samples' / 'rewind.json'
    material = json.loads(source.read_text(encoding='utf-8'))
    venue.c('/film/register', film_id=film_id, duration=duration)
    return venue.c('/release', film_id=film_id, dialogue=material['dialogue'],
                   narrations=material['narrations'])


class RewindOpeningTests(VenueTest):
    def test_open_carries_rewind_mode_and_fixes_it(self):
        v = self.venue
        edition = v.edition()
        opened = v.open_rewind('S', edition)
        self.assertTrue(opened['opened'])
        self.assertTrue(opened['rewind_enabled'])
        live = v.scene('S')
        self.assertTrue(live['rewind_enabled'])
        # The mode is fixed for the screening identifier.
        self.assert_problem('conflict', v.open, 'S', edition, False)
        # An ordinary screening keeps the old shape and cannot rewind.
        ordinary = v.open('plain', edition)
        self.assertNotIn('rewind_enabled', ordinary)
        self.assertNotIn('rewind_enabled', v.scene('plain'))
        self.assert_problem('rewind_disabled', v.rewind, 'R', 0, 'plain')
        scenario('RW1', {'rewind_enabled': True}, True, opened['rewind_enabled'],
                 'rewind_disabled', 'rewind_disabled',
                 ['rehearsal/sessions.py', 'projection/clock.py', 'projection/rewind.py'],
                 '放映模式随首次登记固定，普通场不开放回片。')

    def test_ordinary_screening_and_old_report_shapes_are_unchanged(self):
        v = self.venue
        v.open()
        v.order()
        v.calibrate([0])
        ticks = [v.tick(beat, 'Q1' if beat == 2 else None) for beat in range(8)]
        self.assertTrue(ticks[-1]['finished'])
        for tick in ticks:
            self.assertNotIn('film_beat', tick)
            self.assertNotIn('rewind_truncated', tick)
        report = v.seal()
        self.assertNotIn('rewind', report)
        for playout in report['playouts']:
            self.assertNotIn('film_beats', playout)
            self.assertNotIn('truncated', playout)
        scene = v.scene()
        self.assertNotIn('rewind_enabled', scene)
        self.assertNotIn('film_origin', scene)


class RewindEligibilityTests(VenueTest):
    def _open_uncertain(self):
        v = self.venue
        v.open_rewind()
        v.order()
        v.calibrate([0, 1])
        return v

    def test_target_must_be_a_strictly_earlier_shown_picture_beat(self):
        v = self._open_uncertain()
        v.tick(0)
        v.tick(1)  # current film beat candidates are {1, 2}
        self.assert_problem('rewind_ineligible', v.rewind, 'R1', 1)
        self.assert_problem('rewind_ineligible', v.rewind, 'R1', 5)
        accepted = v.rewind('R1', 0)
        self.assertEqual(accepted['state'], 'pending')
        self.assertIsNone(accepted['effective_local_beat'])
        scenario('RW2', {'offsets': [0, 1], 'local_beat': 1, 'target': 1},
                 'rewind_ineligible', 'rewind_ineligible', 'pending', accepted['state'],
                 ['projection/rewind.py', 'projection/clock.py'],
                 '偏差 1 下当前画面可能已是第 2 拍，目标 1 不严格早于全部候选。')

    def test_same_identifier_same_params_reclaims_changed_params_conflict(self):
        v = self._open_uncertain()
        v.tick(0)
        v.tick(1)
        v.rewind('R1', 0)
        # Same id and params: idempotent continuation/reclaim.
        again = v.rewind('R1', 0)
        self.assertEqual(again['state'], 'pending')
        # Changed params on the accepted identifier, or a second identifier: 409.
        self.assert_problem('conflict', v.rewind, 'R1', 1)
        self.assert_problem('conflict', v.rewind, 'R2', 0)
        # Only one rewind per screening.
        v.tick(2)
        self.assertEqual(v.rewind('R1', 0)['state'], 'applied')
        self.assert_problem('conflict', v.rewind, 'R3', 0)

    def test_request_works_with_console_disconnected(self):
        v = self._open_uncertain()
        v.tick(0)
        v.tick(1)
        v.stop_console()
        accepted = v.rewind('R1', 0)
        self.assertEqual((accepted['screening_id'], accepted['state']), ('S', 'pending'))
        v.start_console()
        self.assertEqual(v.rewind('R1', 0), accepted)

    def test_unknown_screening_and_bad_target_are_rejected(self):
        v = self.venue
        v.open_rewind()
        v.calibrate([0])
        self.assert_problem('not_found', v.rewind, 'R', 0, 'ghost')
        v.tick(0)
        self.assert_problem('rewind_ineligible', v.rewind, 'R', -1)
        self.assert_problem('rewind_ineligible', v.rewind, 'R', 0)

    def test_rewind_applies_while_console_is_disconnected(self):
        v = self.venue
        v.open_rewind()
        v.order()
        v.calibrate([0])
        v.tick(0)
        v.tick(1)
        v.tick(2, 'Q1')
        v.stop_console()
        v.rewind('R1', 1)
        applied = v.tick(3)
        self.assertEqual(applied['film_beat'], 1)
        self.assertTrue(applied['rewind_truncated'])
        # The projection holds the effective receipt even with no console attached.
        self.assertEqual(v.rewind('R1', 1)['state'], 'applied')
        v.start_console()
        self.assertEqual(v.status()['outcome'], 'truncated')


class RewindApplicationTests(VenueTest):
    def test_truncates_active_narration_at_next_beat(self):
        v = self.venue
        v.open_rewind()
        v.order()
        v.calibrate([0])
        v.tick(0)
        v.tick(1)
        started = v.tick(2, 'Q1')
        self.assertEqual(started['action'], 'started')
        self.assertEqual(v.status()['outcome'], 'playing')
        v.rewind('R1', 1)
        applied = v.tick(3)
        self.assertEqual(applied['film_beat'], 1)
        self.assertTrue(applied['rewind_truncated'])
        self.assertEqual(applied['playout']['beats'], [2])
        self.assertTrue(applied['playout']['truncated'])
        receipt = v.status()
        self.assertEqual(receipt['outcome'], 'truncated')
        self.assertEqual(receipt['start_beat'], 2)
        # The same cue can never open again.
        self.assertEqual(v.tick(4, 'Q1')['action'], 'idle')
        scenario('RW3', {'target': 1, 'active_at': 2}, 'truncated', receipt['outcome'],
                 1, applied['film_beat'], ['projection/playout.py', 'projection/rewind.py',
                 'console/reconcile.py'], '下一拍即回片并截断在播口述，同号不再开口。')

    def test_let_sentence_finish_then_rewind_without_truncation(self):
        v = self.venue
        v.open_rewind()
        v.order()
        v.calibrate([0])
        v.tick(0)
        v.tick(1)
        v.tick(2, 'Q1')
        v.tick(3)  # narration completes on its own
        self.assertEqual(v.status()['outcome'], 'played')
        v.rewind('R1', 1)
        applied = v.tick(4)
        self.assertFalse(applied['rewind_truncated'])
        self.assertEqual(applied['film_beat'], 1)
        self.assertIsNone(applied['playout'])
        self.assertEqual(v.status()['outcome'], 'played')

    def test_rewind_without_active_narration_rewinds_next_beat(self):
        v = self.venue
        v.open_rewind()
        v.calibrate([0])
        v.tick(0)
        v.tick(1)
        v.rewind('R1', 0)
        applied = v.tick(2)
        self.assertEqual(applied['film_beat'], 0)
        self.assertFalse(applied['rewind_truncated'])
        self.assertEqual(v.rewind('R1', 0)['state'], 'applied')

    def test_pending_rewind_prevents_ending_at_original_tail(self):
        v = self.venue
        v.open_rewind()
        v.calibrate([0])
        for beat in range(7):  # walk to local beat 6, one before the original tail
            v.tick(beat)
        v.rewind('R1', 0)     # accepted while the picture is still running
        tail = v.tick(7)      # rewind applies at the next beat instead of closing
        self.assertFalse(tail['finished'])
        self.assertTrue(tail['rewind_truncated'] is False)
        self.assertEqual(tail['film_beat'], 0)
        self.assertEqual(v.rewind('R1', 0)['state'], 'applied')
        scenario('RW4', {'pending': True, 'original_tail': 7}, False, tail['finished'],
                 0, tail['film_beat'], ['projection/playout.py', 'projection/rewind.py'],
                 '待回片不得在原片尾结场，下一拍回到目标影片拍后从该处继续。')

    def test_film_beats_resume_from_target_and_local_beats_keep_increasing(self):
        v = self.venue
        v.open_rewind()
        v.order()
        v.order('Q2', 'AD1')
        v.calibrate([0])
        v.tick(0)
        v.tick(1)
        v.tick(2, 'Q1')
        v.rewind('R1', 1)
        v.tick(3)  # truncate Q1 at local 3, film resumes at 1
        restart = v.tick(4, 'Q2')  # local 4 -> film 2, inside window [2, 4)
        self.assertEqual(restart['film_beat'], 2)
        self.assertEqual(restart['playout']['film_beats'], [2])
        v.tick(5)  # film 3, narration completes
        self.assertEqual(v.status('Q2')['outcome'], 'played')
        last = None
        for beat in range(6, 12):
            last = v.tick(beat)
            if last['finished']:
                self.assertEqual(beat, 9)  # film 7 reached at local beat 9
                break
        self.assertTrue(last['finished'])


class RewindReportTests(VenueTest):
    def _truncated_scene(self):
        v = self.venue
        v.open_rewind()
        v.order()
        v.order('Q2', 'AD1')
        v.calibrate([0])
        v.tick(0)
        v.tick(1)
        v.tick(2, 'Q1')
        v.rewind('R1', 1)
        v.tick(3)
        v.tick(4, 'Q2')
        v.tick(5)
        for beat in range(6, 12):
            if v.tick(beat)['finished']:
                break
        return v

    def test_seal_keeps_boundary_local_and_film_beats_and_outcomes(self):
        v = self._truncated_scene()
        report = v.seal()
        self.assertEqual(report['rewind'], {
            'rewind_id': 'R1', 'target_film_beat': 1, 'state': 'applied',
            'effective_local_beat': 3})
        playouts = report['playouts']
        self.assertEqual([(row['cue_id'], row['beats'], row['film_beats'], row['truncated'])
                          for row in playouts],
                         [('Q1', [2], [2], True), ('Q2', [4, 5], [2, 3], False)])
        self.assertEqual([row['outcome'] for row in playouts], ['truncated', 'played'])
        self.assertEqual(report['last_beat'], 9)
        self.assertEqual(v.c('/read', report_id=report['report_id']), report)
        scenario('RW5', {'rewind_target': 1}, [2, 3], playouts[1]['film_beats'],
                 'truncated', playouts[0]['truncated'],
                 ['projection/playout.py', 'closeout/reconcile.py', 'closeout/seal.py'],
                 '场册保留回片分界、各次口述的当地拍与影片拍以及截断终局。')

    def test_status_distinguishes_playing_played_truncated_and_never_fixes_playing(self):
        v = self.venue
        v.open_rewind()
        v.order()
        v.order('Q2', 'AD1')
        v.calibrate([0])
        v.tick(0)
        v.tick(1)
        v.tick(2, 'Q1')
        self.assertEqual(v.status()['outcome'], 'playing')
        v.rewind('R1', 1)
        v.tick(3)
        self.assertEqual(v.status()['outcome'], 'truncated')
        v.tick(4, 'Q2')
        self.assertEqual(v.status('Q2')['outcome'], 'playing')
        v.tick(5)
        self.assertEqual(v.status('Q2')['outcome'], 'played')
        # An accepted but never started cue stays not_played at closeout.
        for beat in range(6, 12):
            if v.tick(beat)['finished']:
                break
        report = v.seal()
        self.assertIn(('Q1', 'truncated'), [(r['cue_id'], r['outcome']) for r in report['playouts']])

    def test_no_rewind_screening_reports_null_boundary(self):
        v = self.venue
        v.open_rewind()
        v.order()
        v.calibrate([0])
        for beat in range(8):
            v.tick(beat, 'Q1' if beat == 2 else None)
        report = v.seal()
        self.assertIsNone(report['rewind'])
        for playout in report['playouts']:
            self.assertIn('film_beats', playout)
            self.assertEqual(playout['outcome'], 'played')

    def test_reclaim_after_finish_and_reopen_preserves_effective_receipt(self):
        v = self._truncated_scene()
        receipt = v.rewind('R1', 1)
        self.assertEqual(receipt['state'], 'applied')
        report = v.seal()
        v.reopen()
        self.assertEqual(v.rewind('R1', 1), receipt)
        self.assertEqual(v.c('/read', report_id=report['report_id']), report)
        self.assertEqual(v.seal(), report)


class RewindSampleTailTests(VenueTest):
    def test_four_beat_film_rewinds_before_the_shared_tail(self):
        v = self.venue
        edition = rewind_material(v, 'rewind-tail', 4)
        v.open_rewind('S', edition)
        v.order()
        v.calibrate([0])
        v.tick(0)
        v.tick(1)
        v.tick(2, 'Q1')  # film beat 2 is the first of the two-beat narration
        # Film beat 3 is both the original tail and the narration's last beat, so the rewind
        # must be requested while the sentence is still playing and truncates it next beat.
        self.assertEqual(v.status()['outcome'], 'playing')
        v.rewind('R1', 1)
        applied = v.tick(3)  # local beats keep increasing; picture returns to film beat 1
        self.assertEqual((applied['local_beat'], applied['film_beat']), (3, 1))
        self.assertTrue(applied['rewind_truncated'])
        self.assertEqual(v.status()['outcome'], 'truncated')
        v.order('Q2', 'AD1')
        v.tick(4, 'Q2')  # film beat 2, narration restarts under a new cue number
        finish = v.tick(5)  # film beat 3, the real ending after rewind
        self.assertTrue(finish['finished'])
        report = v.seal()
        self.assertEqual([row['film_beats'] for row in report['playouts']], [[2], [2, 3]])
        self.assertEqual([row['outcome'] for row in report['playouts']], ['truncated', 'played'])
        self.assertEqual(report['rewind']['effective_local_beat'], 3)
        scenario('RW6', {'duration': 4, 'target': 1}, [2, 3],
                 report['playouts'][1]['film_beats'], 3,
                 report['rewind']['effective_local_beat'],
                 ['projection/rewind.py', 'projection/playout.py', 'closeout/reconcile.py'],
                 '原片尾与口述末拍重合，待回片不结场，回片后重走窗口才形成真正终局。')
