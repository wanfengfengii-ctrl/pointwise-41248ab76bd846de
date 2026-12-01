from screening_store import connect
from tests.support import VenueTest, scenario


class CloseoutTests(VenueTest):
    def test_early_seal_creates_no_report(self):
        v = self.venue
        v.open()
        v.calibrate([0])
        for beat in (0, 1, 2):
            v.tick(beat)
        rejected = self.assert_problem('not_finished', v.seal)
        no_report = self.assert_problem('not_found', v.c, '/read', report_id='R:S')
        self.assertEqual(v.tick(3)['local_beat'], 3)
        with connect(v.root / 'console.db') as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM reports').fetchone()[0], 0)
        scenario('N7', {'last_local_beat': 2, 'film_length': 8}, 'not_finished', rejected,
                 'not_found', no_report, ['projection/playout.py', 'closeout/seal.py', 'closeout/readback.py'],
                 '下一当地边界 3 小于片长 8。')

    def test_uncertain_film_end_blocks_seal(self):
        v = self.venue
        v.open()
        v.calibrate([-1, 0])
        for beat in range(7):
            v.tick(beat)
        at_seven = v.tick(7)
        self.assertFalse(at_seven['finished'])
        rejected = self.assert_problem('not_finished', v.seal)
        at_eight = v.tick(8)
        self.assertTrue(at_eight['finished'])
        report = v.seal()
        self.assertEqual(report['last_beat'], 8)
        scenario('N7.uncertain_end', {'last_local_beat': 7, 'offsets': [-1, 0], 'film_length': 8},
                 False, at_seven['finished'], 'not_finished', rejected,
                 ['projection/clock.py', 'projection/playout.py', 'closeout/seal.py'],
                 '下一当地拍 8 在偏差 -1 下仍对应电影第 7 拍。')

    def test_final_view_loss_and_no_play_discrepancies(self):
        v = self.venue
        v.open()
        v.order()
        v.order('Q2', 'AD2')
        v.blocked.add('/internal/accept')
        self.assertEqual(v.order('Q3', 'AD2')['delivery'], 'unknown')
        v.blocked.clear()
        v.calibrate([0])
        for beat in range(8):
            v.tick(beat, 'Q1' if beat == 2 else None)
        v.blocked.add('/internal/final')
        unreachable = self.assert_problem('unconfirmed', v.seal)
        self.assert_problem('not_found', v.c, '/read', report_id='R:S')
        self.assertEqual(v.status('Q2')['outcome'], 'pending')
        v.blocked.clear()
        unplayed = v.status('Q2')
        self.assertEqual((unplayed['outcome'], unplayed['delivery']), ('not_played', 'accepted'))
        report = v.seal()
        played_ids = [row['cue_id'] for row in report['playouts']]
        self.assertEqual(played_ids, ['Q1'])
        expected_differences = [['Q2', 'accepted_not_started'], ['Q3', 'not_delivered']]
        differences = [[row['cue_id'], row['reason']] for row in report['discrepancies']]
        self.assertEqual(differences, expected_differences)
        self.assertEqual(v.status('Q3')['delivery'], 'undelivered')
        self.assertEqual(v.order('Q2', 'AD2'), unplayed)
        self.assert_problem('conflict', v.order, 'Q4', 'AD2')
        self.assertEqual(v.seal(), report)
        scenario('N8.result_unreachable', {'finished': True, 'blocked': '/internal/final'},
                 'unconfirmed', unreachable, 'R:S', report['report_id'],
                 ['closeout/reconcile.py', 'closeout/seal.py'],
                 '无终局时不能封册，恢复同场权威视图才产生册号。')
        scenario('N8.no_play_discrepancy', {'played': ['Q1'], 'accepted_only': ['Q2'], 'not_sent': ['Q3']},
                 ['Q1'], played_ids, expected_differences, differences,
                 ['projection/playout.py', 'closeout/reconcile.py', 'closeout/discrepancies.py', 'closeout/seal.py'],
                 '已接不等于实播，只有实际走了第 2、3 拍的 Q1 进入实播账。')

    def test_report_keeps_order_and_frozen_provenance(self):
        v = self.venue
        sample = v.c('/seed')
        original = v.c('/edition', edition_id=sample['edition_id'])
        v.open(edition=original)
        v.open('other', original)
        v.order('Z1', 'AD1')
        v.order('A2', 'AD2')
        v.calibrate([0])
        for beat in range(8):
            v.tick(beat, {2: 'Z1', 6: 'A2'}.get(beat))
        report = v.seal()
        order = [row['cue_id'] for row in report['playouts']]
        self.assertEqual(order, ['Z1', 'A2'])
        self.assertEqual([row['start_beat'] for row in report['playouts']], [2, 6])
        self.assertEqual(report['edition_source'], sample['sample_id'])
        self.assertEqual(report['discrepancies'], [])
        self.assert_problem('not_finished', v.seal, 'other')
        scenario('N8', {'play_starts': [2, 6], 'other_screening': 'unstarted'},
                 ['Z1', 'A2'], order, [2, 6], [row['start_beat'] for row in report['playouts']],
                 ['projection/playout.py', 'closeout/reconcile.py', 'closeout/seal.py'],
                 '按当地起播拍排列，因为 Z1 先播，按领播号排序会颠倒顺序。')

        revised = [dict(narration) for narration in original['narrations']]
        revised[0]['text'] = '此句只在后发行版。'
        newer = v.c('/release', film_id=original['film_id'], dialogue=original['dialogue'], narrations=revised)
        self.assertNotEqual(newer['edition_id'], original['edition_id'])
        v.order('Z1', 'AD2', 'other')
        v.calibrate([0], screening_id='other')
        for beat in range(8):
            v.tick(beat, 'Z1' if beat == 6 else None, 'other')
        other_report = v.seal('other')
        self.assertEqual(other_report['playouts'][0]['script_id'], 'AD2')
        v.reopen()
        readback = v.c('/read', report_id=report['report_id'])
        self.assertEqual(readback, report)
        self.assertEqual(v.seal(), report)
        self.assertEqual(readback['edition_id'], original['edition_id'])
        self.assertEqual(readback['playouts'][0]['text'], '桥下灯影缓缓亮起。')
        scenario('N8.stable_read', {'new_edition': newer['edition_id'], 'other_report': other_report['report_id']},
                 original['edition_id'], readback['edition_id'], '桥下灯影缓缓亮起。',
                 readback['playouts'][0]['text'], ['program/releases.py', 'closeout/seal.py', 'closeout/readback.py'],
                 '原封固定了 A 版稿件和本场身份，另一场同号及新版文字都不能改变它。')
