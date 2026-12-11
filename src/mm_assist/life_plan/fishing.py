from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite


@dataclass(frozen=True)
class FishingFrame:
    owner: tuple
    sequence: int
    sampled_at: float
    phase: str
    available: bool
    builtin_auto: bool
    bait_count: int
    gauge: float
    max_gauge: float
    cooldown: float
    cast_prompt: str = ''
    pull_prompt: str = ''
    inventory: tuple[tuple[str, int], ...] = ()
    reward_names: tuple[str, ...] = ()
    inventory_ready: bool = True

    def valid(self, now: float) -> bool:
        return (bool(self.owner) and type(self.sequence) is int and self.sequence > 0
            and all(isfinite(value) for value in (now, self.sampled_at, self.gauge,
                                                 self.max_gauge, self.cooldown))
            and 0 <= now - self.sampled_at <= 1
            and self.phase in {'idle', 'wait', 'bite', 'success', 'failed', 'aborted'}
            and type(self.available) is bool and type(self.builtin_auto) is bool
            and type(self.bait_count) is int and self.bait_count >= 0
            and isinstance(self.cast_prompt, str) and isinstance(self.pull_prompt, str)
            and 0 <= self.gauge <= self.max_gauge and self.cooldown >= 0
            and len(dict(self.inventory)) == len(self.inventory)
            and all(name and type(count) is int and count >= 0 for name, count in self.inventory))


@dataclass(frozen=True)
class FishingDecision:
    action: str
    message: str
    token: tuple = ()


