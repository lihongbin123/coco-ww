"""终焉矩阵出分模型(src/endgame/matrix_model.py): 读编队页的怪和进度、模拟一队打到哪、倒推实力、
解这期每只怪满血值多少分、排出场顺序、按体系选增幅、记录存取, 以及挑队时接进去(matrix_run.choose_team)。
用的是 12-14 这期奇点扩张(飞廉之猩 / 达妮娅 / 无冠者 / 辛吉勒姆 / 矩阵奇藏)实机挑战记录里的 14 队。

在 coco-ww 根目录跑:  python\\python.exe -X utf8 -m unittest tests.test_endgame_matrix_model
"""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.char.BaseChar import Elements  # noqa: E402
from src.endgame import matrix_model as mm  # noqa: E402
from src.endgame.axis_catalog import KIND_FILL, KIND_NORMAL, KIND_WHEELCHAIR, SOURCE_WORKSHOP, AxisEntry  # noqa: E402
from src.endgame.matrix_model import (  # noqa: E402
    SYS_ANOMALY, SYS_BREAK, SYS_ECHO, SYS_GENERAL, SYS_TUNE, Enemy, FightRecord, MatrixState, MatrixStore, Progress,
    Season, TeamProfile, advance, card_for, fight, find_enemy, infer_strength, misread, order_candidates, parse_enemy,
    parse_strip, plan_order, team_systems, walk,
)
from src.endgame.matrix_run import MatrixResult, choose_team, parse_result, portrait_x  # noqa: E402
from src.endgame.planner import MATRIX_SINGULARITY, MATRIX_STABLE, Candidate, Pools  # noqa: E402
from src.endgame.roster import Roster  # noqa: E402

ENEMIES = (
    Enemy('飞廉之猩', (Elements.WIND,), SYS_BREAK),
    Enemy('达妮娅', (Elements.FIRE,), SYS_ANOMALY),
    Enemy('无冠者', (Elements.HAVOC,), SYS_TUNE),
    Enemy('辛吉勒姆', (Elements.SPECTRO,), SYS_ECHO),
    Enemy('矩阵奇藏', (), SYS_GENERAL, True),
)
P = Progress
# 12-14 挑战记录: (队员, 漂泊者形态, 模板角色, 类别, 主C几链, 增幅, 开打时, 打完时, 得分)
ROWS = [
    (('Carlotta', 'Zhezhi', 'Douling'), None, (), KIND_NORMAL, 0, '通用强化', P(1, 0, 1.0), P(1, 1, 0.6421), 6355),
    (('Augusta', 'Iuno', 'ShoreKeeper'), None, (), KIND_NORMAL, 2, '基础伤害强化', P(1, 1, 0.6421), P(1, 3, 0.8683),
     8301),
    (('Galbrena', 'Qiuyuan', 'ShoreKeeper'), None, (), KIND_NORMAL, 0, '通用强化', P(1, 3, 0.8683), P(1, 4, 0.3276),
     7874),
    (('Aemeath', 'Linnai', 'Mornye'), None, (), KIND_NORMAL, 6, '谐度破坏强化', P(1, 4, 0.3276), P(2, 3, 1.0), 30334),
    (('Cartethyia', 'Ciaccona', 'Rover'), Elements.WIND, (), KIND_NORMAL, 3, '通用强化', P(2, 3, 1.0),
     P(2, 4, 0.6895), 13336),
    (('Camellya', 'Sanhua', 'Verina'), None, (), KIND_NORMAL, 0, '通用强化', P(2, 4, 0.6895), P(2, 4, 0.2147), 6389),
    (('Phrolova', 'Cantarella', 'Mornye'), None, (), KIND_NORMAL, 2, '通用强化', P(2, 4, 0.2147), P(3, 0, 0.4288),
     15440),
    (('Changli', 'Lupa', 'Brant'), None, (), KIND_NORMAL, 0, '基础伤害强化', P(3, 0, 0.4288), P(3, 0, 0.0616), 7425),
    (('Chixia', 'Mortefi', 'Baizhi'), None, ('Chixia', 'Mortefi', 'Baizhi'), KIND_FILL, 0, '通用强化',
     P(3, 0, 0.0616), P(3, 1, 0.9991), 1265),
    (('Suisui', 'Lucilla', 'Hiyuki'), None, (), KIND_NORMAL, 6, '异常效应强化', P(3, 1, 0.9991), P(3, 2, 0.3616),
     33113),
    (('Hsin', 'Suoming', 'Lily'), None, (), KIND_NORMAL, 6, '基础伤害强化', P(3, 2, 0.3616), P(3, 4, 0.1374), 46718),
    (('Zani', 'Phoebe', 'Verina'), None, (), KIND_NORMAL, 0, '通用强化', P(3, 4, 0.1374), P(4, 0, 0.896), 6264),
    (('Douling', 'Lumi', 'Xiangliyao'), None, (), KIND_FILL, 0, '通用强化', P(4, 0, 0.896), P(4, 0, 0.8658), 641),
    (('Youhu', 'Yuanwu', 'Calcharo'), None, ('Youhu', 'Yuanwu', 'Calcharo'), KIND_FILL, 0, '通用强化',
     P(4, 0, 0.8658), P(4, 0, 0.8073), 1240),
]
SOLVED = {(1, False): 4680, (2, False): 9159, (3, False): 20221, (4, False): 21220,
          (1, True): 5667, (2, True): 13456, (3, True): 22241}


