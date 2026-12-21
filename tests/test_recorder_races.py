"""跑轴记录几处线程先后的毛病: 收上一局时别把下一局的画面收走; 手打录屏的开录线程别等自己这局的收尾,
这局打完了别再按开始录制(按了没人停)。"""
import os
import sys
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.recorder import screenrec  # noqa: E402
from src.recorder.recorder import Recorder, Run  # noqa: E402
from src.recorder.screenrec import ScreenRec  # noqa: E402

PLAN = {'tool': 'NVIDIA', 'mode': 'toggle', 'keys': 'alt+f9', 'folder': 'videos'}


class SinkHandoverTest(unittest.TestCase):
    def test_ending_a_run_keeps_the_next_runs_frames(self):
        """收尾正好碰上另一个线程开下一局: 收走的是这局的画面, 下一局的留着。"""
        recorder = Recorder(out_dir='unused')
        recorder._new_sink = lambda run: SimpleNamespace(run=run, ended=False, ring=None)
        first = Run(None, reads=False, logs=False, manual=True)
        second = Run(None, reads=False, logs=False, manual=True)
        recorder._begin(first, {})
        first_sink = recorder.sink
        # 手打收尾(manual.end)在锁外跑, 这时候别的线程开了下一局
        recorder.manual = SimpleNamespace(end=lambda run, t, reason: recorder._begin(second, {}))
        recorder.end_run('test')
        self.assertTrue(first_sink.ended)
        self.assertIs(recorder.run, second)
        self.assertIs(recorder.sink.run, second)
        self.assertFalse(recorder.sink.ended)


class ToggleStartTest(unittest.TestCase):
    def setUp(self):
        self.marks, self.pressed = [], []
        self.rec = ScreenRec(mute=lambda seconds: None, mark=lambda *args: self.marks.append(args[2:]),
                             busy=lambda: False)
        self.rec.press = lambda keys: self.pressed.append(keys) or time.perf_counter()
        self.gate = threading.Event()
        real = self.rec._press_start

        def delayed(current, previous=()):
            self.gate.wait(5)  # 开录线程晚一点才跑到: 测试先把这局收了
            real(current, previous)

        self.rec._press_start = delayed

    def start(self, recording=None, end_first=True):
        with patch.object(screenrec, 'game_foreground', return_value=True), \
                patch.object(screenrec, 'growing_video', return_value=recording), \
                patch.object(screenrec, 'watch_toggle', return_value='started'):
            run = object()
            self.rec.begin(run, dict(PLAN))
            current = self.rec.current
            if end_first:
                # 像 end(): 清掉 current, 这局的收尾登记进 jobs(它要等开录线程, 还没按完)
                self.rec.current = None
                self.rec.jobs.append(SimpleNamespace(pressed=threading.Event(), pressed_at=None,
                                                     handover=threading.Event()))
            self.gate.set()
            current['starter'].join(5)
            self.assertFalse(current['starter'].is_alive(), '开录线程在等自己这局的收尾')
            return current

    def test_ended_run_does_not_start_recording(self):
        current = self.start()
        self.assertEqual(self.pressed, [])
        self.assertIsNone(current['start'])

    def test_ended_run_still_takes_over_the_running_recording(self):
        """上一局交接过来还在录的那段照样认下, 这局收尾才会按停。"""
        current = self.start(recording='videos/rec.mp4')
        self.assertEqual(current['adopted'], 'videos/rec.mp4')
        self.assertEqual(self.pressed, [])

    def test_running_run_starts_recording(self):
        current = self.start(end_first=False)
        self.assertEqual(self.pressed, ['alt+f9'])
        self.assertIsNotNone(current['start'])
        self.assertTrue(current['seen'])

    def test_waits_for_the_previous_stop(self):
        previous = SimpleNamespace(pressed=threading.Event(), pressed_at=None, handover=threading.Event())
        self.rec.jobs.append(previous)
        threading.Timer(0.2, previous.pressed.set).start()
        began = time.monotonic()
        self.start(end_first=False)
        self.assertTrue(previous.handover.is_set())
        self.assertGreaterEqual(time.monotonic() - began, 0.15)
        self.assertEqual(self.pressed, ['alt+f9'])


if __name__ == '__main__':
    unittest.main()