@dataclass
class FishingLoop:
    rounds: int = 0
    immediate_hook: bool = False
    owner: tuple = ()
    last_sequence: int = 0
    last_stamp: float = 0
    phase: str = ''
    gauge: float | None = None
    falling_seen: bool = False
    pending: str = ''
    pending_at: float = 0
    baseline: dict[str, int] = field(default_factory=dict)
    completed: int = 0
    failed: int = 0
    caught: dict[str, int] = field(default_factory=dict)
    used_prompts: set[tuple] = field(default_factory=set)
    stopped: str = ''
    active_round: bool = False
    occurrences: dict[str, int] = field(default_factory=dict)
    outcome: str = ''
    outcome_at: float = 0
    missing_at: float = 0
    skip_round: bool = False
    input_yield_until: float = 0
    awaiting_loot: list[tuple[float, dict[str, int]]] = field(default_factory=list)
    loot_floor: dict[str, int] = field(default_factory=dict)
    pull_confirmed: bool = False

    def __post_init__(self):
        if type(self.rounds) is not int or not 0 <= self.rounds <= 9999:
            raise ValueError('钓鱼次数须为0～9999')

    def stop(self, message: str) -> FishingDecision:
        self.stopped = message
        return FishingDecision('stop', message)

    def _credit_loot(self, frame: FishingFrame, baseline: dict[str, int]) -> bool:
        if not frame.inventory_ready:
            return False
        gained = {name: count-max(baseline.get(name, 0), self.loot_floor.get(name, 0))
                  for name, count in frame.inventory if name in frame.reward_names
                  and count > max(baseline.get(name, 0), self.loot_floor.get(name, 0))}
        if not gained:
            return False
        for name, count in gained.items():
            self.caught[name] = self.caught.get(name, 0)+count
            self.occurrences[name] = self.occurrences.get(name, 0)+1
            self.loot_floor[name] = dict(frame.inventory)[name]
        self.completed += 1
        return True

    def decide(self, frame: FishingFrame, *, now: float, paused: bool = False,
               allow_actions: bool = True) -> FishingDecision:
        if self.stopped:
            return FishingDecision('stop', self.stopped)
        if paused:
            return FishingDecision('wait', '已暂停')
        try:
            valid = frame.valid(now)
            hash(frame.owner)
        except (TypeError, ValueError, OverflowError):
            valid = False
        if not valid:
            return FishingDecision('wait', '等待当前钓鱼状态')
        if self.owner and frame.owner != self.owner:
            return self.stop('角色、进程或场景已变化，钓鱼已停止')
        if frame.builtin_auto:
            return self.stop('请先关闭游戏内建自动钓鱼')
        if frame.sequence <= self.last_sequence or frame.sampled_at <= self.last_stamp:
            return FishingDecision('wait', '等待新的钓鱼状态')
        self.owner = frame.owner
        self.last_sequence, self.last_stamp = frame.sequence, frame.sampled_at
        cast_ready = bool(frame.cast_prompt and not frame.pull_prompt)
        while self.awaiting_loot:
            stamp, baseline = self.awaiting_loot[0]
            if self._credit_loot(frame, baseline):
                self.awaiting_loot.pop(0)
            elif now-stamp > 8:
                return self.stop('上一轮钓获持续未核对到账，已停止')
            else:
                break
        if self.pending == 'cast' and frame.phase in {'wait', 'bite'} and not cast_ready:
            self.pending = ''
            self.active_round = True
        if self.pending == 'pull' and (frame.cooldown > 0 or frame.phase != 'bite' or cast_ready):
            self.pending = ''
            self.pull_confirmed = True
        if self.pending and now-self.pending_at > 8:
            return self.stop('钓鱼操作未获确认，已停止且不重发')
        if self.active_round and frame.phase in {'success', 'failed', 'aborted'}:
            if not self.outcome:
                self.outcome, self.outcome_at = frame.phase, now
        if self.active_round and not self.outcome and (self.phase == 'bite' or self.pull_confirmed) and cast_ready:
            self.outcome, self.outcome_at = 'returned', now
        if self.active_round and self.outcome:
            if self.outcome in {'success', 'returned'}:
                if not self._credit_loot(frame, self.baseline):
                    if cast_ready and frame.inventory_ready:
                        if len(self.awaiting_loot) >= 64:
                            return self.stop('未核对钓获轮数过多，已停止')
                        self.awaiting_loot.append((self.outcome_at, dict(self.baseline)))
                    else:
                        if now-self.outcome_at > 8:
                            return self.stop('钓鱼成功但未核对到账，已停止且不重复抛竿')
                        return FishingDecision('wait', '等待钓获物到账')
            else:
                self.failed += 1
            self.active_round = False
            self.pull_confirmed = False
            self.outcome = ''
            self.pending = ''
            self.falling_seen = False
            self.used_prompts.clear()
        if self.rounds and self.completed >= self.rounds:
            return self.stop('指定钓获次数已完成')
        if self.pending:
            return FishingDecision('wait', '等待游戏确认钓鱼操作')
        if self.rounds and self.completed+len(self.awaiting_loot) >= self.rounds:
            return FishingDecision('wait', '等待指定轮数的钓获到账')
        if not allow_actions:
            return FishingDecision('wait', '等待游戏处于前台')
        if frame.phase == 'bite' and not cast_ready:
            first_hook = not any(token[-2] == 'pull' for token in self.used_prompts)
            if self.phase != 'bite':
                self.gauge = None
                self.falling_seen = False
            falling = self.gauge is not None and frame.gauge < self.gauge
            rising = self.gauge is not None and frame.gauge > self.gauge
            self.falling_seen |= falling
            self.phase, self.gauge = frame.phase, frame.gauge
            immediate = self.immediate_hook and first_hook and self.active_round
            if ((immediate or rising and self.falling_seen)
                    and frame.cooldown == 0 and frame.pull_prompt):
                token = (*frame.owner, 'pull', frame.pull_prompt)
                if token not in self.used_prompts:
                    self.used_prompts.add(token)
                    self.pending, self.pending_at = 'pull', now
                    self.falling_seen = False
                    return FishingDecision('pull', '上钩立即响应一次' if immediate else '绿条回升，拉竿一次', token)
            if immediate:
                return FishingDecision('wait', '已上钩，等待抬杆冷却结束' if frame.cooldown > 0 else '已上钩，等待抬杆按钮可用')
            return FishingDecision('wait', '等待可收竿的回升阶段')
        self.phase, self.gauge = frame.phase, frame.gauge
        if (frame.available and frame.bait_count > 0
                and cast_ready and frame.inventory_ready and not self.active_round):
            token = (*frame.owner, 'cast', frame.cast_prompt)
            if token not in self.used_prompts:
                self.used_prompts.add(token)
                self.baseline = dict(frame.inventory)
                self.pending, self.pending_at = 'cast', now
                return FishingDecision('cast', '抛竿一次', token)
        return FishingDecision('wait', '等待钓鱼提示、鱼饵与冷却就绪')
