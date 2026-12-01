from screening_http import Unreachable
from tests.support import VenueTest, scenario


class PerformanceTests(VenueTest):
    def test_uncertain_offsets_protect_whole_narration(self):
        v = self.venue
        v.open()
        self.assertEqual(v.order()['delivery'], 'accepted')
        v.calibrate([0, 1])
        v.tick(0)
        v.tick(1)
        action = v.tick(2, 'Q1')
        self.assertEqual(action['action'], 'idle')
        self.assertIsNone(action['playout'])
        self.assertIsNone(v.playout())
        pending = v.status()
        self.assertEqual(pending['outcome'], 'pending')
        self.assertEqual(v.scene()['last_beat'], 2)
        scenario('N3', {'local_beat': 2, 'offsets': [0, 1], 'dialogue': [[4, 6]], 'length': 2},
                 'idle', action['action'], 'pending', pending['outcome'],
                 ['projection/admission.py', 'projection/playout.py', 'console/reconcile.py'],
                 '偏差 1 将口述映射到 [3,5)，覆盖原声第 4 拍。')

    def test_conflicting_evidence_survives_reopen(self):
        v = self.venue
        v.open()
        v.order()
        v.calibrate([1, 0, 1])
        collision = self.assert_problem('conflict', v.calibrate, [2], 'precise')
        retained = v.scene()['offsets']
        self.assertEqual(retained, [0, 1])
        v.reopen()
        self.assertEqual(v.scene()['offsets'], [0, 1])
        narrowed = v.calibrate([0], 'precise')['offsets']
        self.assertEqual(narrowed, [0])
        self.assertEqual(v.calibrate([0, 1], 'rough')['offsets'], [0])
        self.assert_problem('conflict', v.calibrate, [1], 'rough')
        self.assertEqual(v.scene()['offsets'], [0])
        v.tick(0)
        v.tick(1)
        start = v.tick(2, 'Q1')
        self.assertEqual(start['action'], 'started')
        scenario('N4', {'official': [0, 1], 'submitted': [2]}, 'conflict', collision,
                 [0, 1], retained, ['projection/calibration.py', 'projection/clock.py'],
                 '两个非空集合交集为空，拒绝后的正式集合仍为 [0,1]。')
        scenario('N4.persisted_conflict', {'reopen': True, 'submitted': [0]}, [0], narrowed,
                 'started', start['action'], ['projection/calibration.py', 'projection/playout.py'],
                 '若旧证据被 [2] 污染，重开后 [0] 便无法生效。')

    def test_disconnect_refine_start_and_continue(self):
        v = self.venue
        v.open()
        v.calibrate([0, 1])
        v.tick(0)
        v.tick(1)
        self.assertEqual(v.order()['delivery'], 'accepted')
        v.stop_console()
        narrowed = v.calibrate([0], 'closer')['offsets']
        self.assertEqual(narrowed, [0])
        started = v.tick(2, 'Q1')
        self.assertEqual(started['action'], 'started')
        self.assertEqual(started['playout']['beats'], [2])
        self.assertFalse(started['playout']['completed'])
        jump = self.assert_problem('invalid', v.tick, 4)
        unknown = self.assert_problem('not_found', v.tick, 3, 'unknown')
        self.assertEqual(v.scene()['last_beat'], 2)
        self.assertEqual(v.playout()['beats'], [2])
        continued = v.tick(3)
        self.assertEqual(continued['action'], 'continued')
        self.assertEqual(continued['playout']['beats'], [2, 3])
        self.assertTrue(continued['playout']['completed'])
        v.start_console()
        receipt = v.status()
        self.assertEqual((receipt['cue_id'], receipt['script_id'], receipt['start_beat']), ('Q1', 'AD1', 2))
        scenario('N5', {'console_stopped': True, 'new_offsets': [0], 'requested': 2},
                 'started', started['action'], ['Q1', 'AD1', 2],
                 [receipt['cue_id'], receipt['script_id'], receipt['start_beat']],
                 ['console/dispatch.py', 'projection/admission.py', 'projection/playout.py', 'console/reconcile.py'],
                 '精校后唯一映射为 [2,4)，原号当拍起播。')
        scenario('N5.tick_continuity', {'start': 2, 'jump': 4, 'bad_cue_at': 3, 'retry': 3},
                 ['invalid', 'not_found'], [jump, unknown], [2, 3], continued['playout']['beats'],
                 ['projection/clock.py', 'projection/playout.py'], '只处理连续的两个合法拍。')

    def test_lost_playout_reply_reopens_and_preserves_identity(self):
        v = self.venue
        v.open()
        v.blocked.add('/internal/accept')
        self.assertEqual(v.order()['delivery'], 'unknown')
        self.assert_problem('not_found', v.tick, 0, 'Q1')
        v.blocked.clear()
        v.drop_once.add('/internal/accept')
        self.assertEqual(v.order()['delivery'], 'unknown')
        self.assertEqual(v.order()['delivery'], 'accepted')
        v.calibrate([0])
        v.tick(0)
        v.tick(1)
        v.drop_once.add('/tick')
        with self.assertRaises(Unreachable):
            v.tick(2, 'Q1')
        v.reopen()
        v.blocked.add('/internal/result')
        pending = v.status()
        self.assertEqual(pending['outcome'], 'pending')
        v.blocked.clear()
        receipt = v.order()
        self.assertEqual((receipt['outcome'], receipt['start_beat'], receipt['script_id']), ('played', 2, 'AD1'))
        conflict = self.assert_problem('conflict', v.order, 'Q1', 'AD2')
        v.tick(3, 'Q1')
        repeated = v.tick(4, 'Q1')
        self.assertEqual(repeated['action'], 'idle')
        for beat in (5, 6, 7):
            v.tick(beat)
        v.reopen()
        self.assertEqual(v.order(), receipt)
        self.assertEqual(v.status(), receipt)
        final = v.p('/internal/final', screening_id='S')
        self.assertEqual([(row['cue_id'], row['script_id']) for row in final['accepted']], [('Q1', 'AD1')])
        self.assertEqual([row['beats'] for row in final['playouts']], [[2, 3]])
        scenario('N6', {'lost_response': '/tick', 'reopen': True}, 'pending', pending['outcome'],
                 [[2, 3]], [row['beats'] for row in final['playouts']],
                 ['projection/playout.py', 'console/reconcile.py', 'console/receipts.py'],
                 '提交已实播但丢答，恢复取证后只存在一段现场记录。')
        scenario('N6.order_identity', {'original': 'AD1', 'retry': 'AD2', 'cue_id': 'Q1'},
                 'conflict', conflict, ['AD1'], [row['script_id'] for row in final['accepted']],
                 ['console/orders.py', 'console/dispatch.py', 'projection/admission.py'],
                 '原号应始终只对应第一次提交的稿 AD1。')

    def test_receipt_uses_shifted_actual_start(self):
        v = self.venue
        v.open()
        v.order()
        v.calibrate([-1, 0])
        v.tick(0)
        v.tick(1)
        self.assertEqual(v.tick(2, 'Q1')['action'], 'idle')
        v.calibrate([-1], 'precise')
        v.drop_once.add('/tick')
        with self.assertRaises(Unreachable):
            v.tick(3, 'Q1')
        v.reopen()
        actual = v.playout()
        self.assertEqual(actual['start_beat'], 3)
        receipt = v.status()
        self.assertEqual((receipt['cue_id'], receipt['script_id'], receipt['start_beat']), ('Q1', 'AD1', 3))
        self.assertEqual(v.order(), receipt)
        continued = v.tick(4)
        self.assertEqual(continued['playout']['beats'], [3, 4])
        self.assertTrue(continued['playout']['completed'])
        scenario('N6.actual_origin', {'local_attempts': [2, 3], 'refined': [-1], 'cue_id': 'Q1'},
                 3, actual['start_beat'], 3, receipt['start_beat'],
                 ['projection/admission.py', 'projection/playout.py', 'console/reconcile.py', 'console/receipts.py'],
                 '电影第 2 拍减去偏差 -1，得到实际当地第 3 拍。')

    def test_no_evidence_advances_without_starting(self):
        v = self.venue
        v.open()
        v.order()
        self.assert_problem('not_found', v.status, 'unknown')
        v.tick(0)
        v.tick(1)
        self.assertEqual(v.tick(2, 'Q1')['action'], 'idle')
        self.assertIsNone(v.playout())
        self.assertEqual(v.scene()['last_beat'], 2)
