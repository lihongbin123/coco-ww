"""pyproject.toml 和 requirements.txt 别各改各的。

requirements.txt 是锁版本的那份 (发布包运行环境照它装, 在线更新比它的哈希),
pyproject.toml 给从源码跑的人用, 里面的直接依赖要钉成和它一样的版本。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 tests\\test_pyproject.py
"""
import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(\[[^\]]*\])?==(\S+)$")


def norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def requirements_pins():
    pins = {}
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        m = PIN.match(line.strip())
        if m:
            pins[norm(m.group(1))] = m.group(3)
    return pins


class PyprojectTest(unittest.TestCase):
    def setUp(self):
        with open(ROOT / "pyproject.toml", "rb") as f:
            self.project = tomllib.load(f)["project"]

    def test_direct_deps_pinned_same_as_requirements(self):
        locked = requirements_pins()
        deps = self.project["dependencies"]
        self.assertTrue(deps)
        for dep in deps:
            with self.subTest(dep=dep):
                m = PIN.match(dep)
                self.assertIsNotNone(m, f"{dep} 要钉死版本 (name==x.y.z)")
                name = norm(m.group(1))
                self.assertIn(name, locked, f"{name} 不在 requirements.txt 里")
                self.assertEqual(m.group(3), locked[name], f"{name} 的版本和 requirements.txt 不一样")

    def test_vendored_packages_not_from_pypi(self):
        # ok/ 和 pyappify/ 在仓库里, 从 PyPI 装的话版本对不上
        names = {norm(PIN.match(d).group(1)) for d in self.project["dependencies"] if PIN.match(d)}
        self.assertNotIn("ok-script", names)
        self.assertNotIn("pyappify", names)

    def test_python_version(self):
        self.assertEqual(self.project["requires-python"], "==3.12.*")


if __name__ == "__main__":
    unittest.main()
