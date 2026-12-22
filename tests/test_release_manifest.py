"""发版 Action 生成发版说明用的 tools/release_manifest.py: 说明第一行、每条改动只留一句概括。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 tests\\test_release_manifest.py
"""
import importlib.util
import unittest
from pathlib import Path
from unittest import mock

_spec = importlib.util.spec_from_file_location(
    "release_manifest", Path(__file__).resolve().parent.parent / "tools" / "release_manifest.py")
release_manifest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_manifest)


class NotesHeadlineTest(unittest.TestCase):
    def headline(self, version, prev_tag, changes):
        with mock.patch.object(release_manifest, "change_lines", return_value=changes):
            return release_manifest.build_notes(version, prev_tag, "HEAD", "", False).splitlines()[0]

    def test_headline(self):
        # 大版本号变了写「大版本更新」; 否则只有一条改动拿它当标题, 别的写「小更新」
        self.assertEqual(self.headline("v2.0.0", "v1.0.11", ["新增自动打本", "修了 X"]), "大版本更新。")
        self.assertEqual(self.headline("v2.0.0", "v1.0.11", ["新增自动打本"]), "大版本更新。")
        self.assertEqual(self.headline("v1.0.12", "v1.0.11", ["修了 X"]), "修了 X。")
        self.assertEqual(self.headline("v1.0.12", "v1.0.11", ["修了 X", "修了 Y"]), "小更新。")
        self.assertEqual(self.headline("v1.0.1", "", []), "小更新。")


class ShortSubjectTest(unittest.TestCase):
    def test_short_subject(self):
        # 只留冒号前那句; 没有冒号的照旧; 时间、网址里的冒号不算; fix: 这种前缀去掉
        for subject, expected in (
                ("修战斗里认错人: 头像发灰, 会认成别人: 忌炎", "修战斗里认错人"),
                ("新增角色安娜：识别和内置打法", "新增角色安娜"),
                ("关于页加「加入Q群」", "关于页加「加入Q群」"),
                ("每天 04:00 刷新", "每天 04:00 刷新"),
                ("feat(recorder): 记录协奏: 每帧都记", "记录协奏"),
        ):
            self.assertEqual(release_manifest.short_subject(subject), expected)

    def test_change_lines(self):
        log = "v2.0.8\n修了 X: 细节\n修了 Y"
        with mock.patch.object(release_manifest, "git", return_value=log):
            self.assertEqual(release_manifest.change_lines("v2.0.7", "HEAD"), ["修了 X", "修了 Y"])


if __name__ == "__main__":
    unittest.main()
