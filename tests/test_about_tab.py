import os
import sys
import types
import unittest
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication

from ok.ui.qt.about import AboutTab as about_module
from ok.ui.qt.about.AboutTab import AboutTab

QQ_URL = 'https://qm.qq.com/q/test'
OURS = [{'name': '队伍工坊', 'url': 'https://github.com/wk321425/coco-ww-char-code'}]


def make_config(card=True, **extra):
    config = {
        'gui_title': 'coco-ww',
        'version': 'v0.0.0',
        'links': {'default': {'github': 'https://github.com/wk321425/coco-ww', 'qq_group': QQ_URL}},
    }
    if card:
        config['qq_group_card'] = {'image': os.path.join(ROOT, 'icons', 'qq_group.png'), 'number': '1085969400'}
    config.update(extra)
    return config


class AboutTabTest(unittest.TestCase):
    """关于页: 「加入Q群」点开是群名片 (二维码 + 复制群号 + 打开加群页); 相关项目按 config 列。"""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_tab(self, config):
        # 不带 get_version_list 的替身: 不建「应用更新」那块
        tab = AboutTab(config, pyappify_module=types.SimpleNamespace())
        tab.resize(1200, 800)
        tab.show()
        self.addCleanup(tab.deleteLater)
        return tab

    def test_qq_button_toggles_group_card(self):
        tab = self.make_tab(make_config())
        button = tab.link_buttons['qq_group']
        self.assertEqual(button.text(), '加入Q群')
        with mock.patch.object(about_module, 'QDesktopServices') as desktop:
            button.click()
            popover = tab.qq_group_popover()
            self.assertTrue(popover.isVisible())
            desktop.openUrl.assert_not_called()
            self.assertFalse(popover.card_label.pixmap().isNull(), '二维码图要读得到')
            self.assertEqual(popover.card_label.width(), popover.CARD_WIDTH)
            button.click()
            self.assertFalse(popover.isVisible(), '再点一次收起')

    def test_copy_number_and_open_page(self):
        tab = self.make_tab(make_config())
        tab.link_buttons['qq_group'].click()
        popover = tab.qq_group_popover()
        popover.copy_button.click()
        self.assertEqual(QApplication.clipboard().text(), '1085969400')
        with mock.patch.object(about_module, 'QDesktopServices') as desktop:
            popover.open_button.click()
            self.assertEqual(desktop.openUrl.call_args[0][0].toString(), QQ_URL)
        self.assertFalse(popover.isVisible(), '打开加群页后收起')

    def test_without_card_opens_link_directly(self):
        tab = self.make_tab(make_config(card=False))
        with mock.patch.object(about_module, 'QDesktopServices') as desktop:
            tab.link_buttons['qq_group'].click()
            self.assertEqual(desktop.openUrl.call_args[0][0].toString(), QQ_URL)
        self.assertIsNone(tab._qq_group_popover)

    def test_other_projects_follow_config(self):
        self.assertEqual(AboutTab._other_projects(make_config(other_projects=OURS)), OURS)
        defaults = [p['url'] for p in AboutTab._other_projects(make_config())]
        self.assertIn('https://github.com/ok-oldking/ok-script', defaults, '没配就还是 ok-script 那一串')

    def test_desktop_shortcut_button(self):
        self.assertIsNone(self.make_tab(make_config()).shortcut_button, '没配 desktop_shortcut 就没有这个按钮')
        create = mock.Mock(return_value='C:/Users/me/Desktop/coco-ww.lnk')
        tab = self.make_tab(make_config(desktop_shortcut=create))
        self.assertEqual(tab.shortcut_button.text(), '创建桌面快捷方式')
        with mock.patch.object(about_module, 'show_toast') as toast:
            tab.shortcut_button.click()
            create.assert_called_once_with()
            self.assertEqual(toast.call_args.kwargs['tone'], 'success')
            create.side_effect = OSError('桌面目录不让写')
            tab.shortcut_button.click()
            self.assertEqual(toast.call_args.kwargs['tone'], 'danger')
            self.assertIn('桌面目录不让写', toast.call_args.args[1])

    def test_desktop_shortcut_by_module_name(self):
        tab = self.make_tab(make_config(desktop_shortcut=['os.path', 'normpath']))
        with mock.patch('os.path.normpath', return_value='made') as create, \
                mock.patch.object(about_module, 'show_toast'):
            self.assertEqual(tab.create_desktop_shortcut(), 'made')
            create.assert_called_once_with()


class AppConfigTest(unittest.TestCase):
    """coco-ww 自己的 config: GitHub 按钮指 coco-ww, 相关项目是我们的仓库 + 上游 OKWW, Q群二维码图在仓库里。"""

    def test_projects_and_qq_group(self):
        from config import config
        self.assertEqual(config['links']['default']['github'], 'https://github.com/wk321425/coco-ww')
        # 页面上真正列出来的 (按 GitHub 链接去重之后): OKWW 不能被去掉, ok-script 那一串一个都不出现
        urls = [p['url'] for p in AboutTab._other_projects(config)]
        self.assertIn('https://github.com/ok-oldking/ok-wuthering-waves', urls)
        others = [url for url in urls if url != 'https://github.com/ok-oldking/ok-wuthering-waves']
        self.assertTrue(others)
        self.assertTrue(all(url.startswith('https://github.com/wk321425/') for url in others), others)
        self.assertTrue(config['links']['default']['qq_group'].startswith('https://qm.qq.com/'))
        card = config['qq_group_card']
        self.assertTrue(os.path.isfile(os.path.join(ROOT, card['image'])), card['image'])
        self.assertTrue(card['number'].isdigit())

    def test_desktop_shortcut_function_exists(self):
        import importlib
        from config import config
        module_name, func_name = config['desktop_shortcut']
        self.assertTrue(callable(getattr(importlib.import_module(module_name), func_name)))


if __name__ == '__main__':
    unittest.main()