def season_records(key, when=None, ends=True):
    out = []
    for members, form, templates, kind, chain, buff, start, end, points in ROWS:
        out.append(FightRecord(season=key, members=members, start=start, points=points, end=end if ends else None,
                               rover_form=form, templates=templates, kind=kind, chain=chain, buff=buff,
                               time=time.time() if when is None else when))
    return out


def learned_store(path='nul'):
    season = Season(enemies=ENEMIES)
    store = MatrixStore([season], path=path)
    for record in season_records(season.key):
        store.add(record)
    return store, season


def profile(name, strength, element=None, systems=((SYS_GENERAL, 1.0),)):
    return TeamProfile(name, (name,), element=element, systems=systems, strength=strength)


def candidate(*members, kind=KIND_WHEELCHAIR, rover_form=None):
    entry = AxisEntry(members=tuple(sorted(members, key=str.casefold)), source=SOURCE_WORKSHOP, kind=kind,
                      rover_form=rover_form)
    return Candidate(entry=entry, score=50.0, order=tuple(members))


class ParseTest(unittest.TestCase):
    def test_enemy_panel(self):
        boss = parse_enemy('Lv.120 辛吉勒姆衍射抗性',
                           '危机演进 基础特性 危机应对·乘胜追击 危机演进·壁垒协议 推荐特性 声骸技能体系')
        self.assertEqual(boss, Enemy('辛吉勒姆', (Elements.SPECTRO,), SYS_ECHO, False))
        ape = parse_enemy('Lv.120 飞廉之猩气动抗性', '推荐特性谐度破坏体系')
        self.assertEqual(ape, Enemy('飞廉之猩', (Elements.WIND,), SYS_BREAK))
        chest = parse_enemy('Lv.120 矩阵奇藏', '危机演进 危机应对·乘胜追击 危机演进·矩阵奇藏 推荐特性 通用体系')
        self.assertEqual(chest, Enemy('矩阵奇藏', (), SYS_GENERAL, True))
        self.assertEqual(parse_enemy('Lv.120 达妮娅热熔抗性', '').system, '')
        # 12-14 实机 OCR 原样: 体系前面的图标读成「父」、后面带「车三」、「异」读成繁体
        self.assertEqual(parse_enemy('Lv.120 达妮娅热熔抗性', '推荐特性異常效应体系').system, SYS_ANOMALY)
        self.assertEqual(parse_enemy('LV.120 无冠者湮灭抗性', '推荐特性父同奏体系').system, SYS_TUNE)
        self.assertEqual(parse_enemy('Lv.120 飞廉之猩气动抗性', '推荐特性谐度破坏体系车三').system, SYS_BREAK)
        self.assertEqual(parse_enemy('Lv.120 矩阵奇藏', '推荐特性父通用体系'), Enemy('矩阵奇藏', (), SYS_GENERAL, True))
        self.assertEqual(parse_enemy('Lv.120 達妮婭熱熔抗性', ''), Enemy('达妮娅', (Elements.FIRE,), ''))
        self.assertIsNone(parse_enemy('Lv.120', '推荐特性 通用体系'))
        self.assertIsNone(parse_enemy('', ''))
        self.assertEqual(parse_enemy('无冠者', '推荐特性 新机制体系').system, '新机制')  # 认不出的体系照原样

    def test_strip(self):
        self.assertEqual(parse_strip('R4 80.73%'), (4, 0.8073))
        self.assertEqual(parse_strip('R480.73%'), (4, 0.8073))  # 两块字连着读出来
        self.assertEqual(parse_strip('R4100%'), (4, 1.0))
        self.assertEqual(parse_strip('R10 55.5%'), (10, 0.555))
        self.assertEqual(parse_strip('80.73%'), (None, 0.8073))
        self.assertEqual(parse_strip('8073%'), (None, 0.8073))  # 点没读出来
        self.assertEqual(parse_strip('R2'), (2, None))
        self.assertEqual(parse_strip(''), (None, None))

    def test_find_enemy(self):
        self.assertEqual(find_enemy(ENEMIES, '无冠者'), 2)
        self.assertEqual(find_enemy(ENEMIES, '辛吉勒母'), 3)  # OCR 差一个字
        self.assertIsNone(find_enemy(ENEMIES, '鸣钟之龟'))

    def test_result_progress_is_the_current_enemy(self):
        result = parse_result('队伍得分6355当前总积分6355挑战进度第1轮（2/5）')
        self.assertEqual(result, MatrixResult(6355, 6355, 1, 2, 5))
        self.assertEqual(result.current, 2)  # 第 2 只(达妮娅)还活着

    def test_portraits(self):
        # 12-14 实机(1280 宽截图量的 x2): 选中第 1 只时后面四只在 530 / 678 / 826 / 974, 选中第 4 只时第 5 只在 974
        self.assertEqual([portrait_x(index, 0) for index in range(5)], [318, 530, 678, 826, 974])
        self.assertEqual(portrait_x(0, None), 234)
        self.assertEqual([portrait_x(index, 3) for index in (0, 1, 2, 4)], [234, 382, 530, 974])


