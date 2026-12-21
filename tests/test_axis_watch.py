"""持宏者共用的 F 键监视(src/combat/AxisWatch.py): 只认鸣潮在前台时按的 F, 在别的窗口打字按 F 不重新武装启动轴。"""
import ctypes
import os
import sys
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.combat import AxisWatch  # noqa: E402

DOWN = 0x8000


class KeyStates:
    """假的 GetAsyncKeyState: 按顺序给出 F 的状态, 给完抛异常让监视线程退出。"""
    restype = None

    def __init__(self, states):
        self.states = list(states)
        self.done = threading.Event()

    def __call__(self, vk):
        if not self.states:
            self.done.set()
            raise RuntimeError('没有了')
        return self.states.pop(0)


class FWatchTest(unittest.TestCase):
    def watch(self, task, states=(0, DOWN, DOWN, 0)):
        keys = KeyStates(states)
        fake = SimpleNamespace(windll=SimpleNamespace(user32=SimpleNamespace(GetAsyncKeyState=keys)),
                               c_short=ctypes.c_short)
        with patch.object(AxisWatch, 'ctypes', fake), patch.object(AxisWatch, 'F_POLL_INTERVAL', 0.001):
            AxisWatch.start_f_watch(task)
            self.assertTrue(keys.done.wait(5))
        return task

    def test_f_in_game_rearms_the_opener(self):
        task = self.watch(SimpleNamespace(is_game_foreground=lambda: True))
        self.assertGreater(task._f_last_press, 0)
        self.assertEqual(task._f_pressed_at, task._f_last_press)

    def test_f_in_another_window_is_ignored(self):
        task = self.watch(SimpleNamespace(is_game_foreground=lambda: False))
        self.assertEqual(task._f_last_press, -1)
        self.assertFalse(hasattr(task, '_f_pressed_at'))

    def test_window_check_without_the_combat_task_helper(self):
        """打本任务没有 is_game_foreground: 看它绑的窗口; 连窗口都没有就照旧记。"""
        hidden = self.watch(SimpleNamespace(hwnd=SimpleNamespace(is_foreground=lambda: False)))
        self.assertEqual(hidden._f_last_press, -1)
        unknown = self.watch(SimpleNamespace())
        self.assertGreater(unknown._f_last_press, 0)


if __name__ == '__main__':
    unittest.main()
