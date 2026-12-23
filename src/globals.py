import os.path

import cv2

from ok import Config, Logger, get_path_relative_to_exe, og

logger = Logger.get_logger(__name__)


class Globals:

    def __init__(self, exit_event):
        # 框架 sleep 的短等待默认按 15.6ms 取整, 程序一起来就把本进程的计时精度提到 1ms
        from src import timer_precision
        timer_precision.apply()
        self._yolo_model = None
        self.mini_map_arrow = None
        self.logged_in = False
        self._shortcut_checked = False
        self.key_bar = None

    def on_show_main_window(self, main_window):
        self.create_key_bar()
        # 第一次打开 (老用户是更新到这一版后第一次打开) 在桌面建 coco-ww 快捷方式, 窗口出来以后再建
        if self._shortcut_checked:
            return
        self._shortcut_checked = True
        from PySide6.QtCore import QTimer
        QTimer.singleShot(1500, self.create_desktop_shortcut_once)

    def create_key_bar(self):
        # 换语言会重建主窗口, 悬浮按键框是另一个窗口, 只建一次
        if self.key_bar is not None:
            return
        try:
            from PySide6.QtWidgets import QApplication
            from src.keybar.bar import KeyBar
            self.key_bar = KeyBar(og.executor.global_config.get_config('Basic Options'))
            QApplication.instance().aboutToQuit.connect(self.key_bar.dispose)
        except Exception as e:
            logger.error('悬浮按键框没建起来', e)

    def create_desktop_shortcut_once(self):
        from src import desktop_shortcut
        path = desktop_shortcut.ensure_on_first_run()
        window = getattr(og, 'main_window', None)
        if path is None or window is None:
            return
        try:
            from ok.ui.qt.kit.feedback import show_toast
            show_toast(window, "以后双击它就能启动, 也可以右键固定到任务栏。删了不会再自动建, 关于页能重新建。",
                       title="桌面上建好了 coco-ww 快捷方式", tone="success", duration=10000)
        except Exception as e:
            logger.error("desktop shortcut toast failed", e)

    @property
    def yolo_model(self):
        if self._yolo_model is None:
            weights = get_path_relative_to_exe(os.path.join("assets", "echo_model", "echo.onnx"))
            if og.config.get("ocr").get("params").get("use_openvino"):
                logger.info("yolo_model Using OpenVinoYolo8Detect")
                from src.OpenVinoYolo8Detect import OpenVinoYolo8Detect
                self._yolo_model = OpenVinoYolo8Detect(
                    weights=weights)
            else:
                logger.info("yolo_model Using OnnxYolo8Detect")
                from src.OnnxYolo8Detect import OnnxYolo8Detect
                self._yolo_model = OnnxYolo8Detect(
                    weights=weights)
        return self._yolo_model

    def yolo_detect(self, image, threshold=0.6, label=-1):
        return self.yolo_model.detect(image, threshold=threshold, label=label)


if __name__ == "__main__":
    glbs = Globals(exit_event=None)
