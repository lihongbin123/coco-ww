"""桌面快捷方式「coco-ww」, 图标是 icons/icon.ico (协奏头像框, tools/make_launcher_icon.py 画的)。

部分用户反馈「启动 coco-ww.bat」的图标 (Windows 批处理那个齿轮) 不够好看。快捷方式没法直接放进包里:
.lnk 里存的是绝对路径, 每个人装的位置不一样, 只能在用户自己电脑上建。所以:
- 第一次打开程序时自动在桌面建一个, 只建一次 (记在 configs/desktop_shortcut.json), 用户删了不再建;
  git 开发目录不自动建 (和在线更新一样, 有 .git 的当开发目录);
- 关于页「创建桌面快捷方式」按钮随时重建, 已经有了就覆盖。

快捷方式直接起 python\\pythonw.exe -X utf8 main.py, 勾上「以管理员身份运行」(游戏是管理员权限, 跟 bat 一样要提权)。
不指向 bat: 指向 .bat 的快捷方式 Windows 不让固定到任务栏, 每次启动还会闪一下黑窗口。
"""

import json
import os
import sys
import time
from pathlib import Path

from ok.util.logger import Logger

logger = Logger.get_logger(__name__)

ROOT = Path(__file__).resolve().parents[1]
FILE_NAME = "coco-ww.lnk"
DESCRIPTION = "启动 coco-ww"
ARGUMENTS = "-X utf8 main.py"
MARKER_NAME = "desktop_shortcut.json"
SLDF_RUNAS_USER = 0x2000  # 快捷方式属性里的「以管理员身份运行」


def launch_spec(root=ROOT):
    """快捷方式要填的东西: 起哪个程序、带什么参数、在哪个目录、用哪个图标。"""
    root = Path(root)
    python = root / "python" / "pythonw.exe"
    if not python.is_file():
        # 从源码跑的开发环境没有打包的 python/: 用现在这个解释器旁边的 pythonw
        python = Path(sys.executable).with_name("pythonw.exe")
        if not python.is_file():
            python = Path(sys.executable)
    return {
        "target": str(python),
        "arguments": ARGUMENTS,
        "working_dir": str(root),
        "icon": str(root / "icons" / "icon.ico"),
        "description": DESCRIPTION,
    }


def desktop_dir():
    """当前用户的桌面 (挪到 OneDrive 或别的盘也找得到)。"""
    from win32com.shell import shell, shellcon
    return Path(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, None, 0))


def write_shortcut(path, spec):
    import pythoncom
    from win32com.shell import shell

    try:
        pythoncom.CoInitialize()
        initialized = True
    except pythoncom.com_error:
        initialized = False  # 这个线程已经按别的模式初始化过 COM, 直接用
    try:
        link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                          shell.IID_IShellLink)
        link.SetPath(spec["target"])
        link.SetArguments(spec["arguments"])
        link.SetWorkingDirectory(spec["working_dir"])
        link.SetIconLocation(spec["icon"], 0)
        link.SetDescription(spec["description"])
        data_list = link.QueryInterface(shell.IID_IShellLinkDataList)
        data_list.SetFlags(data_list.GetFlags() | SLDF_RUNAS_USER)
        link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(path), 0)
    finally:
        if initialized:
            pythoncom.CoUninitialize()


def create(desktop=None, root=ROOT):
    """在桌面建 (或覆盖) coco-ww 快捷方式, 返回它的路径; 建不成抛异常。关于页按钮调这个。"""
    folder = Path(desktop) if desktop else desktop_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / FILE_NAME
    write_shortcut(path, launch_spec(root))
    logger.info(f"desktop shortcut created: {path}")
    return path


def ensure_on_first_run(root=ROOT, desktop=None, create_shortcut=create):
    """第一次打开程序时建一次, 返回快捷方式路径; 已经建过 (或者用户后来删了)、开发目录、建不成都返回 None。"""
    root = Path(root)
    if os.name != "nt" or (root / ".git").exists():
        return None
    marker = root / "configs" / MARKER_NAME
    if marker.exists():
        return None
    try:
        path = create_shortcut(desktop=desktop, root=root)
    except Exception as e:  # 建不成不影响启动, 下次打开再试
        logger.error("create desktop shortcut failed", e)
        return None
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(json.dumps({"created": str(path), "time": time.strftime("%Y-%m-%d %H:%M:%S")},
                                     ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        logger.error("write desktop shortcut marker failed", e)
    return path
