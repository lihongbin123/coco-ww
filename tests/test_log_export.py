"""「导出日志」: 按问题挑日志、敏感内容打码、包能在跑轴复盘页打开、弹窗。"""
import json
import os
import sys
import tempfile
import time
import unittest
import zipfile
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tests'))

import cv2
import numpy as np
from PySide6.QtWidgets import QApplication, QWidget

from src import log_export as le
from src.recorder import media as m
from src.recorder.feedback import import_feedback
from src.recorder.runs import RunData
from test_recorder_frames import write_run

HOOK = 'https://example.com/hook/abcdef123456'
TOKEN = 'bot-token-987654'


def stamp(t):
    return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t)) + ',000'


class LogExportCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = temp.name
        self.out = os.path.join(self.root, 'out')
        self.now = time.time()
        for folder in ('logs/axis_runs', 'logs/mcp/connections', 'configs/custom_teams/Hsin__Suoming__Lily',
                       'screenshots/error', 'screenshots/tower', 'cache/endgame'):
            os.makedirs(os.path.join(self.root, folder))
        secret = {'Discord Webhook': HOOK, 'Telegram Bot Token': TOKEN, 'SMTP Port': 587}
        self.write('configs/Notification.json', json.dumps(secret))
        self.write('configs/FarmEchoTask.json', '{"Boss": 1}')
        self.write('logs/mcp/connections/1-8765.json', '{"token": "local"}')
        self.write('cache/endgame/last_runs.json', '{}')
        self.write('logs/update.log', 'update ok\n')
        self.write('logs/ok-script.log', ''.join([
            f'{stamp(self.now)} DEBUG MainThread Config:init self.config = {secret}\n',
            f'{stamp(self.now)} INFO MainThread ok:app path C:\\Users\\tester\\coco-ww\n',
            f'{stamp(self.now)} INFO TaskExecutor Task:特征码:123456789@(1,2)\n',
            f'{stamp(self.now)} ERROR TaskExecutor TaskExecutor:FarmEchoTask 3 stopped Traceback\n',
            '  File "x.py", line 1\n', 'ValueError: 找不到 Boss\n',
            f'{stamp(self.now)} ERROR TaskExecutor TaskExecutor:FarmEchoTask 4 stopped Traceback\n',
            'ValueError: 找不到 Boss\n',
            f'{stamp(self.now)} ERROR notify Notify:post {HOOK} failed\n']))
        self.write('logs/ok-script.2026-11-01.log', 'old\n', age=5 * 86400)
        self.image('screenshots/error/a.png')
        self.image('screenshots/tower/b.png')

    def write(self, rel, text, age=0):
        path = os.path.join(self.root, rel)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        os.utime(path, (self.now - age, self.now - age))
        return path

    def image(self, rel):
        # 全黑, 只有右下角特征码那块是白的
        frame = np.zeros((720, 1280, 3), np.uint8)
        frame[703:719, 1126:1274] = 255
        cv2.imwrite(os.path.join(self.root, rel), frame)

    def build(self, key, **kwargs):
        run = kwargs.pop('run', None)
        plan = le.ExportPlan(le.kind_by_key(key), kwargs.pop('days', 1), run, root=self.root,
                             runs_dir=os.path.join(self.root, 'logs', 'axis_runs'))
        redact = le.Redactor(os.path.join(self.root, 'configs', 'Notification.json'), users={'tester'})
        path = le.build_export(plan, self.out, redact=redact, **kwargs)
        self.assertEqual(os.listdir(self.out), [os.path.basename(path)], '不留 .part')
        with zipfile.ZipFile(path) as zf:
            self.assertIsNone(zf.testzip())
            return path, {name: zf.read(name) for name in zf.namelist()}


class ContentTest(LogExportCase):
    def test_each_kind_takes_its_own_files(self):
        _, farm = self.build('farm', note='第 3 只没捡')
        self.assertIn('日志/ok-script.log', farm)
        self.assertNotIn('日志/ok-script.2026-11-01.log', farm, '超过所选时间的不带')
        self.assertIn('设置/FarmEchoTask.json', farm)
        self.assertIn('截图/error/a.jpg', farm)
        self.assertNotIn('截图/tower/b.jpg', farm)
        self.assertNotIn('日志/update.log', farm)
        self.assertIn('第 3 只没捡', farm['反馈说明.txt'].decode())
        os.remove(os.path.join(self.out, os.listdir(self.out)[0]))

        _, endgame = self.build('endgame', days=7)
        self.assertIn('日志/ok-script.2026-11-01.log', endgame)
        self.assertIn('截图/tower/b.jpg', endgame)
        self.assertIn('设置/last_runs.json', endgame)
        os.remove(os.path.join(self.out, os.listdir(self.out)[0]))

        _, crash = self.build('crash')
        self.assertIn('日志/update.log', crash)
        os.remove(os.path.join(self.out, os.listdir(self.out)[0]))

        _, other = self.build('other')
        self.assertEqual(set(other), set(farm), '「其他」只带每种都有的那些')

    def test_nothing_private_goes_out(self):
        for kind in le.KINDS:
            with self.subTest(kind.key):
                path, files = self.build(kind.key)
                os.remove(path)
                everything = b'\n'.join(files.values()).decode('utf-8', errors='replace')
                for secret in (HOOK, TOKEN, 'tester', '123456789'):
                    self.assertNotIn(secret, everything)
                self.assertFalse([n for n in files if 'Notification' in n or 'mcp' in n or '8765' in n])
                self.assertIn("'SMTP Port': 587", everything, '别的设置照留')

    def test_errors_are_summed_up(self):
        _, files = self.build('farm')
        text = files['反馈说明.txt'].decode()
        self.assertIn('(共 2 次)', text)
        self.assertIn('ValueError: 找不到 Boss', text)

    def test_uid_corner_is_masked(self):
        _, files = self.build('farm')
        image = cv2.imdecode(np.frombuffer(files['截图/error/a.jpg'], np.uint8), cv2.IMREAD_GRAYSCALE)
        self.assertLess(image[704:717, 1130:1270].std(), 25, '白块要糊掉')

    def test_empty_folder_still_exports(self):
        with tempfile.TemporaryDirectory() as empty:
            plan = le.ExportPlan(le.kind_by_key('combat'), 1, None, root=empty,
                                 runs_dir=os.path.join(empty, 'logs', 'axis_runs'))
            path = le.build_export(plan, self.out)
            with zipfile.ZipFile(path) as zf:
                text = zf.read('反馈说明.txt').decode()
        self.assertIn('没找到日志文件', text)
        self.assertIn('跑轴记录: 没有', text)


