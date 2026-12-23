"""日志页和连接弹窗的「导出日志」: 按遇到的问题挑好要带的东西, 打成一个能直接发给别人的 zip。不依赖 Qt。

每种问题都带: 运行日志、设置、最近的截图、环境信息和最近的报错; 战斗类再带一局跑轴记录(在跑轴复盘页点
「打开反馈包」能直接看), 打本类带各个本的截图和上次成绩, 报错类带更新日志和卡死时的线程堆栈。

包是要发出去的, 所以:
- 通知设置(webhook、机器人令牌、邮箱密码)不带; 启动日志里会原样打印这份设置, 按字段名和实际值两头打码
- 电脑用户名、截图和整局画面里的特征码打码
- logs/mcp(本机接口的令牌)和游戏客户端日志(登录 token)不碰
"""
import datetime
import json
import os
import platform
import re
import tempfile
import time
import zipfile
from collections import namedtuple

import cv2
import numpy as np

from ok import Logger
from ok.util.blur import BLUR_ALGORITHM, apply_blur_areas
from src.recorder.feedback import BUSY_PAUSE, LOG_NAME, LOG_STAMP, SUMMARY_NAME, _ok_version, _plugin_version, \
    log_excerpt
from src.recorder.gamelog import game_log_path
from src.recorder.media import JPEG_QUALITY, media_paths
from src.recorder.runs import FEEDBACK_INFO, RunData, detail_lines, headline, list_runs
from src.recorder.screenrec import video_info_path

logger = Logger.get_logger(__name__)

# run: 带一局跑轴记录; shots: 除了 screenshots 根目录和 error, 还带哪几个子文件夹; endgame: 上次打本成绩;
# crash: 更新日志和线程堆栈
Kind = namedtuple('Kind', 'key title hint run shots endgame crash')
ENDGAME_SHOTS = ('tower', 'matrix', 'wastes')
KINDS = (
    Kind('combat', '自动战斗', '出招乱、大招没放、卡住不动', True, (), False, False),
    Kind('farm', '刷 4C 声骸', '传送不对、找不到 Boss、没捡声骸', False, (), False, False),
    Kind('endgame', '自动打本', '深塔、矩阵、海墟停下或认错', False, ENDGAME_SHOTS, True, False),
    Kind('connect', '连不上游戏', '截图黑屏、按键没反应', False, (), False, False),
    Kind('crash', '报错、闪退', '弹报错、卡死、更新失败', False, (), False, True),
    Kind('other', '其他', '不在上面这几种里', False, (), False, False),
)
DAYS = ((1, '最近 1 天'), (3, '最近 3 天'), (7, '最近 7 天'))
RUN_CHOICES = 10

LOG_FILE_RE = re.compile(r'^ok-script(\.\d{4}-\d{2}-\d{2})?\.log$')
CRASH_LOGS = ('update.log', 'thread_dumps.txt', 'shutdown_thread_dumps.txt')
# 单份日志最多带末尾这么多; 截图只带最近这么多张
LOG_MAX_BYTES = 40 << 20
SHOT_MAX = 40
SHOT_SUFFIXES = ('.png', '.jpg', '.jpeg')
SHOT_JPEG_QUALITY = 95
# 估包大小用: 文字压缩后、截图转成 jpg 后大约剩多少
TEXT_RATIO = 0.1
SHOT_RATIO = 0.35
ERROR_MAX = 15
ERROR_TEXT_MAX = 300

# 通知设置和界面状态不带
SKIP_CONFIGS = {'Notification.json', 'main_window.json', 'log_window.json', 'tasks_page.json'}
SECRET_FIELD = re.compile(
    r'''(?P<key>(?P<q>['"])[^'"\n]*?(?:webhook(?: url)?|token|password|secret|chat id|app id|channel id|username|'''
    r'''default sender|default recipient|nickname|smtp host)(?P=q)\s*:\s*)(?P<v>['"])(?:\\.|(?!(?P=v)).)*(?P=v)''',
    re.IGNORECASE)
# 太短的值(比如昵称只有两个字)到处替换会误伤, 只按字段名打码
SECRET_VALUE_MIN = 6
# 读屏的日志偶尔会把右下角的特征码一起读进来
GAME_UID = re.compile(r'((?:特征码|\bUID)\D{0,4})\d{6,}', re.IGNORECASE)
MASK = '***'


def kind_by_key(key):
    return next(kind for kind in KINDS if kind.key == key)


