"""深塔、矩阵、海墟场内共用的两样(混进任务类, 放在 WWOneTimeTask / BaseCombatTask 前面):

StartCheck  站在开战标记上按 F 以后看挑战开起来了没有, 没开起来再按(12-18 矩阵实机: 按了 F 没开起来, 对着空气打了
            一分钟, 认不出结算页停了)。要任务有 find_f_with_text、walk_to_box、find_start_marker、
            find_abyss_start_marker、get_abyss_remaining_time(BaseCombatTask, 加上深塔那个 find_start_marker)。
FallenWatch 框架切人 10 秒没切上(failed switch chars)/ 看到了「使用复苏道具」框: 刚挑的那个人多半倒了(这几个本里不会
            复活), 这一局不再切他, 免得每回切到他都白等 10 秒(12-09 矩阵 1 级灯灯开场就倒了, 框架反复切她)。
            持宏队伍(MacroKit)自己切人, 不走这里。矩阵另外看号码键和队伍 HUD(MatrixTask.check_switches), 倒了还会重开。
"""
import time

from src.endgame.characters import member_zh

# 程序自己开打前找开战标记的框(深塔、矩阵、海墟共用): 比 BaseCombatTask 默认的上边多放 5%。出生点离标记近时
# 图标在画面 12% 上下(12-17 残响之塔 4 层离 9 米: 图标上沿 y=172/1440), 默认的框从 15% 起把它切掉, 60 秒没找到。
# 左边照样去 15%(任务栏有同样的图标); 右上角那排菜单图标在 7% 以内, 框不到
START_MARKER_BOX = (0.15, 0.10, 0.85, 0.85)
START_CHECK_TIME = 3.0  # 按了 F 等这么多秒
START_GONE_TIME = 0.4  # 开战提示(F「与回音之钥交互开启挑战」)连着没了这么久才算(一帧没认出不算); 跟「F 之后等待」
# 一起等(从按 F 那一下算), 那个设 0.3 秒的话开打只晚零点一两秒
START_PRESSES = 3  # 挑战没开始再按, 一共按几次 F
FAILED_SWITCH = 'failed switch chars'  # 框架切人 10 秒没切上时报的
FAILED_SWITCH_WINDOW = 15  # 挑完切谁以后这么多秒内报的才算这个人切不上


class StartCheck:

    def press_start(self):
        """站在开战标记上按 F, 看挑战开起来了(start_confirmed); 没开起来再按, 一共按 START_PRESSES 次
        (开战提示没了、标记还在: 走开了, 先走回去)。返回开起来那一下 F 是什么时候按的; 开不起来 None。"""
        for press in range(START_PRESSES):
            if press:
                if not self.find_f_with_text() and not self.walk_to_box(
                        self.find_start_marker, end_condition=self.find_f_with_text, time_out=10):
                    self.log_info('按了 F 挑战没开始, 也走不回开战标记')
                    return None
                self.log_info(f'按了 F 挑战没开始(开战提示还在), 再按一次 F(第 {press + 1} 次)')
            self.send_key('f')
            pressed_at = time.time()
            if self.start_confirmed():
                return pressed_at
        return None

    def start_confirmed(self):
        """按了 F 以后 START_CHECK_TIME 秒内: 开战提示(F)连着 START_GONE_TIME 秒没了, 开战标记也没了(开打时跟着淡掉,
        框架认手动开打也是这么认的: check_abyss_start)算开起来了; 标记一直在的, 看计时往下走了也算。"""
        deadline, gone_at, timer = time.time() + START_CHECK_TIME, None, None
        while time.time() < deadline:
            self.next_frame()
            now = time.time()
            if self.find_f_with_text():
                gone_at = None
            elif gone_at is None:
                gone_at = now
            elif now - gone_at >= START_GONE_TIME:
                if not self.find_abyss_start_marker(box=self.box_of_screen(*START_MARKER_BOX)):
                    return True
                remaining = self.get_abyss_remaining_time()
                if remaining is not None:
                    if timer is not None and timer - remaining >= 1:
                        return True
                    timer = timer if timer is not None else remaining
            self.sleep(0.1)
        return False


class FallenWatch:
    fallen = frozenset()  # 这一局切不上的人(号位), 不再切他(reset_fallen 换成 set)
    switch_target = (None, 0.0)  # 最近一次挑的切人目标和时刻

    def reset_fallen(self):
        """开打一局 / 换了一队(海墟上半打完过图换下半): 谁都能切。"""
        self.fallen = set()
        self.switch_target = (None, 0.0)

    def switchable(self, char):
        return char.index not in self.fallen

    def _choose_switch_target(self, current_char, has_intro, target_low_con=False):
        target = super()._choose_switch_target(current_char, has_intro, target_low_con=target_low_con)
        self.switch_target = (target, time.time())
        return target

    def note_fallen(self, error, dead=False):
        """战斗里接到的脱战(NotInCombatException): 框架切人 10 秒没切上(FAILED_SWITCH), 或 dead = 看到了复苏道具框
        (CharDeadException): 刚挑的切人目标多半倒了, 这一局不再切他。返回记下的人(没记 None)。"""
        target, chosen_at = self.switch_target
        if target is None or time.time() - chosen_at > FAILED_SWITCH_WINDOW:
            return None
        if not dead and str(error) != FAILED_SWITCH:
            return None
        if not isinstance(self.fallen, set):
            self.fallen = set(self.fallen)
        if target.index in self.fallen:
            return None
        self.fallen.add(target.index)
        self.log_info(f'切不到{member_zh(str(target))}(多半倒了), 这一局不再切他')
        return target