class SystemTest(unittest.TestCase):
    def test_team_systems(self):
        self.assertEqual(team_systems(('Hsin', 'Suoming', 'Lily')), ((SYS_TUNE, 1.0),))
        self.assertEqual(team_systems(('Phrolova', 'Cantarella', 'Mornye')), ((SYS_BREAK, 0.5),))  # 只有奶带
        self.assertEqual(team_systems(('Changli', 'Lupa', 'Brant')), ((SYS_GENERAL, 1.0),))
        self.assertEqual(dict(team_systems(('Cartethyia', 'Ciaccona', 'Rover'), Elements.WIND)), {SYS_ANOMALY: 1.0})
        self.assertEqual(team_systems(('Aemeath', 'Linnai', 'Mornye'), modes={'Aemeath': '聚爆'})[0],
                         (SYS_ANOMALY, 1.0))
        self.assertEqual(team_systems(('Aemeath', 'Linnai', 'Mornye'), modes={'Aemeath': '震谐'}), ((SYS_BREAK, 1.0),))

    def test_card_for(self):
        titles = ('通用强化', '异常效应强化', '基础伤害强化', '谐度破坏强化')
        self.assertEqual(card_for(team_systems(('Hsin', 'Suoming', 'Lily')), titles), (3, '基础伤害强化'))
        self.assertEqual(card_for(team_systems(('Galbrena', 'Qiuyuan', 'ShoreKeeper')), titles), (3, '基础伤害强化'))
        self.assertEqual(card_for(team_systems(('Hiyuki', 'Lucilla', 'Suisui')), titles), (2, '异常效应强化'))
        self.assertEqual(card_for(team_systems(('Hiyuki', 'Lucilla', 'Suisui')), ('通用强化', '異常效应強化')),
                         (2, '異常效应強化'))  # 卡名读成繁体也认
        self.assertEqual(card_for(team_systems(('Aemeath', 'Linnai', 'Mornye')), titles), (4, '谐度破坏强化'))
        # 体系只是奶带的、没有体系的: 通用(general=False 不挑)
        self.assertEqual(card_for(team_systems(('Phrolova', 'Cantarella', 'Mornye')), titles), (1, '通用强化'))
        self.assertIsNone(card_for(team_systems(('Changli', 'Lupa', 'Brant')), titles, general=False))
        self.assertEqual(card_for(team_systems(('Hsin', 'Suoming', 'Lily')), titles, general=False), (3, '基础伤害强化'))
        self.assertEqual(card_for(team_systems(('Changli', 'Lupa', 'Brant')), ('', '', '', '')), None)