class Redactor:
    """文字里的通知密钥、特征码和电脑用户名打码。"""

    def __init__(self, notification_path=None, users=None):
        secrets = []
        try:
            with open(notification_path, encoding='utf-8') as f:
                secrets = [v for v in json.load(f).values() if isinstance(v, str) and len(v) >= SECRET_VALUE_MIN]
        except (OSError, TypeError, ValueError, AttributeError):
            pass
        # 日志里可能是 repr / JSON 转义过的写法
        forms = {form for v in secrets for form in (v, repr(v)[1:-1], json.dumps(v)[1:-1])}
        self._secrets = re.compile('|'.join(re.escape(v) for v in sorted(forms, key=len, reverse=True))) \
            if forms else None
        if users is None:
            users = {os.path.basename(os.path.expanduser('~')), os.environ.get('USERNAME') or ''}
        users = sorted((u for u in users if u), key=len, reverse=True)
        self._users = re.compile(r'([\\/]Users[\\/]+)(?:' + '|'.join(re.escape(u) for u in users) + r')(?![^\\/"\'\s])',
                                 re.IGNORECASE) if users else None

    def __call__(self, text):
        text = SECRET_FIELD.sub(lambda m: f"{m['key']}{m['v']}{MASK}{m['v']}", text)
        text = GAME_UID.sub(lambda m: m[1] + MASK, text)
        if self._secrets is not None:
            text = self._secrets.sub(MASK, text)
        if self._users is not None:
            text = self._users.sub(lambda m: m[1] + MASK, text)
        return text


def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _files(folder):
    try:
        return [e.path for e in os.scandir(folder) if e.is_file()]
    except OSError:
        return []


def _stamp(t):
    return datetime.datetime.fromtimestamp(t).strftime('%Y-%m-%d %H:%M:%S')


def recording_path():
    """跑轴记录器正在写的那一局; 没在录返回 None。"""
    try:
        from src.recorder.AxisRecorder import current_recorder
        run = getattr(current_recorder(), 'run', None)
        return run.path if run is not None else None
    except Exception:
        return None


def runs_folder():
    try:
        from src.recorder.AxisRecorder import current_recorder
        folder = getattr(current_recorder(), 'out_dir', None)
        if folder:
            return folder
    except Exception:
        pass
    return None


def recent_runs(folder, limit=RUN_CHOICES):
    """最近打完的几局, 新的在前; 正在录的那局不算。"""
    busy = recording_path()
    busy = os.path.normcase(os.path.abspath(busy)) if busy else None
    return [run for run in list_runs(folder)
            if os.path.normcase(os.path.abspath(run.path)) != busy][:limit]


def run_label(run):
    from src.endgame.characters import zh_name
    team = ' / '.join(zh_name(name) for name in run.team)
    name = run.name
    return f'{name[4:6]}-{name[6:8]} {name[9:11]}:{name[11:13]}  {team}  {run.duration:.0f} 秒'