class RunTest(LogExportCase):
    def setUp(self):
        super().setUp()
        self.runs = os.path.join(self.root, 'logs', 'axis_runs')
        write_run(self.runs, m.QUALITY_HIGH)

    def test_pack_opens_in_review_page(self):
        run = le.recent_runs(self.runs)[0]
        path, files = self.build('combat', run=run, note='大招没放')
        opened = import_feedback(path, os.path.join(self.root, 'review'))
        data = RunData(opened)
        self.assertEqual(data.feedback['note'], '大招没放')
        index = m.MediaIndex(opened)
        self.assertEqual(len(index.frames), 3)
        for entry in index.frames:
            frame = cv2.imdecode(np.frombuffer(index.read(entry), np.uint8), cv2.IMREAD_COLOR)
            self.assertEqual(frame.shape, (720, 1280, 3))
        self.assertEqual(sum(len(v) for v in index.crops.values()), 1, '读屏小块照带')

    def test_without_frames(self):
        run = le.recent_runs(self.runs)[0]
        _, files = self.build('combat', run=run, with_frames=False)
        self.assertIn('axis_runs/' + run.name, files)
        self.assertFalse([n for n in files if n.endswith('.media')])

    def test_running_one_is_not_offered(self):
        run = le.recent_runs(self.runs)[0]
        with mock.patch.object(le, 'recording_path', return_value=run.path):
            self.assertEqual(le.recent_runs(self.runs), [])


class DialogTest(LogExportCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def dialog(self, runs):
        from src.gui.LogExport import LogExportDialog
        window = QWidget()
        window.resize(1200, 800)
        window.show()
        self.addCleanup(window.deleteLater)
        dialog = LogExportDialog(window, runs=runs, root=self.root)
        dialog.open()
        return dialog

    def test_run_row_follows_kind(self):
        runs = os.path.join(self.root, 'logs', 'axis_runs')
        write_run(runs, m.QUALITY_HIGH)
        dialog = self.dialog(le.recent_runs(runs))
        self.assertTrue(dialog.run_combo.isVisible())
        self.assertTrue(dialog.frames_check.isVisible())
        self.assertIsNotNone(dialog.plan().run)
        dialog.cards['farm'].clicked.emit()
        self.assertFalse(dialog.run_combo.isVisible())
        self.assertIsNone(dialog.plan().run)
        self.assertEqual([k for k, c in dialog.cards.items() if c.is_selected()], ['farm'])

    def test_no_runs_shows_hint(self):
        dialog = self.dialog([])
        self.assertTrue(dialog.no_run_label.isVisible())
        self.assertIsNone(dialog.plan().run)

    def test_connection_popover_opens_same_dialog(self):
        from types import SimpleNamespace
        from ok import og
        from ok.ui.qt.shell.connection import ConnectionPopover
        from config import config
        window = QWidget()
        window.resize(1200, 800)
        window.show()
        self.addCleanup(window.deleteLater)
        popover = ConnectionPopover(window)
        popover.popup(window)
        opened = []
        with mock.patch.object(og, 'config', config, create=True), \
                mock.patch('src.gui.LogExport.LogExportDialog') as dialog:
            dialog.side_effect = lambda button: opened.append((button, popover.isVisible())) or SimpleNamespace(
                exec=lambda: False, deleteLater=lambda: None)
            popover.export_button.click()
        self.assertEqual(opened, [(popover.export_button, False)], '先收起连接弹窗, 再开导出弹窗')

    def test_job_reports_back(self):
        from ok.ui.qt.kit.buttons import Button
        from src.gui import LogExport
        window = QWidget()
        self.addCleanup(window.deleteLater)
        button = Button('导出日志', parent=window)
        plan = le.ExportPlan(le.kind_by_key('farm'), 1, None, root=self.root)
        with mock.patch.object(LogExport, 'show_toast') as toast, \
                mock.patch('ok.util.explorer.reveal_in_explorer') as reveal:
            job = LogExport.LogExportJob(button, self.out)
            job.start(plan, '', True)
            self.assertFalse(button.isEnabled())
            deadline = time.time() + 20
            while not toast.called and time.time() < deadline:
                self.app.processEvents()
                time.sleep(0.01)
        self.assertEqual(toast.call_args.kwargs['tone'], 'success')
        reveal.assert_called_once()
        self.assertTrue(button.isEnabled())
        self.assertEqual(button.text(), '导出日志')


if __name__ == '__main__':
    unittest.main()