class SeasonTest(unittest.TestCase):
    def test_multipliers(self):
        season = Season(enemies=ENEMIES)
        self.assertAlmostEqual(season.multiplier(1), 1.0)
        self.assertAlmostEqual(season.multiplier(2), 1 + 0.25 / 3)
        self.assertAlmostEqual(season.multiplier(4), 1.25)
        self.assertAlmostEqual(season.multiplier(5), 1.25 + 0.25 / 3)
        season.multipliers[2] = 1.1  # 读到了按读到的
        self.assertAlmostEqual(season.multiplier(2), 1.1)
        self.assertAlmostEqual(season.multiplier(3), 1.175)

    def test_default_points_and_scale(self):
        season = Season(enemies=ENEMIES)
        self.assertEqual(season.full_points(3), 20221)
        self.assertEqual(season.full_points(2, True), 13456)
        self.assertAlmostEqual(season.full_points(4, True), 22241 * 21220 / 20221)
        self.assertAlmostEqual(season.full_points(5), 21220 * 1.05)
        season.points[(1, False)] = 4680 * 2  # 新的一期第 1 轮血量翻倍: 没解出来的轮也照这个比例
        self.assertAlmostEqual(season.full_points(3), 20221 * 2)

    def test_walk(self):
        self.assertEqual(walk(P(1, 3, 0.8683), P(1, 4, 0.3276), 5),
                         [(1, 3, 0.8683, 0.0), (1, 4, 1.0, 0.3276)])
        self.assertEqual(walk(P(1, 4, 0.5), P(2, 1, 1.0), 5)[1:], [(2, 0, 1.0, 0.0), (2, 1, 1.0, 1.0)])
        self.assertIsNone(walk(P(2, 0, 1.0), P(1, 4, 0.5), 5))  # 读错了: 往回走
        self.assertIsNone(walk(P(2, 0, 0.5), P(2, 0, 0.9), 5))

    def test_advance_by_points(self):
        """上一队开打时的进度 + 它的得分 -> 这队开打时的进度。12-14 实打的数, 结果和下一队编队页读到的对得上。"""
        season = Season(enemies=ENEMIES, points={key: float(value) for key, value in SOLVED.items()})
        cases = [
            (P(1, 0, 0.2649), 2531, P(1, 1, 0.7241)),   # 赞菲维: 打死猩猩, 达妮娅剩 72%
            (P(1, 1, 0.7241), 2039, P(1, 1, 0.2884)),   # 下一队读到 28.88%
            (P(2, 1, 0.9864), 3433, P(2, 1, 0.6116)),   # 卡提: 编队页读成 15%
            (P(2, 1, 0.6116), 23422, P(2, 3, 0.0544)),  # 穗洛绯: 读到 5.45%
            (P(2, 3, 0.0545), 20414, P(3, 0, 0.7300)),  # 爱琳莫: 打死宝箱(+1000)进第 3 轮
            (P(3, 0, 0.7300), 5964, P(3, 0, 0.4351)),   # 下一队读到 43.51%
        ]
        for start, points, want in cases:
            got, solved = advance(start, points, season)
            self.assertTrue(solved)
            self.assertEqual(got.at(), want.at(), (start, points))
            self.assertAlmostEqual(got.hp, want.hp, delta=0.0005)
        got, solved = advance(P(1, 0, 1.0), 673, Season(enemies=ENEMIES))  # 没解出来的期: 照默认算, 但说明不可信
        self.assertFalse(solved)
        self.assertEqual(got.at(), (1, 0))
        self.assertEqual(advance(None, 673, season), (None, False))

    def test_misread(self):
        count = len(ENEMIES)
        self.assertTrue(misread(P(2, 1, 0.15), P(2, 1, 0.6116), P(2, 1, 0.9864), count))  # 61% 读成 15%
        self.assertTrue(misread(P(1, 1, 0.14), P(1, 1, 0.7241), P(1, 0, 0.2649), count))  # 72% 读成 14%
        self.assertFalse(misread(P(2, 3, 0.0545), P(2, 3, 0.0544), P(2, 1, 0.6116), count))
        self.assertFalse(misread(P(2, 1, 0.9864), P(2, 0, 0.02), P(1, 4, 0.2076), count))  # 刚打死一只: 分值差一点也算对
        self.assertFalse(misread(P(3, 0, 0.40), P(3, 0, 0.55), P(2, 1, 0.6), count))  # 打得多, 容差跟着放宽

    def test_solve_points_from_the_records(self):
        store, season = learned_store()
        for key, value in SOLVED.items():
            self.assertAlmostEqual(season.points[key], value, delta=value * 0.01)


class FightTest(unittest.TestCase):
    def setUp(self):
        self.season = Season(enemies=ENEMIES, points={key: float(value) for key, value in SOLVED.items()})

    def test_one_boss_exactly(self):
        fire = profile('fire', 4680, Elements.FIRE)
        result = fight(4680, fire, P(1, 0, 1.0), self.season)
        self.assertAlmostEqual(result.points, 4680)
        self.assertEqual(result.end, P(1, 1, 1.0))
        self.assertEqual(result.kills, 1)

    def test_resisted_and_matching(self):
        wind = profile('wind', 4680, Elements.WIND)  # 猩猩抗气动
        self.assertAlmostEqual(fight(4680, wind, P(1, 0, 1.0), self.season).points, 4680 * mm.RESIST_FACTOR)
        self.assertAlmostEqual(fight(4680, wind, P(1, 0, 1.0), self.season, resist=False).points, 4680)
        breaker = profile('break', 2340, Elements.FIRE, ((SYS_BREAK, 1.0),))  # 谐度破坏打猩猩
        result = fight(2340, breaker, P(1, 0, 1.0), self.season)
        self.assertAlmostEqual(result.points, 2340 * mm.SYSTEM_FACTOR)
        self.assertAlmostEqual(result.end.hp, 1 - 0.5 * mm.SYSTEM_FACTOR)

    def test_chest_and_round(self):
        fire = profile('fire', 100000, Elements.FIRE)
        result = fight(10000, fire, P(1, 4, 0.5), self.season)
        self.assertEqual(result.segments[0][:2], (1, 4))
        self.assertEqual(result.end.round, 2)
        self.assertGreater(result.points, 0.5 * 5667 + 1000)  # 打死宝箱 +1000, 还打进了第 2 轮

    def test_infer_strength_round_trip(self):
        hsin = profile('hsin', 0, Elements.ELECTRIC, ((SYS_TUNE, 1.0),))
        for strength, start in ((9000, P(1, 1, 0.64)), (38000, P(3, 2, 0.36)), (700, P(4, 0, 0.9))):
            points = fight(strength, hsin, start, self.season).points
            self.assertAlmostEqual(infer_strength(points, hsin, start, self.season), strength, delta=strength * 0.01)
        self.assertEqual(infer_strength(0, hsin, P(), self.season), 0.0)


