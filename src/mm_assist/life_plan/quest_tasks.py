from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite


@dataclass(frozen=True)
class QuestTask:
    mode: str
    selected: tuple[int, ...]
    gold_budget: int = 0
    auto_repair: bool = True

    def __post_init__(self):
        if self.mode not in {'parttime', 'noticeboard'}:
            raise ValueError('未知任务类别')
        if (not self.selected or type(self.selected) is not tuple
                or len(set(self.selected)) != len(self.selected)
                or any(type(value) is not int or value <= 0 for value in self.selected)):
            raise ValueError('须选择有效且不重复的任务')
        if type(self.gold_budget) is not int or self.gold_budget < 0:
            raise ValueError('金币预算须为非负整数')
        if type(self.auto_repair) is not bool:
            raise ValueError('自动修理开关无效')


@dataclass(frozen=True)
class QuestFrame:
    owner: tuple
    sequence: int
    sampled_at: float
    mode: str
    quest_id: int
    npc_id: int
    scope: str
    stage: str
    controls: tuple[str, ...] = ()
    progress: int = 0
    total: int = 0
    gold: int = 0
    quoted_cost: int = 0
    item_id: int = 0
    item_count: int = 0
    quest_active: bool = False
    quest_complete: bool = False
    reward_received: bool = False
    receipt: str = ''
    tool_durability: tuple[tuple[str, float], ...] = ()
    filled_count: int = 0

    def valid(self, now: float) -> bool:
        return (bool(self.owner) and type(self.sequence) is int and self.sequence > 0
            and isfinite(self.sampled_at) and isfinite(now) and 0 <= now-self.sampled_at <= 3
            and self.mode in {'parttime', 'noticeboard'} and isinstance(self.scope, str) and bool(self.scope)
            and self.stage in _STEPS and all(isinstance(control, str) for control in self.controls)
            and all(type(v) is int and v >= 0 for v in (self.quest_id, self.npc_id,
                self.progress, self.total, self.gold, self.quoted_cost, self.item_id, self.item_count,
                self.filled_count))
            and self.progress <= self.total
            and len(set(self.controls)) == len(self.controls)
            and all(type(v) is bool for v in (self.quest_active, self.quest_complete, self.reward_received))
            and len(dict(self.tool_durability)) == len(self.tool_durability)
            and all(name and isfinite(value) and value >= 0 for name, value in self.tool_durability))


@dataclass(frozen=True)
class QuestDecision:
    action: str
    message: str
    token: tuple = ()
    quest_id: int = 0
    item_id: int = 0
    cost: int = 0


_STEPS = {
    'list': ('select',),
    'offer': ('accept',),
    'shop': ('buy_scroll',),
    'scroll': ('use_scroll',),
    'active': ('track',),
    'travel': (),
    'gather': ('gather',),
    'craft': ('craft',),
    'material_shop': ('buy_material',),
    'deliver': ('fill', 'deliver'),
    'reward': ('claim',),
    'repair': ('repair',),
    'dialogue': ('next',),
    'done': (),
}


