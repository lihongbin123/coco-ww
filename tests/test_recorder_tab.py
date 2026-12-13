"""跑轴复盘页(C1 影院布局): 分圈、事件跳转、此刻信息、播放、展开收起。"""
import json
import os
import shutil
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.recorder.runs import RunData

TEAM = [{'i': 0, 'n': 'Hsin'}, {'i': 1, 'n': 'Suoming'}, {'i': 2, 'n': 'Lily'}]
NAME = '20261126_120000_Hsin__Suoming__Lily.jsonl'


def run_events():
    """三人轮换: Hsin 上场开一圈。第 3 圈 Suoming 那段慢 4 秒。"""
    events = [{'e': 'start', 't': 0, 'wall': 1795000000.0, 'size': [1920, 1080], 'team': TEAM}]
    t, lap = 1.0, 0
    for lap in range(5):
        for slot, length in ((0, 3.0), (1, 2.0 + (4.0 if lap == 2 else 0.0)), (2, 2.0)):
            events.append({'e': 'field', 't': round(t, 3), 'team': 1, 'i': slot, 'cnt': 3})
            events.append({'e': 'in', 't': round(t + 0.5, 3), 'a': 'key', 'k': 'e'})
            t += length
    events.append({'e': 'field', 't': round(t, 3), 'team': 1, 'i': 0, 'cnt': 3})
    # 按住左键 1.5 秒(算按住 A), 连按两下切 Suoming, 一下 Shift 闪避, 一句 WARN 连刷三次, 一个读屏段, 一个打点
    events += [
        {'e': 'in', 't': 4.0, 'a': 'key', 'k': '2'},
        {'e': 'in', 't': 4.1, 'a': 'key', 'k': '2'},
        {'e': 'in', 't': 4.7, 'a': 'key', 'k': 'lshift'},
        {'e': 'in', 't': 2.0, 'a': 'md', 'k': 'left'},
        {'e': 'in', 't': 3.5, 'a': 'mu', 'k': 'left'},
        {'e': 'log', 't': 2.2, 'l': 30, 'm': 'found multiple rings 2'},
        {'e': 'log', 't': 2.3, 'l': 30, 'm': 'found multiple rings 2'},
        {'e': 'log', 't': 2.4, 'l': 30, 'm': 'found multiple rings 2'},
        {'e': 'log', 't': 2.6, 'l': 20, 'm': 'hello'},
        {'e': 'read', 't': 2.0, 't2': 2.9, 'k': 'find', 'name': 'forte_full', 'ok': False, 'n': 4,
         'src': 'Hsin.py:10 check'},
        {'e': 'mark', 't': 5.0, 'name': 'boss_hp', 'v': 0.5},
    ]
    events.append({'e': 'end', 't': round(t + 1.0, 3), 'reason': '测试'})
    return events


def write_run(folder):
    path = os.path.join(folder, NAME)
    with open(path, 'w', encoding='utf-8') as f:
        for event in run_events():
            f.write(json.dumps(event, ensure_ascii=False) + '\n')
    return path


class LapInfoTest(unittest.TestCase):
    def setUp(self):
        from src.recorder.RecorderTab import LapInfo
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        self.run = RunData(write_run(folder))
        self.info = LapInfo(self.run, 0)

    def test_laps_and_position(self):
        self.assertEqual(len(self.info.laps), 5)
        self.assertEqual(self.info.lap_at(0.5), -1)
        self.assertEqual(self.info.lap_at(1.5), 0)
        self.assertEqual(self.info.lap_at(self.run.duration), 5)

    def test_slow_lap_is_marked(self):
        self.assertAlmostEqual(self.info.over(2), 4.0, places=3)
        self.assertAlmostEqual(self.info.over(0), 0.0, places=3)

    def test_segment_has_median(self):
        start = self.info.laps[2][0]
        t0, duration, median = self.info.segment_at(2, start + 3.5)
        self.assertAlmostEqual(t0, start + 3.0, places=3)
        self.assertAlmostEqual(duration, 6.0, places=3)
        self.assertAlmostEqual(median, 2.0, places=3)

    def test_no_slot_means_no_laps(self):
        from src.recorder.RecorderTab import LapInfo
        info = LapInfo(self.run, None)
        self.assertIsNone(info.lap_at(3.0))
        self.assertIsNone(info.segment_at(None, 3.0))


class TabTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from src.recorder.RecorderTab import AxisRecorderTab
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        write_run(self.folder)
        self.tab = AxisRecorderTab(out_dir=self.folder)
        self.tab.resize(1176, 700)
        self.tab.show()
        self.addCleanup(self.tab.deleteLater)
        self.addCleanup(self.tab.dispose)
        for _ in range(5):
            self.app.processEvents()
        # 默认按上场次数最少的角色(这里是 Suoming)分圈; 测试按 Hsin 分, 一圈从 Hsin 上场算起
        self.default_laps = len(self.tab.lap_info.laps)
        self.tab.lap_box.setCurrentIndex(self.tab.lap_box.findData(0))

    def test_loads_newest_run_at_start(self):
        tab = self.tab
        self.assertIsNotNone(tab.run)
        self.assertEqual(tab.t, 0.0)
        self.assertEqual(self.default_laps, 4)
        self.assertEqual(len(tab.lap_info.laps), 5)
        self.assertFalse(tab.drawer.isVisible())
        self.assertFalse(tab.canvas.full)
        self.assertEqual([lane.kind for lane in tab.canvas.lanes], ['field', 'keys', 'alerts'])

    def test_overlay_shows_lap_field_and_hold(self):
        tab = self.tab
        tab._set_time(3.0, 'strip')
        overlay = tab.frame_panel.view.overlay
        self.assertEqual(overlay['title'], '第 1 圈')
        self.assertEqual(overlay['time'], '3.000s')
        name, _, text = overlay['field']
        self.assertEqual(name, 'Hsin')
        self.assertIn('本段 2.00s / 3.00s', text)
        self.assertIn('中位 3.00', text)
        label, frac, _ = overlay['hold']
        self.assertEqual(label, '按住A')
        self.assertAlmostEqual(frac, 1 / 1.5, places=3)
        self.assertEqual(tab.canvas.cursor_t, 3.0)
        self.assertEqual(tab.lap_strip.cursor_t, 3.0)

    def test_overlay_shows_recent_ops(self):
        tab = self.tab
        tab._set_time(3.0, 'strip')
        ops = tab.frame_panel.view.overlay['ops']
        self.assertEqual([op[0] for op in ops], ['E', 'A'])  # 1.5 按 E, 2.0 按下左键
        self.assertAlmostEqual(ops[-1][1], 1.0, places=3)
        tab._set_time(4.05, 'strip')
        label, age, slot = tab.frame_panel.view.overlay['ops'][-1]
        self.assertEqual((label, slot), ('切Suoming', 1))  # 只数到此刻, 第二下还没按
        self.assertAlmostEqual(age, 0.05, places=3)
        tab._set_time(4.8, 'strip')
        labels = [op[0] for op in tab.frame_panel.view.overlay['ops']]
        self.assertEqual(labels[-3:], ['切Suoming×2', 'E', '闪避'])
        tab._set_time(21.0, 'strip')  # 第 3 圈 Suoming 慢的那段, 2 秒内没按键: 行还在, 是空的
        self.assertEqual(tab.frame_panel.view.overlay['ops'], [])
        self.assertFalse(tab.grab().isNull())

    def test_now_panel_lists_reads_logs_and_next(self):
        tab = self.tab
        tab._set_time(2.5, 'strip')
        panel = tab.now_panel
        self.assertIn('forte_full', panel.reads_label.text())
        self.assertIn('没认到', panel.reads_label.text())
        self.assertIn('×3', panel.logs_label.text())  # 连刷三次合成一条
        self.assertIn('hello', panel.logs_label.text())
        self.assertIn('松开 A', panel.next_label.text())

    def test_event_steps(self):
        tab = self.tab
        tab._set_time(2.5, 'strip')
        tab._step_event(1)
        self.assertAlmostEqual(tab.t, 3.5)  # 松开左键
        tab._step_event(1)
        self.assertAlmostEqual(tab.t, 4.0)  # Suoming 上场
        tab._step_event(-1)
        self.assertAlmostEqual(tab.t, 3.5)

    def test_play_moves_cursor_and_stops_at_end(self):
        tab = self.tab
        tab._set_time(tab.run.duration - 0.05, 'strip')
        tab._toggle_play()
        self.assertTrue(tab.play_timer.isActive())
        tab._last_tick -= 1.0  # 假装过了 1 秒
        tab._play_tick()
        self.assertEqual(tab.t, tab.run.duration)
        self.assertFalse(tab.play_timer.isActive())
        tab._toggle_play()  # 到头了再播从头开始
        self.assertTrue(tab.play_timer.isActive())
        self.assertLess(tab.t, 0.1)
        tab._stop_play()

    def test_toggle_lanes_and_drawer(self):
        tab = self.tab
        compact = tab.progress.maximumHeight()
        tab.now_panel.set_lanes(True)
        self.assertTrue(tab.canvas.full)
        self.assertIn('read', [lane.kind for lane in tab.canvas.lanes])
        self.assertGreater(tab.progress.maximumHeight(), compact)
        tab.now_panel.set_lanes(False)
        self.assertEqual(tab.progress.maximumHeight(), compact)
        tab.now_panel.set_drawer(True)
        self.assertTrue(tab.drawer.isVisible())
        tab._set_time(5.0, 'strip')
        self.assertTrue(tab.table.selectionModel().hasSelection())
        tab.now_panel.set_drawer(False)
        self.assertFalse(tab.drawer.isVisible())

    def test_lap_change_updates_strip(self):
        tab = self.tab
        tab.lap_box.setCurrentIndex(0)  # 不分圈
        self.assertEqual(tab.lap_info.laps, [])
        self.assertTrue(all(segment[5] is not None for segment in tab.lap_strip.segments))  # 按谁在场上色
        tab._set_time(3.0, 'strip')
        self.assertEqual(tab.frame_panel.view.overlay['title'], '')

    def test_renders(self):
        tab = self.tab
        tab._set_time(10.0, 'strip')
        self.assertFalse(tab.grab().isNull())