class OrderTest(unittest.TestCase):
    def setUp(self):
        self.season = Season(enemies=ENEMIES, points={key: float(value) for key, value in SOLVED.items()})

    def test_plain_teams_go_weak_first(self):
        teams = [profile(name, strength, Elements.FIRE)
                 for name, strength in (('c', 30000), ('a', 3000), ('b', 9000), ('d', 2000))]
        order, total, rule = plan_order(teams, P(1, 0, 1.0), self.season)
        self.assertEqual([team.key for team in order], ['d', 'a', 'b', 'c'])
        self.assertEqual(total, rule)

    def test_matching_team_meets_its_boss(self):
        # 辛吉勒姆(声骸技能体系)前面还剩一点达妮娅: 声骸队先上会打在达妮娅上, 换个顺序让它正好打辛吉勒姆
        start = P(1, 2, 0.3)
        echo = profile('echo', 5000, Elements.WIND, ((SYS_ECHO, 1.0),))
        plain = profile('plain', 4900, Elements.ELECTRIC)
        filler = profile('filler', 1400, Elements.ICE)
        order, total, rule = plan_order([echo, plain, filler], start, self.season)
        rule_names = ['filler', 'plain', 'echo']
        self.assertNotEqual([team.key for team in order], rule_names)
        self.assertGreater(total, rule * 1.01)
        segments = dict((profile.key, result.segments) for profile, result in mm.forecast(order, start, self.season))
        self.assertTrue(any(index == 3 for _round, index, _before, _after in segments['echo']))

    def test_window_keeps_weak_first_roughly(self):
        store, season = learned_store()
        roster = Roster(owned={'Hsin': {'chain': 6}, 'Aemeath': {'chain': 6}, 'Hiyuki': {'chain': 6}})
        teams = [store.profile(members, roster, form, None, kind, templates)
                 for members, form, templates, kind, _chain, _buff, _start, _end, _points in ROWS]
        order, total, rule = plan_order(teams, P(1, 0, 1.0), season)
        ranked = sorted(teams, key=lambda team: team.strength)
        for index, team in enumerate(order):
            self.assertLessEqual(abs(index - ranked.index(team)), mm.WINDOW)
        self.assertGreater(total, rule)
        # 同样的输入排出来一样
        again, _total, _rule = plan_order(teams, P(1, 0, 1.0), season)
        self.assertEqual([team.key for team in again], [team.key for team in order])


class LearnTest(unittest.TestCase):
    def test_store_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'matrix_learn.json'
            store, season = learned_store(path)
            store.note_multiplier(season, 3, 1.2)
            store.save()
            loaded = MatrixStore.load(path)
            self.assertEqual(len(loaded.records), len(ROWS))
            again = loaded.find_season(ENEMIES)
            self.assertEqual(again.enemies, ENEMIES)
            self.assertEqual(again.multipliers, {3: 1.2})
            self.assertAlmostEqual(again.points[(1, False)], 4680, delta=50)
            self.assertEqual(loaded.records[4].rover_form, Elements.WIND)
            self.assertEqual(loaded.records[8].templates, ('Chixia', 'Mortefi', 'Baizhi'))
            self.assertEqual(MatrixStore.load(Path(folder) / 'none.json').records, [])

    def test_season_matching(self):
        store, season = learned_store()
        typo = tuple(Enemy(enemy.name.replace('辛吉勒姆', '辛吉勒母'), ()) for enemy in ENEMIES)
        self.assertIs(store.season_for(typo), season)  # 名字差一个字、这次没读出抗性: 还是这期, 存的不丢
        self.assertEqual(season.enemies, ENEMIES)
        other = tuple(Enemy(name) for name in ('甲', '乙', '丙', '丁', '戊'))
        new = store.season_for(other, today='2027-01-11')
        self.assertIsNot(new, season)
        self.assertEqual(new.seen, '2027-01-11')

    def test_profiles_learn_from_records(self):
        store, _season = learned_store()
        roster = Roster(owned={'Hsin': {'chain': 6}, 'Changli': {'chain': 0}})
        hsin = store.profile(('Hsin', 'Suoming', 'Lily'), roster)
        self.assertEqual(hsin.seen, 1)
        self.assertGreater(hsin.strength, 34000)  # 记录倒推 ≈ 4 万, 先验 ≈ 2.7 万
        self.assertGreater(hsin.strength, hsin.prior)
        # 命座变了按命座换算: 这条记录是 6 链时打的, 现在当 2 链算
        weaker = store.profile(('Hsin', 'Suoming', 'Lily'), Roster(owned={'Hsin': {'chain': 2}}))
        self.assertLess(weaker.strength, hsin.strength * 0.6)
        # 没打过的队: 先验 x 同一个主C的队比先验强多少
        other = store.profile(('Hsin', 'Lumi', 'Verina'), roster)
        self.assertEqual(other.seen, 0)
        self.assertGreater(other.strength, other.prior)
        # 模板角色算另一支队
        self.assertEqual(store.profile(('Chixia', 'Mortefi', 'Baizhi'), roster).seen, 0)
        self.assertEqual(store.profile(('Chixia', 'Mortefi', 'Baizhi'), roster,
                                       templates=('Chixia', 'Mortefi', 'Baizhi')).seen, 1)

    def test_old_records_weigh_less(self):
        season = Season(enemies=ENEMIES)
        old = FightRecord(season.key, ('Changli', 'Lupa', 'Brant'), P(1, 0, 1.0), 2000, time=time.time() - 400 * 86400)
        new = FightRecord(season.key, ('Changli', 'Lupa', 'Brant'), P(1, 0, 1.0), 9000, time=time.time())
        store = MatrixStore([season], [old, new])
        weights = [weight for _record, _strength, _prior, weight in store.observed()]
        self.assertLess(weights[0], 0.01)
        self.assertAlmostEqual(weights[1], 1.0, places=3)

    def test_prior_follows_chain_and_newness(self):
        roster = Roster(owned={'Hsin': {'chain': 6}, 'Changli': {'chain': 0}, 'Hiyuki': {'chain': 0},
                               'Augusta': {'chain': 2}})
        c6 = mm.prior_strength(('Hsin', 'Suoming', 'Lily'), roster)
        c2 = mm.prior_strength(('Augusta', 'Iuno', 'ShoreKeeper'), roster)
        new_c0 = mm.prior_strength(('Hiyuki', 'Lucilla', 'Suisui'), roster)
        old_c0 = mm.prior_strength(('Changli', 'Lupa', 'Brant'), roster)
        self.assertGreater(c6, c2)
        self.assertGreater(c2, new_c0)
        self.assertGreater(new_c0, old_c0)  # 同为 0 链, 新角色的队强
        # 用户说的: 2/3 链一周目一个半到两个 boss, 6 链三到五个(扣掉打死一只等下一只的时间)
        for strength, low, high in ((c2, 1.5, 2.2), (c6, 3.5, 5.5)):
            kills = 1 / (mm.UNIT / strength + mm.KILL_OVERHEAD)
            self.assertTrue(low <= kills <= high, kills)
        four_star = mm.prior_strength(('Chixia', 'Mortefi', 'Baizhi'), roster, kind=KIND_FILL,
                                      templates=('Chixia',))
        self.assertLess(four_star, old_c0 / 4)


