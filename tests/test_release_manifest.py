"""发版 Action 生成发版说明用的 tools/release_manifest.py: 说明第一行。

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


if __name__ == "__main__":
    unittest.main()
