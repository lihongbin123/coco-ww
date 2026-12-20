"""OCR 繁转简(ok/task/task.py 的 fix_texts): 繁体界面时读到的字转成简体, 没装 opencc 用内置的 OpenCC 字表。
issue #13: 繁体客户端自动矩阵「打不开增幅回路」, 增幅回路页标题是「增幅迴路」, 只认简体的页面全认不出。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 -m unittest tests.test_ocr_auto_simplify
"""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ok.task.task import OCR  # noqa: E402
from ok.third_party.opencc_t2s import convert  # noqa: E402
from src.endgame.matrix_run import PAGE_BUFF, PAGE_RESULT, PAGE_TEAM, parse_page  # noqa: E402


class FakeTask:
    fix_texts = OCR.fix_texts
    _traditional_to_simplified = OCR._traditional_to_simplified

    def __init__(self, locale, auto_simplify=True):
        self.executor = SimpleNamespace(config={'ocr': {'auto_simplify': auto_simplify}},
                                        locale=SimpleNamespace(name=lambda: locale),
                                        ocr_po_translation=None, text_fix={})


def boxes(*names):
    return [SimpleNamespace(name=name) for name in names]


class ConvertTest(unittest.TestCase):

    def test_game_texts(self):
        # issue #13 截图上的字(繁体客户端增幅回路页)和矩阵其他页要认的字
        for traditional, simplified in [
            ('增幅迴路', '增幅回路'), ('確認', '确认'), ('已選擇', '已选择'),
            ('異常效應強化', '异常效应强化'), ('基礎傷害強化', '基础伤害强化'), ('諧度破壞強化', '谐度破坏强化'),
            ('第3輪 得分倍率', '第3轮 得分倍率'), ('隊伍得分 1234', '队伍得分 1234'), ('總積分56789', '总积分56789'),
            ('當前隊伍得分', '当前队伍得分'), ('終焉矩陣', '终焉矩阵'), ('奇點擴張', '奇点扩张'), ('共鳴者強化', '共鸣者强化'),
        ]:
            self.assertEqual(convert(traditional), simplified)

    def test_simplified_and_others_unchanged(self):
        for text in ['增幅回路', '险境强袭', '给予 著名', '+1157', 'R4 61%', '', 'Lv.90']:
            self.assertEqual(convert(text), text)

    def test_phrase_before_chars(self):
        self.assertEqual(convert('頭髮'), '头发')
        self.assertEqual(convert('乾燥'), '干燥')


class FixTextsTest(unittest.TestCase):

    def run_fix(self, locale, *names, auto_simplify=True):
        detected = boxes(*names)
        with mock.patch.dict(sys.modules, {'opencc': None}):  # 自带的 python 没有 opencc
            FakeTask(locale, auto_simplify).fix_texts(detected)
        return [box.name for box in detected]

    def test_traditional_locale_without_opencc(self):
        for locale in ('zh_TW', 'zh_HK', 'zh_MO'):
            self.assertEqual(self.run_fix(locale, ' 增幅迴路 ', '確認'), ['增幅回路', '确认'])

    def test_other_locales_untouched(self):
        self.assertEqual(self.run_fix('zh_CN', '增幅迴路'), ['增幅迴路'])
        self.assertEqual(self.run_fix('ja_JP', '確認'), ['確認'])
        self.assertEqual(self.run_fix('zh_TW', '增幅迴路', auto_simplify=False), ['增幅迴路'])

    def test_matrix_pages_after_fix(self):
        title = ''.join(self.run_fix('zh_TW', '增幅迴路'))
        self.assertEqual(parse_page(title).kind, PAGE_BUFF)
        title = ''.join(self.run_fix('zh_TW', '終焉矩陣', '奇點擴張'))
        self.assertEqual(parse_page(title, ''.join(self.run_fix('zh_TW', '前往'))).kind, PAGE_TEAM)
        self.assertEqual(parse_page(title, ''.join(self.run_fix('zh_TW', '返回', '下一隊伍'))).kind, PAGE_RESULT)


if __name__ == '__main__':
    unittest.main()