class BoostTest(unittest.TestCase):
    # 12-14 这期(S2 第四阶段)共鸣者强化页的说明原文(OCR 拼起来的样子)
    TEXTS = {
        'Lucilla': '快速协奏普攻伤害声骸技能伤害霜渐声骸技能伤害加深⚡+1在本阶段挑战中初始拥有的疲劳值增加1点'
                   '强化技能记忆宫殿角色拥有额外疲劳值（限S2第4阶段）。',
        'Zhezhi': '快速协奏普攻伤害协同攻击共鸣解放充能冷凝伤害加深共鸣技能伤害加深强化技能妙笔丹青'
                  '角色最终伤害提升20%。施放共鸣解放时，队伍中的角色共鸣技能加成提升30%，持续30秒。',
        'Changli': '主力输出共鸣技能伤害热熔伤害加深共鸣解放伤害加深强化技能焚身以火角色最终伤害提升25%。',
        'Roccia': '快速协奏重击伤害牵引湮灭伤害加深普攻伤害加深强化技能道具师的自我修养'
                  '角色最终伤害提升20%。施放共鸣解放时，队伍中的角色湮灭伤害加成提升20%，持续30秒。',
        'Phoebe': '主力输出快速协奏光噪强化技能交错星辉的祝祷角色最终伤害提升20%。施放共鸣解放时，'
                  '队伍中的角色衍射伤害加成提升20%，持续30秒。',
    }

    def boosts(self):
        return {name: mm.parse_boost(text) for name, text in self.TEXTS.items()}

    def test_parse(self):
        boosts = self.boosts()
        self.assertEqual(boosts['Lucilla'], mm.Boost(fatigue=1))
        self.assertEqual(boosts['Zhezhi'], mm.Boost(0.2, 0.3, '共鸣技能'))
        self.assertEqual(boosts['Changli'], mm.Boost(0.25))
        self.assertEqual(boosts['Roccia'], mm.Boost(0.2, 0.2, '湮灭'))
        self.assertEqual(boosts['Phoebe'], mm.Boost(0.2, 0.2, '衍射'))
        self.assertEqual(mm.parse_boost('角色最终伤害提升25%').describe(), '最终伤害+25%')
        self.assertEqual(mm.parse_boost(''), mm.Boost())

    def test_factor(self):
        boosts = self.boosts()
        self.assertEqual(mm.boost_factor(('Hsin', 'Suoming', 'Lily'), boosts), 1.0)
        self.assertEqual(mm.boost_factor(('Changli', 'Lupa', 'Brant'), None), 1.0)
        changli = mm.boost_factor(('Changli', 'Lupa', 'Brant'), boosts)
        self.assertAlmostEqual(changli, 1 + mm.LEAD_SHARE * 0.25)  # 主C +25%
        # 菲比给赞妮(衍射)加: 自己是副C 最终 +20%, 全队衍射加成 +20%
        zani = mm.boost_factor(('Zani', 'Phoebe', 'Verina'), boosts)
        self.assertAlmostEqual(zani, (1 + mm.SUB_SHARE * 0.2) * (1 + mm.ELEMENT_BUFF_WEIGHT * 0.2))
        # 洛可可给非湮灭主C的队只有自己的最终伤害
        self.assertAlmostEqual(mm.boost_factor(('Changli', 'Roccia', 'Verina'), {'Roccia': boosts['Roccia']}),
                               1 + mm.SUB_SHARE * 0.2)
        self.assertEqual(mm.boost_factor(('Hiyuki', 'Lucilla', 'Suisui'), boosts), 1.0)  # 只多疲劳

    def test_learned_without_boost(self):
        """记录折掉当期的强化学; 换一期没有强化, 同一队估的实力跟着变小。"""
        store, season = learned_store()
        plain = store.profile(('Changli', 'Lupa', 'Brant'))
        store.set_boosts(season, {'Changli': mm.Boost(0.25), 'Brant': mm.Boost(0.25)})
        learned = store.profile(('Changli', 'Lupa', 'Brant'))
        boosted = store.profile(('Changli', 'Lupa', 'Brant'), boosts=season.boosts)
        self.assertLess(learned.strength, plain.strength)
        self.assertAlmostEqual(boosted.strength / learned.strength,
                               mm.boost_factor(('Changli', 'Lupa', 'Brant'), season.boosts))
        # 存盘再读回来还在
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'learn.json'
            store.save(path)
            again = MatrixStore.load(path).find_season(ENEMIES)
            self.assertEqual(again.boosts, season.boosts)
            # 没读过强化的一期存盘读回来还是「没读过」(None), 读过但没有强化的是 {}
            unread = MatrixStore([Season(enemies=ENEMIES)], path=path)
            unread.save()
            self.assertIsNone(MatrixStore.load(path).find_season(ENEMIES).boosts)
            unread.set_boosts(unread.find_season(ENEMIES), {})
            unread.save()
            self.assertEqual(MatrixStore.load(path).find_season(ENEMIES).boosts, {})


