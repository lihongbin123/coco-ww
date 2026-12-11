"""MCP 端口冲突时换下一个端口 (搬自 ok-script 1045127, 2026-11-25)。

Windows 上端口被别的程序占着、或落在系统保留的端口段里时, 绑定报的可能是 EACCES(13/10013),
不是 EADDRINUSE(10048)。原来只认后者, 前者直接抛出去, 界面刚出来程序就退出了。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 tests\\test_mcp_port_conflict.py
"""
import errno
import os
import sys
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ok.core.mcp_server import bind_mcp_socket  # noqa: E402


class TestBindMcpSocket(unittest.TestCase):
    def test_access_denied_tries_next_port(self):
        sock = Mock()
        denied = PermissionError(errno.EACCES, 'access denied')
        with patch('socket.create_server', side_effect=[denied, denied, sock]) as create:
            self.assertIs(bind_mcp_socket(8765), sock)
        self.assertEqual([call(('127.0.0.1', port)) for port in (8765, 8766, 8767)],
                         create.call_args_list)

    def test_address_in_use_still_tries_next_port(self):
        sock = Mock()
        in_use = OSError(errno.EADDRINUSE, 'address in use')
        with patch('socket.create_server', side_effect=[in_use, sock]) as create:
            self.assertIs(bind_mcp_socket(8765), sock)
        self.assertEqual(2, create.call_count)

    def test_other_errors_are_not_swallowed(self):
        error = OSError(errno.EADDRNOTAVAIL, 'address not available')
        with patch('socket.create_server', side_effect=error) as create:
            with self.assertRaises(OSError) as raised:
                bind_mcp_socket(8765)
        self.assertIs(error, raised.exception)
        self.assertEqual(1, create.call_count)

    def test_gives_up_after_last_port(self):
        denied = PermissionError(errno.EACCES, 'access denied')
        with patch('socket.create_server', side_effect=denied) as create:
            with self.assertRaises(OSError) as raised:
                bind_mcp_socket(65535)
        self.assertEqual(errno.EADDRINUSE, raised.exception.errno)
        self.assertEqual(1, create.call_count)


if __name__ == '__main__':
    unittest.main()