class ExportPlan:
    """选好问题、时间、哪一局以后要带的文件; 对话框拿它报大小, build_export 照它打包。"""

    def __init__(self, kind, days=1, run=None, root=None, runs_dir=None, now=None):
        self.kind = kind
        self.days = days
        self.root = os.path.abspath(root or os.getcwd())
        self.logs_dir = os.path.join(self.root, 'logs')
        self.runs_dir = runs_dir or runs_folder() or os.path.join(self.logs_dir, 'axis_runs')
        self.now = time.time() if now is None else now
        cutoff = self.now - days * 86400

        # 当天的 ok-script.log 总是带, 按日期改过名的看最后写入时间
        self.logs = sorted((p for p in _files(self.logs_dir) if LOG_FILE_RE.match(os.path.basename(p))
                            and (os.path.basename(p) == 'ok-script.log' or _mtime(p) >= cutoff)), key=_mtime)
        self.crash_logs = [p for p in (os.path.join(self.logs_dir, name) for name in CRASH_LOGS)
                           if os.path.isfile(p)] if kind.crash else []

        shots_dir = os.path.join(self.root, 'screenshots')
        shots = [p for sub in ('', 'error', *kind.shots) for p in _files(os.path.join(shots_dir, sub))
                 if p.lower().endswith(SHOT_SUFFIXES) and _mtime(p) >= cutoff]
        shots.sort(key=_mtime, reverse=True)
        self.shots, self.shots_left = shots[:SHOT_MAX], max(0, len(shots) - SHOT_MAX)

        self.configs = sorted(p for p in _files(os.path.join(self.root, 'configs'))
                              if p.endswith('.json') and os.path.basename(p) not in SKIP_CONFIGS)
        last_runs = os.path.join(self.root, 'cache', 'endgame', 'last_runs.json')
        self.endgame = [last_runs] if kind.endgame and os.path.isfile(last_runs) else []

        self.run = run if kind.run else None
        self.frames_bytes = _size(media_paths(run.path)[0]) if self.run else 0
        self.team_code = self._team_code() if self.run else []

    def _team_code(self):
        """这局用的队伍代码; 走内置代码的局没有。"""
        team_dir = self.run.header.get('team_dir')
        if not team_dir or os.path.basename(team_dir) != team_dir:
            return []
        return sorted(p for p in _files(os.path.join(self.root, 'configs', 'custom_teams', team_dir))
                      if p.endswith(('.py', '.json')))

    def total_bytes(self, with_frames=True):
        """包大约多大。"""
        text = sum(min(_size(p), LOG_MAX_BYTES) for p in self.logs + self.crash_logs)
        text += sum(_size(p) for p in self.configs + self.endgame + self.team_code)
        total = sum(_size(p) for p in self.shots) * SHOT_RATIO
        if self.run:
            text += _size(self.run.path) + _size(game_log_path(self.run.path))
            total += self.frames_bytes if with_frames else 0
        return total + text * TEXT_RATIO


# ---------- 环境和报错 ----------

def _try(read, default='?'):
    try:
        value = read()
    except Exception:
        return default
    return default if value in (None, '') else value


def environment_lines():
    """版本、系统、管理员、连的哪个窗口、截图和按键方式; 拿不到的写 ?。"""
    from ok import og
    from ok.util.process import is_admin

    def device():
        info = og.device_manager.get_preferred_device()
        state = '已连接' if info.get('connected') else '没连上'
        return f"{state} · {info.get('resolution') or '分辨率 ?'} · {info.get('exe') or info.get('address') or '?'}"

    admin = '是' if is_admin() else '不是(游戏是管理员身份时按键会没反应)'
    return [
        f"coco-ww {_ok_version() or '?'} · {platform.platform()}",
        f'管理员身份: {admin}',
        f'安装位置: {os.getcwd()}',
        f'游戏窗口: {_try(device)}',
        f"截图方式: {_try(lambda: og.device_manager.get_preferred_capture())} · "
        f"正在用 {_try(lambda: type(og.device_manager.capture_method).__name__)}",
        f"按键方式: {_try(lambda: og.device_manager.config.get('interaction'))}",
        f"正在跑: {_try(lambda: type(og.executor.current_task).__name__ if og.executor.current_task else '没有任务')}",
    ]


def _read_lines(path, max_bytes=LOG_MAX_BYTES):
    """一行行读, 太大的只读末尾。"""
    try:
        with open(path, 'rb') as f:
            size = f.seek(0, os.SEEK_END)
            f.seek(max(0, size - max_bytes))
            if size > max_bytes:
                f.readline()  # 从半行开始的那行不要
            for line in f:
                yield line.decode('utf-8', errors='replace')
    except OSError as e:
        logger.warning(f'log export: read {path} failed: {e}')


class ErrorDigest:
    """边写日志边收 ERROR/CRITICAL: 只差数字的算同一条, 记次数和最后一次的时刻。"""

    def __init__(self):
        self.found = {}
        self._current = None

    def feed(self, line):
        if not LOG_STAMP.match(line):
            text = line.strip()
            if self._current is not None and text:
                self._current['last_line'] = text  # 堆栈的最后一行是异常本身
            return
        self._current = None
        level = line[24:].split(' ', 1)[0]
        if level not in ('ERROR', 'CRITICAL'):
            return
        text = line[24 + len(level):].strip()
        key = re.sub(r'\d+', '#', text)
        self._current = self.found.setdefault(key, {'count': 0})
        self._current.update(count=self._current['count'] + 1, time=line[:19], text=text, last_line='')

    def lines(self):
        latest = sorted(self.found.values(), key=lambda e: e['time'], reverse=True)[:ERROR_MAX]
        result = []
        for error in latest:
            times = f" (共 {error['count']} 次)" if error['count'] > 1 else ''
            result.append(f"{error['time']}{times} {error['text'][:ERROR_TEXT_MAX]}")
            if error['last_line']:
                result.append(f"    {error['last_line'][:ERROR_TEXT_MAX]}")
        return result