# 这期(S18)增幅回路的说明(nanoka.cc 原文)
S18_CARDS = {
    '通用强化': '敌人受到伤害最终提升20%，受到共鸣解放伤害最终提升20%。',
    '异常效应强化': '角色附加异常效应时，使目标受到伤害最终提升25%，持续30秒；\n敌人受到霜渐效应伤害最终提升80%。',
    '基础伤害强化': '角色获得护盾时，伤害最终提升25%，持续2秒；\n声骸技能伤害最终提升65%；\n角色响应同奏时，造成伤害最终提升55%，持续30秒。',
    '谐度破坏强化': '角色附加谐度·偏移状态时，全队伤害最终提升25%，持续30秒。\n角色造成震谐伤害后，造成伤害最终提升30%，持续30秒。',
}


class CardLearnTest(unittest.TestCase):
    """增幅回路: 学的实力折掉带的卡估的收益, 估分时乘上要带的卡; 同一队带不同卡打的记录互相比, 学每张卡的修正。"""

    def test_records_without_card(self):
        store, season = learned_store()
        hsin = ('Hsin', 'Suoming', 'Lily')
        before = store.profile(hsin)  # 不知道卡的说明: 记录按 DEFAULT_CARD_GAIN 折, 估分再乘回来
        store.set_cards(season, S18_CARDS)
        cards = season.card_list()
        self.assertAlmostEqual(mm.recorded_card_gain(store.records[10], season),
                               mm.card_gain(cards[2], mm.team_damage(hsin, None, None)))  # 心锁莉带的基础伤害
        self.assertEqual(mm.recorded_card_gain(FightRecord(season.key, hsin, P(1, 0, 1.0), 1, buff='旧卡'), season),
                         mm.DEFAULT_CARD_GAIN)
        plain = store.profile(hsin)
        worn = store.profile(hsin, cards=cards, card='基础伤害强化')
        general = store.profile(hsin, cards=cards, card='通用强化')
        self.assertLess(plain.strength, before.strength)  # 那条记录按 x1.48 折, 比按默认的小
        self.assertGreater(worn.strength, general.strength)
        self.assertAlmostEqual(store.profile(hsin, cards=cards).strength, worn.strength)  # 没说带哪张: 最好的那张
        self.assertEqual(store.card_choice(hsin, cards=cards)[0], '基础伤害强化')
        self.assertEqual(store.card_choice(hsin), ('', mm.DEFAULT_CARD_GAIN))

    def test_card_corrections(self):
        """卡夏风在同一个位置带两张卡各打一次: 打得多的那张往上修(排名跟着换), 只带过一张的不修; 有人倒着的不算。"""
        season = Season(enemies=ENEMIES, cards=dict(S18_CARDS))
        store = MatrixStore([season], path='nul')
        team = ('Cartethyia', 'Ciaccona', 'Rover')
        key = mm.profile_key(team, Elements.WIND)

        def add(buff, points, fallen=False):
            store.add(FightRecord(season.key, team, P(2, 3, 1.0), points, rover_form=Elements.WIND, buff=buff,
                                  time=time.time(), fallen=fallen))

        self.assertEqual(store.card_ranking(team, Elements.WIND, None, season.card_list())[0][0], '通用强化')
        add('通用强化', 13000)
        self.assertEqual(store.card_corrections(key), {})
        add('异常效应强化', 16000)
        fixes = store.card_corrections(key)
        self.assertGreater(fixes['异常效应强化'], 1.0)
        self.assertLess(fixes['通用强化'], 1.0)
        self.assertEqual(store.card_ranking(team, Elements.WIND, None, season.card_list())[0][0], '异常效应强化')
        add('通用强化', 2000, fallen=True)
        again = store.card_corrections(key)
        self.assertEqual(again.keys(), fixes.keys())
        for title, value in fixes.items():
            self.assertAlmostEqual(again[title], value, places=6)

    def test_save_cards(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'learn.json'
            season = Season(enemies=ENEMIES)
            store = MatrixStore([season], path=path)
            self.assertTrue(store.set_cards(season, {'通用强化': S18_CARDS['通用强化']}))
            self.assertFalse(store.set_cards(season, {'通用强化': S18_CARDS['通用强化']}))
            store.add(FightRecord(season.key, ('Hsin',), P(1, 0, 1.0), 100, fallen=True))
            store.save()
            again = MatrixStore.load(path)
            self.assertEqual(again.find_season(ENEMIES).cards, {'通用强化': S18_CARDS['通用强化']})
            self.assertTrue(again.records[0].fallen)
            self.assertEqual([card.title for card in again.find_season(ENEMIES).card_list(('通用强化', '新卡'))],
                             ['通用强化'])


class ChooseTest(unittest.TestCase):
    def setUp(self):
        self.store, self.season = learned_store()
        self.roster = Roster(owned={'Hsin': {'chain': 6}, 'Changli': {'chain': 0}, 'Galbrena': {'chain': 0},
                                    'Carlotta': {'chain': 0}, 'Camellya': {'chain': 0}})
        self.weak = candidate('Changli', 'Lupa', 'Brant')
        self.echo = candidate('Galbrena', 'Qiuyuan', 'ShoreKeeper')
        self.strong = candidate('Hsin', 'Suoming', 'Lily')
        self.others = [candidate('Carlotta', 'Zhezhi', 'Douling'), candidate('Camellya', 'Sanhua', 'Verina')]

    def pools(self):
        return Pools(ranked=[self.strong, self.echo, self.weak], natives=[], manual={})

    def test_order_candidates(self):
        state = MatrixState(self.season, P(1, 0, 1.0), self.store)
        teams = [self.strong, self.echo, self.weak] + self.others
        ordered, notes = order_candidates(teams, state, self.roster)
        self.assertEqual({id(team) for team in ordered}, {id(team) for team in teams})
        self.assertIn(self.strong, ordered[-1 - mm.WINDOW:])  # 强的在后面(最多往前挪 WINDOW 位)
        self.assertEqual(len(notes), 1)
        self.assertIn('现在第1轮 飞廉之猩 剩100%; 先上', notes[0])
        self.assertIn('剩下 5 队估共', notes[0])
        # 模板角色算进去: 这队里谁从模板选由 MatrixTask 告诉它
        templated = MatrixState(self.season, P(1, 0, 1.0), self.store, templates=lambda members: {'Changli'})
        _ordered, notes = order_candidates(teams, templated, self.roster)
        self.assertEqual(len(notes), 1)

    def test_choose_team_uses_the_model(self):
        state = MatrixState(self.season, P(1, 0, 1.0), self.store)
        job, notes = choose_team(MATRIX_SINGULARITY, 1, self.pools(), {}, resisted=(Elements.WIND,), state=state)
        expected = order_candidates([self.strong, self.echo, self.weak], state)[0][0]
        self.assertIs(job.candidate, expected)
        self.assertTrue(any('先上' in note for note in notes))
        # 稳态协议不用模型: 强的先上
        job, _notes = choose_team(MATRIX_STABLE, 1, self.pools(), {}, state=state)
        self.assertIs(job.candidate, self.strong)
        # 没读到进度(state None): 照原来的
        job, notes = choose_team(MATRIX_SINGULARITY, 1, self.pools(), {})
        self.assertIs(job.candidate, self.strong)
        self.assertFalse(any('先上' in note for note in notes))

    def test_model_failure_falls_back(self):
        state = MatrixState(self.season, P(1, 0, 1.0), self.store)
        with mock.patch('src.endgame.matrix_run.order_candidates', side_effect=ValueError('坏了')):
            job, notes = choose_team(MATRIX_SINGULARITY, 1, self.pools(), {}, state=state)
        self.assertIs(job.candidate, self.strong)
        self.assertIn('出分模型出错(坏了), 照命座低的先上挑', notes)


if __name__ == '__main__':
    unittest.main()