def game_data():
    """和 run_events 同一局的游戏日志事件: 4.0 按 2 之后游戏 4.012 换到实体 2(Suoming), 带延奏;
    5.0 Suoming 声骸 CD 中没放出来; 6~8 秒大招演出; 后台被动不画。实体 3 没认出号位, 用蓝图名。"""
    return {
        'v': 1, 'files': ['Client.log'], 'from': -3.0, 'to': 50.0,
        'actors': {'1': {'bp': 'Xinyuehu', 'kind': 'Player'}, '2': {'bp': 'Suoming2', 'kind': 'Player'},
                   '3': {'bp': 'Lili', 'kind': 'Player'}, '9': {'bp': 'MB1BossMd10011', 'kind': 'Monster'}},
        'events': [
            {'t': 1.51, 'k': 'skill', 'w': 1, 'id': 1, 'n': '技能1', 'how': 'in', 'd': 0.4},
            {'t': 3.0, 'k': 'con', 'w': 1},
            {'t': 4.012, 'k': 'use', 'w': 1},
            {'t': 4.012, 'k': 'swap', 'w': 2, 'out': 1},
            {'t': 5.0, 'k': 'rej', 'w': 2, 'id': 5, 'n': '召唤幻象', 'how': 'in', 'why': '技能处于CD中'},
            {'t': 6.0, 'k': 'skill', 'w': 2, 'id': 6, 'n': '大招', 'how': 'in', 'd': 2.5},
            {'t': 6.0, 'k': 'stop', 'w': 2, 'x': 'u', 't2': 8.0, 'n': '大招'},
            {'t': 9.0, 'k': 'mon', 'w': 9, 's': '瘫痪'},
            {'t': 9.5, 'k': 'skill', 'w': 3, 'id': 7, 'n': '协同攻击被动', 'how': 'trig'},
        ],
    }


class GameLaneTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from src.recorder.RecorderTab import AxisRecorderTab
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.run_path = write_run(self.folder)
        self.game_path = os.path.splitext(self.run_path)[0] + '.game.json'
        self.tab = AxisRecorderTab(out_dir=self.folder)
        self.tab.resize(1176, 700)
        self.tab.show()
        self.addCleanup(self.tab.deleteLater)
        self.addCleanup(self.tab.dispose)
        for _ in range(5):
            self.app.processEvents()

    def write_game(self):
        with open(self.game_path, 'w', encoding='utf-8') as f:
            json.dump(game_data(), f, ensure_ascii=False)

    def lane(self, kind):
        return next(lane for lane in self.tab.canvas.lanes if lane.kind == kind)

    def test_game_lane_appears_when_events_are_written(self):
        tab = self.tab
        tab._set_time(5.5, 'strip')
        self.assertEqual([lane.kind for lane in tab.canvas.lanes], ['field', 'keys', 'alerts'])
        self.assertFalse(tab.now_panel.game_label.isVisible())
        self.write_game()
        tab.refresh()  # 收尾十几秒后游戏日志才对上: 刷新时补进来, 光标不动
        self.assertEqual([lane.kind for lane in tab.canvas.lanes], ['field', 'keys', 'game', 'alerts'])
        self.assertEqual(tab.t, 5.5)
        self.assertEqual(tab.run.game.slots, {1: 0, 2: 1})
        # 协奏用掉不单画(换人那里写了变奏), 后台被动不画
        self.assertEqual([e['k'] for e in self.lane('game').items],
                         ['skill', 'con', 'swap', 'rej', 'skill', 'stop', 'mon'])
        self.assertEqual(tab.game_action.text(), '对上游戏日志(重读)')
        tab.now_panel.set_lanes(True)
        self.assertEqual([lane.kind for lane in tab.canvas.lanes][:5], ['field', 'perform', 'keys', 'game', 'mouse'])
        self.assertFalse(tab.grab().isNull())

    def test_now_panel_table_and_moments(self):
        self.write_game()
        tab = self.tab
        tab.refresh(force=True)
        tab._set_time(5.0, 'strip')
        text = tab.now_panel.game_label.text()
        self.assertIn('Suoming 召唤幻象 没放出来: 技能处于CD中', text)
        self.assertIn('Hsin 延奏 → Suoming 变奏入场', text)
        tab._set_time(7.0, 'strip')
        self.assertIn('演出中', tab.now_panel.game_label.text())
        self.assertIn('还剩 1.00s', tab.now_panel.game_label.text())
        rows = [row for row in tab.model.rows if row[2] == '游戏']
        self.assertEqual(len(rows), 8)  # 后台被动不进表
        self.assertEqual(len(tab.model.rows), len(tab.model.events))
        self.assertTrue(any(t == 5.0 and '没放出来' in text for t, text in tab.moments))
        self.assertTrue(any(t == 6.0 and '演出' in text for t, text in tab.moments))
        self.assertIn('游戏日志: 出招 2', tab.summary.toolTip())

    def test_tooltip_lists_same_moment(self):
        self.write_game()
        tab = self.tab
        tab.refresh(force=True)
        lane = self.lane('game')
        swap = next(e for e in lane.items if e['k'] == 'swap')
        self.assertIn('Hsin 延奏 → Suoming 变奏入场', tab.canvas._tooltip(lane, swap))
        stop = next(e for e in lane.items if e['k'] == 'stop')
        skill = next(e for e in lane.items if e['k'] == 'skill' and e['t'] == 6.0)
        self.assertIn('Suoming 大招 演出 2.00s', tab.canvas._tooltip(lane, stop))
        self.assertIn('(在演出里', tab.canvas._tooltip(lane, skill))

    def test_manual_match_result(self):
        from src.recorder.gamelog import GameLogError
        tab = self.tab
        tab._on_matched((self.run_path, GameLogError('没找到游戏日志')))
        self.assertIsNone(tab.run.game)
        self.assertTrue(tab.game_action.isEnabled())
        self.write_game()
        tab._on_matched((self.run_path, self.game_path))
        self.assertIsNotNone(tab.run.game)
        self.assertIn('game', [lane.kind for lane in tab.canvas.lanes])


if __name__ == '__main__':
    unittest.main()