# ---------- 打包 ----------

def _masked_image(data, blur_area, quality):
    """图片字节 -> 特征码打了码的 jpg 字节; 解不开返回 None。"""
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return None
    ok, jpg = cv2.imencode('.jpg', apply_blur_areas(image, blur_area, BLUR_ALGORITHM),
                           [cv2.IMWRITE_JPEG_QUALITY, quality])
    return jpg.tobytes() if ok else None


def _write_media(zf, run_path, blur_area, pause):
    """整局画面逐帧打码后写进包, 索引的偏移按新文件重算。返回写了几帧。"""
    media_path, index_path = media_paths(run_path)
    size, offset, frames, index = _size(media_path), 0, 0, []
    with open(index_path, encoding='utf-8') as f:
        lines = f.readlines()
    entry_info = zipfile.ZipInfo('axis_runs/' + os.path.basename(media_path), time.localtime(_mtime(media_path))[:6])
    with open(media_path, 'rb') as src, zf.open(entry_info, 'w', force_zip64=True) as out:
        for line in lines:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if 'o' in entry:
                if entry['o'] + entry.get('n', 0) > size:
                    continue  # 没写完就断了
                src.seek(entry['o'])
                data = src.read(entry['n'])
                if entry.get('f'):
                    data = _masked_image(data, blur_area, JPEG_QUALITY)
                    if data is None:
                        continue
                    frames += 1
                entry['o'], entry['n'] = offset, len(data)
                out.write(data)
                offset += len(data)
                pause()
            index.append(json.dumps(entry, ensure_ascii=False, separators=(',', ':')) + '\n')
    zf.writestr('axis_runs/' + os.path.basename(index_path), ''.join(index))
    return frames


def _default_blur_area():
    try:
        from ok import og
        area = (og.config or {}).get('blur_area')
        if area is not None:
            return area
    except Exception:
        pass
    from config import blur_area
    return blur_area


def export_name(plan):
    stamp = datetime.datetime.fromtimestamp(plan.now).strftime('%Y%m%d_%H%M%S')
    return f"coco-ww日志_{re.sub(r'[^0-9A-Za-z一-鿿]+', '', plan.kind.title)}_{stamp}.zip"


def build_export(plan, dest_dir, note='', with_frames=True, blur_area=None, redact=None):
    """照 plan 打包到 dest_dir, 返回 zip 路径。正在录一局时每写一块歇一下, 免得跟轴抢。"""
    redact = redact or Redactor(os.path.join(plan.root, 'configs', 'Notification.json'))
    blur_area = blur_area or _default_blur_area()
    errors = ErrorDigest()
    listing, skipped = [], []

    def pause():
        if recording_path() is not None:
            time.sleep(BUSY_PAUSE)

    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, export_name(plan))
    part = path + '.part'
    try:
        with zipfile.ZipFile(part, 'w', zipfile.ZIP_DEFLATED) as zf, tempfile.TemporaryDirectory() as temp:
            def add_text(src, arcname, digest=None, copy_to=None):
                info = zipfile.ZipInfo(arcname, time.localtime(max(_mtime(src), 315619200))[:6])
                info.compress_type = zipfile.ZIP_DEFLATED
                copy = open(copy_to, 'w', encoding='utf-8', newline='') if copy_to else None
                try:
                    with zf.open(info, 'w', force_zip64=True) as out:
                        for i, line in enumerate(_read_lines(src)):
                            line = redact(line)
                            if digest is not None:
                                digest.feed(line)
                            out.write(line.encode('utf-8'))
                            if copy is not None:
                                copy.write(line)
                            if i % 2000 == 0:
                                pause()
                finally:
                    if copy is not None:
                        copy.close()

            for src in plan.logs:
                name = os.path.basename(src)
                add_text(src, f'日志/{name}', errors, os.path.join(temp, name) if plan.run else None)
            for src in plan.crash_logs:
                add_text(src, f'日志/{os.path.basename(src)}')
            names = [os.path.basename(p) for p in plan.logs + plan.crash_logs]
            listing.append('日志/  ' + (', '.join(names) if names else '没找到日志文件'))

            run = None
            if plan.run:
                run = RunData(plan.run.path)
                listing += _add_run(zf, plan, run, with_frames, blur_area, add_text, pause, temp)
            elif plan.kind.run:
                skipped.append('跑轴记录: 没有(「跑轴记录」没开, 或者还没打过)')

            shots_dir = os.path.join(plan.root, 'screenshots')
            count = 0
            for src in plan.shots:
                try:
                    with open(src, 'rb') as f:
                        data = _masked_image(f.read(), blur_area, SHOT_JPEG_QUALITY)
                except OSError:
                    data = None
                if data is None:
                    continue
                rel = os.path.splitext(os.path.relpath(src, shots_dir))[0].replace('\\', '/')
                info = zipfile.ZipInfo(f'截图/{rel}.jpg', time.localtime(_mtime(src))[:6])
                zf.writestr(info, data)  # jpg 已经压过, 不再压
                count += 1
                pause()
            if count:
                left = f', 更早的 {plan.shots_left} 张没带' if plan.shots_left else ''
                listing.append(f'截图/  {count} 张{left}')
            else:
                skipped.append(f'截图: 最近 {plan.days} 天没有')

            for src in plan.configs + plan.endgame:
                add_text(src, f'设置/{os.path.basename(src)}')
            listing.append(f'设置/  {len(plan.configs) + len(plan.endgame)} 个(不含通知设置)')

            info = {'note': note or '', 'kind': plan.kind.key, 'days': plan.days, 'packed': _stamp(plan.now),
                    'coco_ww': _ok_version(), 'plugin_packed': _plugin_version(), 'os': platform.platform()}
            if run is not None:
                info['run'] = plan.run.name
            zf.writestr(FEEDBACK_INFO, json.dumps(info, ensure_ascii=False, indent=1))
            zf.writestr(SUMMARY_NAME, redact(_summary(plan, note, run, errors.lines(), listing, skipped)))
        os.replace(part, path)
    except BaseException:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    logger.info(f'log export: {plan.kind.key} -> {os.path.basename(path)} {_size(path)} bytes')
    return path


