import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from src.gui import HomeTab as home


class CoverRectTest(unittest.TestCase):
    def test_wide_image_is_cropped_left_and_right(self):
        self.assertEqual(home.cover_source_rect(2000, 1000, 1000, 1000), (500, 0, 1000, 1000))

    def test_tall_image_is_cropped_top_and_bottom(self):
        self.assertEqual(home.cover_source_rect(1000, 2000, 1000, 500), (0, 750, 1000, 500))

    def test_same_ratio_uses_whole_image(self):
        self.assertEqual(home.cover_source_rect(1920, 1080, 960, 540), (0, 0, 1920, 1080))

    def test_empty_sizes(self):
        self.assertEqual(home.cover_source_rect(0, 100, 100, 100), (0, 0, 0, 0))


class FadeTopTest(unittest.TestCase):
    def test_starts_above_the_cards(self):
        self.assertEqual(home.fade_top(800, 500, lead=64), 436)

    def test_keeps_at_least_the_bottom_quarter(self):
        self.assertEqual(home.fade_top(800, 790, lead=10), 600)

    def test_never_negative(self):
        self.assertEqual(home.fade_top(800, 20, lead=64), 0)


class Hsin: pass
class Suoming: pass
class Lily: pass


class TeamTest(unittest.TestCase):
    CHAR_INFO = {'char_hsin': {'cls': Hsin}, 'char_suoming': {'cls': Suoming}, 'char_lily': {'cls': Lily}}

    @staticmethod
    def task(*names):
        return SimpleNamespace(chars=[SimpleNamespace(char_name=n) if n else None for n in names])

    def test_team_from_tasks_keeps_slot_order(self):
        tasks = [SimpleNamespace(), self.task('char_lily', 'char_hsin', 'char_suoming')]
        self.assertEqual(home.team_from_tasks(tasks, self.CHAR_INFO), ['Lily', 'Hsin', 'Suoming'])

    def test_team_from_tasks_needs_three_known_members(self):
        tasks = [self.task('char_lily', None, 'char_hsin'), self.task('char_lily', 'char_x', 'char_hsin')]
        self.assertIsNone(home.team_from_tasks(tasks, self.CHAR_INFO))

    def test_team_from_last_run_reads_newest_start_event(self):
        with tempfile.TemporaryDirectory() as folder:
            def write(name, team):
                start = {'e': 'start', 'team': team}
                Path(folder, name).write_text(json.dumps(start) + '\n{"e":"in"}\n', encoding='utf-8')
            write('20261119_100000_A.jsonl', [{'i': 0, 'cls': 'Aemeath'}, {'i': 1, 'cls': 'Chisa'},
                                              {'i': 2, 'cls': 'Denia'}])
            write('20261120_030955_B.jsonl', [{'i': 2, 'cls': 'Lily'}, {'i': 0, 'cls': 'Hsin'},
                                              {'i': 1, 'cls': 'Suoming'}])
            Path(folder, '20261120_040000_C.jsonl').write_text('not json\n', encoding='utf-8')
            self.assertEqual(home.team_from_last_run(folder), ['Hsin', 'Suoming', 'Lily'])

    def test_team_from_last_run_without_runs(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(home.team_from_last_run(folder))


class CombatCardTest(unittest.TestCase):
    def test_chips(self):
        config = {'按 F 开始战斗': True, 'F 之后等待(秒)': 0.3, 'Auto Target': True, 'Use Liberation': True}
        self.assertEqual(home.combat_chips(config), ['按 F 开打 · 0.3 秒', '自动选敌'])
        config = {'按 F 开始战斗': True, 'F 之后等待(秒)': 'bad', 'Auto Target': False, 'Use Liberation': False}
        self.assertEqual(home.combat_chips(config), ['按 F 开打', '大世界不放大招'])

    def test_view_follows_switch_and_executor(self):
        # 开关开着但总开关没启动: 提醒去启动识别
        self.assertEqual(home.combat_view('start', True, False), ('等启动识别', 'warning'))
        # 开关关着: 不管总开关
        self.assertEqual(home.combat_view('start', False, False), ('已关闭', 'idle'))
        self.assertEqual(home.combat_view('pause', False, False), ('已关闭', 'idle'))
        self.assertEqual(home.combat_view('pause', True, False)[1], 'success')
        self.assertEqual(home.combat_view('pause', True, True), ('战斗中', 'accent'))
        # 右卡有任务在跑: 是它在打
        self.assertEqual(home.combat_view('pause', True, False, '刷4C'), ('交给刷4C', 'accent'))
        self.assertEqual(home.combat_view('pause', False, False, '自动深塔'), ('交给自动深塔', 'accent'))
        self.assertEqual(home.combat_view('cancel', True, False), ('正在启动游戏', 'accent'))
        self.assertEqual(home.combat_view('disabled', True, False)[1], 'warning')

    def test_hint(self):
        self.assertIn('开关', home.combat_hint('pause', False, True, 'F9'))
        self.assertEqual(home.combat_hint('start', True, True, 'F9'), '识别还没启动，点右上角「启动」或按 F9')
        self.assertEqual(home.combat_hint('start', True, True, ''), '识别还没启动，点右上角「启动」')
        self.assertIn('按 F', home.combat_hint('pause', True, True, 'F9'))
        self.assertEqual(home.combat_hint('pause', True, False, 'F9'), '进战斗自动打')
        self.assertEqual(home.combat_hint('pause', False, True, 'F9', '自动海墟'), '自动海墟自己会打，这里不用管')
        # 总开关没开时右卡的任务还没在打, 照常提示
        self.assertIn('启动', home.combat_hint('start', True, True, 'F9', '刷4C'))


class RunButtonTest(unittest.TestCase):
    def test_follows_run_bar_state(self):
        self.assertEqual(home.run_view('start', 'F9'), ('启动  F9', 'play', 'accent', True))
        self.assertEqual(home.run_view('pause', 'F9'), ('暂停  F9', 'pause', 'dark', True))
        self.assertEqual(home.run_view('cancel', 'F9'), ('取消启动', 'x', 'dark', True))
        self.assertEqual(home.run_view('disabled', 'F9')[3], False)

    def test_without_hotkey(self):
        self.assertEqual(home.run_view('start', '')[0], '启动')


class FarmCardTest(unittest.TestCase):
    KEYS = {'Weekly Challenge': ('Weekly Boss Name', 'Which Weekly Boss to Teleport')}

    def test_teleport_target(self):
        config = {'Teleport to Boss': 'Weekly Challenge', 'Weekly Boss Name': '达妮娅（虚妄诞生之种）',
                  'Boss Level': '80'}
        tr = {'Weekly Challenge': '战歌重奏'}.get
        self.assertEqual(home.farm_target(config, self.KEYS, tr), ('达妮娅（虚妄诞生之种）', '战歌重奏 · 80 级'))

    def test_no_teleport(self):
        self.assertEqual(home.farm_target({'Teleport to Boss': 'No'}, self.KEYS)[0], '不传送')

    def test_missing_boss_name(self):
        config = {'Teleport to Boss': 'Weekly Challenge', 'Boss Level': ''}
        self.assertEqual(home.farm_target(config, self.KEYS), ('还没选 Boss', 'Weekly Challenge'))

    def test_format_number(self):
        self.assertEqual(home.format_number(None), '—')
        self.assertEqual(home.format_number(9.6), '9.6')
        self.assertEqual(home.format_number(7.0), '7')
        self.assertEqual(home.format_number(3), '3')


def local_time(*parts):
    return time.mktime(tuple(parts) + (0,) * (6 - len(parts)) + (0, 0, -1))


class OnetimeCardTest(unittest.TestCase):
    def test_keys_match_endgame(self):
        from src.endgame.axis_catalog import MODE_MATRIX, MODE_TOWER, MODE_WASTES
        from src.endgame.last_runs import DONE_STATUS
        from src.endgame.planner import COPY_NONE, COPY_TO_2, COPY_TO_3, WASTES_ENDLESS
        self.assertEqual([page.key for page in home.ONETIME_PAGES], [home.FARM, MODE_TOWER, MODE_MATRIX, MODE_WASTES])
        self.assertEqual(set(DONE_STATUS), {MODE_TOWER, MODE_MATRIX, MODE_WASTES})
        self.assertEqual(set(home.TOWER_SCOPES), {COPY_NONE, COPY_TO_2, COPY_TO_3})
        self.assertEqual(home.WASTES_ENDLESS, WASTES_ENDLESS)

    def test_tower_target(self):
        self.assertEqual(home.tower_target(3), ('残响、回音第 4 层 + 深境之塔', '满印记的层跳过'))
        self.assertEqual(home.tower_target(0, full=True), ('三座塔 12 层', '满印记的层也打'))
        self.assertEqual(home.tower_target(2, ' 深境3, 残响4 '), ('只打 深境3, 残响4', '满印记的层跳过'))
        self.assertEqual(home.tower_target(3, rehearsal=True, full=True)[1], '只编队不开打')
        self.assertEqual(home.tower_target(3, auto=True)[1], '全自动分析(测试) · 满印记的层跳过')  # 打法是全自动分析
        self.assertEqual(home.tower_target(3, rehearsal=True, auto=True)[1], '只编队不开打')

    def test_matrix_target(self):
        # 自动打本页没勾「打稳态协议」: 任务改打奇点扩张, 这里也照它写
        self.assertEqual(home.matrix_target('稳态协议', False), ('奇点扩张', '打到疲劳用完'))
        self.assertEqual(home.matrix_target('稳态协议', True, 2), ('稳态协议', '最多打 2 队'))
        self.assertEqual(home.matrix_target(None, True, 'bad'), ('奇点扩张', '打到疲劳用完'))
        self.assertEqual(home.matrix_target('奇点扩张', True, 0, True)[1], '只编队不开打')
        self.assertEqual(home.matrix_target('奇点扩张', False, auto=True), ('奇点扩张', '全自动分析(测试) · 打到疲劳用完'))

    def test_wastes_target(self):
        self.assertEqual(home.wastes_target((9, 10, 11, 'endless')), ('9~11 层 + 无尽湍渊', '满分的层跳过'))
        self.assertEqual(home.wastes_target((1, 3, 4)), ('1、3~4 层', '满分的层跳过'))
        self.assertEqual(home.wastes_target(('endless',), skip_maxed=False), ('无尽湍渊', '满分的层也打'))
        self.assertEqual(home.wastes_target(()), ('还没勾要打的层', '满分的层跳过'))
        self.assertEqual(home.wastes_target((9,), auto=True), ('9 层', '全自动分析(测试) · 满分的层跳过'))

    def test_days_ago(self):
        now = local_time(2026, 12, 9, 10)
        self.assertEqual(home.days_ago(local_time(2026, 12, 9, 0, 5), now), '今天')
        self.assertEqual(home.days_ago(local_time(2026, 12, 8, 23), now), '昨天')
        self.assertEqual(home.days_ago(local_time(2026, 12, 4, 12), now), '5 天前')
        self.assertEqual(home.days_ago(None, now), '—')

    def test_endgame_stats(self):
        now = local_time(2026, 12, 9, 10)
        self.assertEqual(home.endgame_stats('tower'), (('—', '上次层数'), ('—', '上次打的')))
        record = {'done': 6, 'total': 6, 'time': local_time(2026, 12, 8, 20), 'rehearsal': False}
        self.assertEqual(home.endgame_stats('tower', record, now=now), (('6/6', '上次层数'), ('昨天', '上次打的')))
        # 矩阵打到疲劳用完, 没有总数, 只写打了几队
        record = {'done': 5, 'total': 7, 'time': now, 'rehearsal': True}
        self.assertEqual(home.endgame_stats('matrix', record, now=now), (('5', '上次队数'), ('今天', '上次只编队')))
        # 正在打: 已经打成几层 / 这次排了几层, 用了多久
        self.assertEqual(home.endgame_stats('wastes', record, live=(2, 8, 75)), (('2/8', '已打层数'), ('01:15', '已用')))
        self.assertEqual(home.endgame_stats('matrix', live=(3, 0, 5))[0], ('3', '已打队数'))


class HomeTabWidgetTest(unittest.TestCase):
    """离屏搭一遍整页: 没有游戏、没有执行器也不能报错。"""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_builds_and_refreshes_without_executor(self):
        from ok.util.config import Config
        with tempfile.TemporaryDirectory() as folder:
            old = Config.config_folder
            Config.config_folder = folder
            try:
                tab = home.HomeTab()
                tab.resize(1000, 720)
                tab.refresh()
                tab._rebuild_backdrop()
                self.assertIsNotNone(tab.blurred_backdrop())
                self.assertEqual(tab.icon, 'home')
                self.assertEqual(tab.nav_section, 'run')
                self.assertTrue(tab.startup_page)
                self.assertFalse(tab.add_after_default_tabs)
                self.assertEqual(tab.run_button.text(), '启动')
                tab.deleteLater()
            finally:
                Config.config_folder = old

    def test_onetime_tabs_follow_tasks(self):
        from ok.util.config import Config

        def task(name, **extra):
            return SimpleNamespace(name=name, config={}, info={}, enabled=False, paused=False, running=False, **extra)

        farm = task('刷4C声骸', TELEPORT_KEYS={})
        tower = task('自动深塔', results=[], planned=0)

        class Executor:
            current_task = None

            @staticmethod
            def get_task_by_class(cls):
                return {'FarmEchoTask': farm, 'TowerTask': tower}.get(cls.__name__)

            @staticmethod
            def waiting_for_task(_task):
                return None

        with tempfile.TemporaryDirectory() as folder:
            old = Config.config_folder
            Config.config_folder = folder
            try:
                tab = home.HomeTab()
                tab.executor = Executor()
                tab.refresh()
                # 没注册的任务 (矩阵、海墟) 不出页签
                shown = [key for key, button in tab.page_tabs.buttons.items() if not button.isHidden()]
                self.assertEqual(shown, ['farm', 'tower'])
                self.assertEqual(tab.onetime_button.text(), '开始刷')
                tab.page_tabs.buttons['tower'].click()
                self.assertEqual(tab.onetime_header.title.text(), '自动深塔')
                self.assertEqual(tab.onetime_button.text(), '开始深塔')
                self.assertEqual(tab.config.get(home.PAGE_KEY), 'tower')
                # 切回刷4C 后深塔开跑 (比如从自动打本页开的): 卡片切到深塔, 显示打到哪了
                tab.page_tabs.buttons['farm'].click()
                tower.enabled = tower.running = True
                tower.start_time = time.time() - 61
                tower.results = [('残响之塔 4 层', '', '成功', '')]
                tower.planned = 6
                tab.refresh()
                self.assertEqual(tab.page_tabs.current, 'tower')
                self.assertEqual(tab.onetime_button.text(), '停止')
                self.assertEqual(tab.stats[0][0].text(), '1/6')
                self.assertTrue(tab.live_strip.isVisibleTo(tab))
                self.assertIn('自动深塔 · 已用', tab.live_title.text())
                # 跑着的时候还能切去看别的页签, 不会被拽回去
                tab.page_tabs.buttons['farm'].click()
                tab.refresh()
                self.assertEqual(tab.page_tabs.current, 'farm')
                tab.deleteLater()
            finally:
                Config.config_folder = old

    def test_key_bar_switch_is_the_one_in_settings(self):
        from ok.util.config import Config
        from ok.util.GlobalConfig import GlobalConfig, create_basic_options
        from src.keybar import SHOW, add_settings
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(Config, 'config_folder', folder):
            combat = SimpleNamespace(name='自动战斗', config={}, info={}, enabled=False, paused=False, running=False)
            settings = mock.Mock()
            executor = SimpleNamespace(current_task=None, get_task_by_class=lambda cls: combat if cls.__name__ == 'AutoCombatTask' else None,
                                       waiting_for_task=lambda task: None)
            tab = home.HomeTab()
            tab.executor = executor
            tab.refresh()
            self.assertTrue(tab.key_bar_toggle.isHidden())
            basic = create_basic_options()
            add_settings(basic)
            executor.global_config = GlobalConfig([basic])
            config = executor.global_config.get_config(basic)
            tab.refresh()
            self.assertFalse(tab.key_bar_toggle.isHidden())
            self.assertFalse(tab.key_bar_toggle.on)
            with mock.patch.object(home.og, 'main_window', SimpleNamespace(setting_tab=settings, run_bar=None), create=True):
                tab.key_bar_toggle.click()
            self.assertTrue(config[SHOW])
            self.assertTrue(tab.key_bar_toggle.on)
            self.assertFalse(combat.enabled)  # 不碰自动战斗自己的开关
            settings.page().refresh_config.assert_called_once_with(SHOW)
            config[SHOW] = False  # 在设置页关的
            tab.refresh()
            self.assertFalse(tab.key_bar_toggle.on)
            tab.deleteLater()


if __name__ == '__main__':
    unittest.main()
