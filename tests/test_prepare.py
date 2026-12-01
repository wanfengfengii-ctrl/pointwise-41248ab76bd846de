from screening_store import connect
from tests.support import VenueTest, scenario


class PreparationTests(VenueTest):
    def test_touching_boundary_qualifies_and_opens(self):
        v = self.venue
        edition = v.edition(dialogue=((5, 6), (4, 5), (4, 6)), window=(2, 3))
        self.assertEqual(edition['dialogue'], [[4, 6]])
        preview = v.c('/preview', edition_id=edition['edition_id'], script_id='AD1')
        self.assertEqual(preview['quiet_gaps'], [[0, 4], [6, 8]])
        self.assertEqual(preview['eligible_start_ranges'], [[2, 3]])
        self.assertTrue(preview['eligible'])
        opened = v.open(edition=edition)
        self.assertTrue(opened['opened'])
        self.assertEqual(v.scene()['edition'], edition)
        scenario('N1', {'dialogue': [[5, 6], [4, 5], [4, 6]], 'length': 2, 'window': [2, 3]},
                 [[2, 3]], preview['eligible_start_ranges'], edition['edition_id'],
                 v.scene()['edition']['edition_id'], ['program/dialogue.py', 'rehearsal/windows.py',
                 'rehearsal/sessions.py', 'projection/clock.py'], '两拍覆盖 [2,4)，与原声在 4 处贴边。')

    def test_dialogue_inputs_and_invalid_draft(self):
        v = self.venue
        edition = v.edition(dialogue=())
        film_id = edition['film_id']
        preview = v.c('/preview', edition_id=edition['edition_id'], script_id='AD1')
        self.assertEqual(preview['quiet_gaps'], [[0, 8]])
        self.assertEqual(preview['eligible_start_ranges'], [[2, 4]])
        self.assertTrue(v.open(edition=edition)['opened'])
        self.assertEqual(v.scene()['edition']['dialogue'], [])
        for dialogue in (None, [[4, 9]], [[True, 6]], [[5, 5]]):
            with self.subTest(dialogue=dialogue):
                self.assert_problem('invalid', v.c, '/release', film_id=film_id,
                                    dialogue=dialogue, narrations=edition['narrations'])
        missing = self.assert_problem('invalid', v.c, '/release', film_id=film_id,
                                      narrations=edition['narrations'])
        good = v.c('/draft/save', draft_id='editing', film_id=film_id,
                   dialogue=[], narrations=edition['narrations'])
        self.assert_problem('invalid', v.c, '/draft/save', draft_id='editing', film_id=film_id,
                            dialogue=[[4, 9]], narrations=edition['narrations'])
        self.assertEqual(v.c('/draft', draft_id='editing'), good)
        self.assert_problem('not_found', v.c, '/edition', edition_id='E2')
        incomplete = dict(edition)
        del incomplete['dialogue']
        self.assert_problem('invalid', v.p, '/internal/install', screening_id='missing', edition=incomplete)
        self.assert_problem('not_found', v.scene, 'missing')
        scenario('N1.dialogue_inputs', {'explicit': [], 'invalid': [[4, 9]], 'missing': True},
                 [[0, 8]], preview['quiet_gaps'], 'invalid', missing,
                 ['program/dialogue.py', 'program/releases.py', 'rehearsal/windows.py'],
                 '显式空表使整片静音；缺失入参与越界不产生第二版。')

    def test_original_approval_installs_original_edition(self):
        v = self.venue
        original = v.edition()
        approval = v.approve(original['edition_id'])
        newer = v.edition(dialogue=((3, 6),), script='新版稿件')
        preview = v.c('/preview', edition_id=newer['edition_id'], script_id='AD1')
        self.assertEqual(preview['eligible_start_ranges'], [])
        opened = v.c('/open', approval_id=approval, screening_id='S')
        self.assertEqual(opened['edition_id'], original['edition_id'])
        self.assertEqual(v.scene()['edition'], original)
        self.assertEqual(v.c('/edition', edition_id=newer['edition_id']), newer)
        scenario('N1.edition_binding', {'approved': original['edition_id'], 'later': newer['edition_id']},
                 original['edition_id'], opened['edition_id'], [[4, 6]], v.scene()['edition']['dialogue'],
                 ['program/releases.py', 'rehearsal/approval.py', 'rehearsal/sessions.py', 'projection/clock.py'],
                 'B 版从第 3 拍有原声；原核准只能安装从第 4 拍有原声的 A。')

    def test_open_recovers_after_install_reply_is_lost(self):
        v = self.venue
        edition = v.edition()
        approval = v.approve(edition['edition_id'])
        v.drop_once.add('/internal/install')
        first = v.c('/open', approval_id=approval, screening_id='S')
        self.assertFalse(first['opened'])
        self.assertEqual(v.scene()['edition'], edition)
        self.assert_problem('conflict', v.order)
        v.calibrate([0])
        v.tick(0)
        again = v.c('/open', approval_id=approval, screening_id='S')
        self.assertTrue(again['opened'])
        live = v.scene()
        self.assertEqual((live['last_beat'], live['offsets']), (0, [0]))
        new_approval = v.approve(v.edition()['edition_id'])
        self.assert_problem('conflict', v.c, '/open', approval_id=new_approval, screening_id='S')
        self.assertEqual(v.scene(), live)
        scenario('N1.open_retry', {'discard': 'install response', 'advance': 0},
                 [False, True], [first['opened'], again['opened']], [0, [0]],
                 [live['last_beat'], live['offsets']], ['rehearsal/sessions.py', 'projection/clock.py'],
                 '首次确认丢失，已提交的现场第 0 拍和证据在同号重试后保留。')

    def test_overlap_prevents_approval_and_opening(self):
        v = self.venue
        edition = v.edition(window=(3, 4))
        preview = v.c('/preview', edition_id=edition['edition_id'], script_id='AD1')
        self.assertFalse(preview['eligible'])
        self.assertEqual(preview['eligible_start_ranges'], [])
        denied = self.assert_problem('not_approved', v.c, '/approve', edition_id=edition['edition_id'])
        missing = self.assert_problem('not_found', v.c, '/open', approval_id=f"A:{edition['edition_id']}",
                                      screening_id='S')
        no_scene = self.assert_problem('not_found', v.scene)
        self.assert_problem('not_found', v.tick, 0)
        self.assertEqual(v.c('/edition', edition_id=edition['edition_id']), edition)
        scenario('N2', {'dialogue': [[4, 6]], 'start': 3, 'length': 2}, [], preview['eligible_start_ranges'],
                 'not_approved', denied, ['rehearsal/windows.py', 'rehearsal/approval.py'],
                 '第 3 拍开始覆盖 [3,5)，与 [4,6) 交于 [4,5)。')
        scenario('N2.open_denied', {'screening_id': 'S', 'qualified': False}, 'not_found', missing,
                 'not_found', no_scene, ['rehearsal/approval.py', 'rehearsal/sessions.py', 'projection/clock.py'],
                 '不合格校样无法生成核准，因此同场现场查询无记录。')

    def test_seed_rerun_retains_user_draft_and_release(self):
        v = self.venue
        sample = v.c('/seed')
        draft = v.c('/draft', draft_id=sample['draft_id'])
        original = v.c('/edition', edition_id=sample['edition_id'])
        draft['narrations'][0]['text'] = '编辑改成这一句。'
        update = dict(film_id=draft['film_id'], dialogue=draft['dialogue'], narrations=draft['narrations'])
        v.c('/draft/save', draft_id=sample['draft_id'], **update)
        newer = v.c('/release', **update)
        v.reopen()
        self.assertEqual(v.c('/seed'), sample)
        repeated = v.c('/seed')
        self.assertEqual(repeated, sample)
        updated_text = v.c('/draft', draft_id=sample['draft_id'])['narrations'][0]['text']
        self.assertEqual(updated_text, '编辑改成这一句。')
        self.assertEqual(v.c('/edition', edition_id=sample['edition_id']), original)
        self.assertEqual(v.c('/edition', edition_id=newer['edition_id']), newer)
        with connect(v.root / 'console.db') as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM sample_catalog').fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM editions').fetchone()[0], 2)
        scenario('N1.seed_rerun', {'sample_id': sample['sample_id'], 'separate_release': newer['edition_id']},
                 sample, repeated, '编辑改成这一句。', updated_text,
                 ['program/seed.py', 'program/drafts.py', 'program/releases.py'],
                 '重跑前的手工改稿和两份已知版次应原样存在。')

    def test_seed_collision_is_atomic(self):
        v = self.venue
        v.c('/film/register', film_id='local', duration=3)
        original = v.c('/draft/save', draft_id='river-lanterns-draft', film_id='local',
                       dialogue=[[1, 2]], narrations=[])
        collision = self.assert_problem('conflict', v.c, '/seed')
        self.assertEqual(v.c('/draft', draft_id='river-lanterns-draft'), original)
        no_film = self.assert_problem('not_found', v.c, '/film', film_id='river-lanterns')
        self.assert_problem('not_found', v.c, '/edition', edition_id='river-lanterns-edition')
        with connect(v.root / 'console.db') as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM sample_catalog').fetchone()[0], 0)
        scenario('N1.seed_collision', {'occupied_draft': 'river-lanterns-draft', 'owner': 'local'},
                 'conflict', collision, 'not_found', no_film, ['program/seed.py', 'program/drafts.py'],
                 '占号来自用户草稿，初始化不写入样例影片、发行或登记。')