def _add_run(zf, plan, run, with_frames, blur_area, add_text, pause, temp):
    """一局跑轴记录, 摆法跟「打包反馈」一样, 复盘页「打开反馈包」能直接开。"""
    path = plan.run.path
    lines = [f'axis_runs/{plan.run.name}  这一局的按键、读屏、在场记录']
    for src in (path, game_log_path(path), video_info_path(path)):
        if os.path.isfile(src):
            add_text(src, 'axis_runs/' + os.path.basename(src))
    if plan.frames_bytes and with_frames:
        frames = _write_media(zf, path, blur_area, pause)
        lines.append(f'axis_runs/{os.path.basename(media_paths(path)[0])}  整局画面 {frames} 帧')
    wall0 = float(run.header.get('wall') or _mtime(path) - run.duration)
    # 从打过码的那份里截
    excerpt = log_excerpt(os.path.join(temp, 'ok-script.log'), wall0, wall0 + run.duration)
    if excerpt:
        zf.writestr(LOG_NAME, ''.join(excerpt))
        lines.append(f'{LOG_NAME}  这一局前后的日志')
    for src in plan.team_code:
        add_text(src, f'队伍代码/{os.path.basename(os.path.dirname(src))}/{os.path.basename(src)}')
    if plan.team_code:
        lines.append(f"队伍代码/{plan.run.header.get('team_dir')}/  现在的队伍代码(打完这局又改过的话对不上)")
    return lines


def _summary(plan, note, run, errors, listing, skipped):
    lines = [
        f'coco-ww 日志 · {plan.kind.title} · 导出于 {_stamp(plan.now)}',
        '',
        '【怎么回事】',
        (note or '').strip() or '(没填)',
        '',
        '【环境】',
        *environment_lines(),
        '',
        f'【最近的报错】(最近 {plan.days} 天)',
        *(errors or ['没有']),
    ]
    if run is not None:
        lines += ['', '【这一局】', f"{plan.run.header.get('local', '')[:19]} · 结束: {run.reason}",
                  headline(run, run.default_lap_slot()), *detail_lines(run)]
    lines += ['', '【包里有】', *listing]
    if skipped:
        lines += ['', '【没带的】', *skipped]
    if run is not None:
        lines += ['', '在「跑轴复盘」页点 ⋯ 里的「打开反馈包」选这个 zip, 能直接看这一局。']
    return '\n'.join(lines) + '\n'
