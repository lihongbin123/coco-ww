import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src import desktop_shortcut


def make_install(base):
    """一个假的安装目录: 有打包的 python\\pythonw.exe 和 icons\\icon.ico, 没有 .git。"""
    root = Path(base) / "coco-ww"
    (root / "python").mkdir(parents=True)
    (root / "python" / "pythonw.exe").write_bytes(b"")
    (root / "icons").mkdir()
    (root / "icons" / "icon.ico").write_bytes(b"")
    (root / "configs").mkdir()
    return root


class LaunchSpecTest(unittest.TestCase):
    """快捷方式起打包的 pythonw.exe -X utf8 main.py, 在安装目录下跑, 图标是 icons/icon.ico。"""

    def test_bundled_python(self):
        with tempfile.TemporaryDirectory() as base:
            root = make_install(base)
            spec = desktop_shortcut.launch_spec(root)
            self.assertEqual(spec["target"], str(root / "python" / "pythonw.exe"))
            self.assertEqual(spec["arguments"], "-X utf8 main.py")
            self.assertEqual(spec["working_dir"], str(root))
            self.assertEqual(spec["icon"], str(root / "icons" / "icon.ico"))

    def test_source_checkout_uses_current_python(self):
        with tempfile.TemporaryDirectory() as base:
            spec = desktop_shortcut.launch_spec(base)
            self.assertEqual(Path(spec["target"]).parent, Path(sys.executable).parent)

    def test_launch_matches_bat(self):
        # 快捷方式和「启动 coco-ww.bat」起的是同一个程序、同样的参数
        bat = Path(ROOT, "启动 coco-ww.bat").read_text(encoding="utf-8", errors="replace")
        self.assertIn(r'python\pythonw.exe" ' + desktop_shortcut.ARGUMENTS, bat)

    def test_icon_has_small_sizes(self):
        from PIL import Image
        sizes = Image.open(Path(ROOT, "icons", "icon.ico")).info["sizes"]
        for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
            self.assertIn((size, size), sizes)


class FirstRunTest(unittest.TestCase):
    """第一次打开建一次, 记下来; 之后 (包括用户删了快捷方式) 不再建; 开发目录不建; 建不成下次再试。"""

    def setUp(self):
        if os.name != "nt":
            self.skipTest("只在 Windows 上建快捷方式")
        self.base = tempfile.TemporaryDirectory()
        self.addCleanup(self.base.cleanup)
        self.root = make_install(self.base.name)
        self.desktop = Path(self.base.name) / "Desktop"

    def fake_create(self, desktop=None, root=None):
        Path(desktop).mkdir(exist_ok=True)
        path = Path(desktop) / desktop_shortcut.FILE_NAME
        path.write_bytes(b"lnk")
        return path

    def test_created_once(self):
        create = mock.Mock(side_effect=self.fake_create)
        path = desktop_shortcut.ensure_on_first_run(self.root, self.desktop, create)
        self.assertEqual(path, self.desktop / "coco-ww.lnk")
        marker = json.loads((self.root / "configs" / "desktop_shortcut.json").read_text(encoding="utf-8"))
        self.assertEqual(marker["created"], str(path))
        path.unlink()  # 用户删了
        self.assertIsNone(desktop_shortcut.ensure_on_first_run(self.root, self.desktop, create))
        self.assertEqual(create.call_count, 1)
        self.assertFalse(path.exists(), "删了就不再建")

    def test_dev_checkout_skipped(self):
        (self.root / ".git").mkdir()
        create = mock.Mock(side_effect=self.fake_create)
        self.assertIsNone(desktop_shortcut.ensure_on_first_run(self.root, self.desktop, create))
        create.assert_not_called()

    def test_failure_retries_next_time(self):
        create = mock.Mock(side_effect=OSError("没权限"))
        self.assertIsNone(desktop_shortcut.ensure_on_first_run(self.root, self.desktop, create))
        self.assertFalse((self.root / "configs" / "desktop_shortcut.json").exists())
        create.side_effect = self.fake_create
        self.assertIsNotNone(desktop_shortcut.ensure_on_first_run(self.root, self.desktop, create))


@unittest.skipUnless(os.name == "nt", "只在 Windows 上建快捷方式")
class RealShortcutTest(unittest.TestCase):
    """真建一个 .lnk 读回来: 目标、参数、目录、图标都对, 勾着「以管理员身份运行」。"""

    def test_write_and_read_back(self):
        import pythoncom
        from win32com.shell import shell

        with tempfile.TemporaryDirectory() as base:
            # GitHub 的机器上临时目录是短写法 (C:\Users\RUNNER~1), 存进 .lnk 会被系统展开成长的, 先展开再比
            base = os.path.realpath(base)
            root = make_install(base)
            desktop = Path(base) / "Desktop"
            path = desktop_shortcut.create(desktop=desktop, root=root)
            self.assertEqual(path, desktop / "coco-ww.lnk")
            # 覆盖已有的也行 (关于页按钮再点一次)
            self.assertEqual(desktop_shortcut.create(desktop=desktop, root=root), path)

            link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                              shell.IID_IShellLink)
            link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(path))
            self.assertEqual(link.GetPath(shell.SLGP_RAWPATH)[0], str(root / "python" / "pythonw.exe"))
            self.assertEqual(link.GetArguments(), "-X utf8 main.py")
            self.assertEqual(link.GetWorkingDirectory(), str(root))
            self.assertEqual(link.GetIconLocation(), (str(root / "icons" / "icon.ico"), 0))
            flags = link.QueryInterface(shell.IID_IShellLinkDataList).GetFlags()
            self.assertTrue(flags & desktop_shortcut.SLDF_RUNAS_USER, hex(flags))


if __name__ == "__main__":
    unittest.main()