@dataclass
class QuestLoop:
    task: QuestTask
    owner: tuple = ()
    last_sequence: int = 0
    last_stamp: float = 0
    pending: QuestDecision | None = None
    before: QuestFrame | None = None
    pending_at: float = 0
    spent: int = 0
    completed: set[int] = field(default_factory=set)
    used_tokens: set[tuple] = field(default_factory=set)
    receipts: set[str] = field(default_factory=set)
    stopped: str = ''

    def stop(self, message: str) -> QuestDecision:
        self.stopped = message
        return QuestDecision('stop', message)

    def _acknowledged(self, frame: QuestFrame) -> bool:
        action, before = self.pending, self.before
        if action is None or before is None or frame.quest_id != action.quest_id:
            return False
        if action.action in {'buy_scroll', 'buy_material'}:
            return (frame.item_id == action.item_id and frame.item_count > before.item_count
                    and before.gold-frame.gold == action.cost
                    and bool(frame.receipt) and frame.receipt not in self.receipts)
        if action.action in {'accept', 'use_scroll'}:
            return frame.quest_active and not before.quest_active
        if action.action == 'claim':
            return (frame.quest_complete and frame.reward_received and bool(frame.receipt)
                    and frame.receipt not in self.receipts)
        if action.action in {'gather', 'craft'}:
            return (frame.progress > before.progress and frame.total == before.total
                    or frame.item_id == action.item_id and frame.item_count > before.item_count)
        if action.action == 'deliver':
            return (frame.progress > before.progress and frame.total == before.total
                    or frame.quest_complete and not before.quest_complete)
        if action.action == 'fill':
            return frame.item_id == action.item_id and frame.filled_count > before.filled_count
        if action.action == 'repair':
            old, new = dict(before.tool_durability), dict(frame.tool_durability)
            return (bool(old) and new.keys() == old.keys()
                    and all(new[n] >= v for n, v in old.items())
                    and any(new[n] > v for n, v in old.items()))
        return frame.scope != before.scope and frame.stage != before.stage

    def decide(self, frame: QuestFrame, *, now: float, paused: bool = False) -> QuestDecision:
        if self.stopped:
            return QuestDecision('stop', self.stopped)
        if paused:
            return QuestDecision('wait', '已暂停')
        try:
            valid = frame.valid(now)
            hash(frame.owner)
        except (TypeError, ValueError, OverflowError):
            valid = False
        if not valid:
            return QuestDecision('wait', '等待当前任务与控件')
        if self.owner and frame.owner != self.owner:
            return self.stop('角色、进程或运行代已变化，任务已停止')
        if frame.mode != self.task.mode or frame.quest_id not in self.task.selected:
            return self.stop('当前任务不在本次选择范围内')
        if frame.sequence <= self.last_sequence or frame.sampled_at <= self.last_stamp:
            return QuestDecision('wait', '等待新的任务状态')
        self.owner, self.last_sequence, self.last_stamp = frame.owner, frame.sequence, frame.sampled_at
        if self.pending is not None:
            if self._acknowledged(frame):
                if self.pending.action in {'buy_scroll', 'buy_material'}:
                    self.spent += self.pending.cost
                if self.pending.action == 'claim':
                    self.completed.add(self.pending.quest_id)
                if frame.receipt:
                    self.receipts.add(frame.receipt)
                self.pending = None
                self.before = None
            elif now-self.pending_at > (600 if self.pending.action in {'gather', 'craft', 'repair'} else 60):
                return self.stop('上一操作未确认，保留预算并停止，不重复派发')
            else:
                return QuestDecision('wait', '等待上一操作的独立结果')
        if frame.quest_complete and frame.reward_received and frame.receipt:
            self.completed.add(frame.quest_id)
            self.receipts.add(frame.receipt)
        if self.completed == set(self.task.selected):
            return self.stop('所选任务已完成并领取')
        if frame.quest_id in self.completed:
            return QuestDecision('wait', '等待下一个所选任务')
        for action in _STEPS.get(frame.stage, ()):
            if action not in frame.controls:
                continue
            if action == 'repair' and not self.task.auto_repair:
                return self.stop('工具需要修理')
            if action in {'buy_scroll', 'buy_material'}:
                if (frame.item_id <= 0 or frame.npc_id <= 0 or frame.quoted_cost <= 0
                        or frame.quoted_cost > frame.gold
                        or self.spent+frame.quoted_cost > self.task.gold_budget):
                    return self.stop('购买条件未确认或超过金币预算')
            if action == 'claim' and not frame.quest_complete:
                return QuestDecision('wait', '等待任务完成')
            token = (*frame.owner, frame.quest_id, frame.scope, action, frame.item_id)
            if token in self.used_tokens:
                continue
            decision = QuestDecision(action, '推进所选任务', token, frame.quest_id,
                                     frame.item_id, frame.quoted_cost if action.startswith('buy_') else 0)
            self.used_tokens.add(token)
            self.pending, self.before, self.pending_at = decision, frame, now
            return decision
        return QuestDecision('wait', '等待可用的任务操作')
