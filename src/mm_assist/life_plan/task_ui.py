from __future__ import annotations

import tkinter as tk
from tkinter import font, ttk

from mm_assist.life_plan.recipes import GATHER_NODE, RECIPES
from mm_assist.life_plan.tasks import LifeTask
from mm_assist.life_plan.types import DURABILITY_REPAIR_BELOW
from mm_assist.platform.tk_layout import FONT_FAMILY, configure_table, scaled, scrollable_page


TASK_PAGES = (
    ('fishing', '钓鱼'), ('parttime', '兼职'), ('noticeboard', '任务布告栏'),
    ('gather', '采集'), ('workbench', '加工与领取'), ('repair', '工具修理'),
)
FACILITIES = {'全部工作台': '', '金属': 'metal', '木材': 'wood', '布料': 'cloth',
              '药品': 'medicine', '食材': 'food'}


class LifeTaskPanels:
    def __init__(self, parent, *, start):
        self.start = start
        self.notebook = ttk.Notebook(parent)
        self.notebook.pack(fill='both', expand=True)
        self.pages, self.status, self.variables, self.buttons, self.tables = {}, {}, {}, {}, {}
        self.selected_recipes: set[str] = set()
        self.snapshot = None
        self._last_mode = None
        self._recipe_rows = {f'r{index}': name for index, name in enumerate(RECIPES)}
        for key, title in TASK_PAGES:
            outer, page = scrollable_page(self.notebook)
            self.notebook.add(outer, text=title)
            self.pages[key] = outer
            self.status[key] = tk.StringVar(master=page, value='未开始')
            getattr(self, '_build_' + key)(page)
            ttk.Separator(page).pack(fill='x', pady=(8, 4))
            ttk.Label(page, textvariable=self.status[key], wraplength=620).pack(anchor='w')

    def _variable(self, key, value):
        kind = tk.BooleanVar if type(value) is bool else tk.StringVar
        result = kind(master=self.notebook, value=value)
        self.variables[key] = result
        return result

    def _workflow(self, page, title, steps):
        ttk.Label(page, text=title, font=(FONT_FAMILY, 10, 'bold')).pack(anchor='w')
        ttk.Label(page, text=steps, wraplength=620).pack(anchor='w', pady=(3, 8))

    def _entry(self, page, text, key, value):
        row = ttk.Frame(page)
        row.pack(fill='x', pady=3)
        ttk.Label(row, text=text, width=24).pack(side='left')
        entry = ttk.Entry(row, textvariable=self._variable(key, value), width=18)
        entry.pack(side='left', fill='x', expand=True)
        return entry

    def _check(self, page, text, key, value):
        check = ttk.Checkbutton(page, text=text, variable=self._variable(key, value))
        check.pack(anchor='w', pady=2)
        return check

    def _button(self, page, text, key, command=None, *, enabled=True):
        button = ttk.Button(page, text=text, command=command, state='normal' if enabled else 'disabled')
        button.pack(anchor='w', pady=(6, 2))
        self.buttons[key] = button
        return button

    def _table(self, page, key, headings, *, height=5):
        frame = ttk.Frame(page)
        frame.pack(fill='both', expand=True, pady=4)
        columns = tuple(f'c{index}' for index in range(len(headings)))
        table = ttk.Treeview(frame, columns=columns, show='headings', height=height, selectmode='browse')
        for column, heading in zip(columns, headings):
            table.heading(column, text=heading)
            table.column(column, width=125, minwidth=45, stretch=True)
        scrollbar = ttk.Scrollbar(frame, orient='vertical', command=table.yview)
        horizontal = ttk.Scrollbar(frame, orient='horizontal', command=table.xview)
        table.configure(yscrollcommand=scrollbar.set, xscrollcommand=horizontal.set)
        table.grid(row=0, column=0, sticky='nsew')
        scrollbar.grid(row=0, column=1, sticky='ns')
        horizontal.grid(row=1, column=0, sticky='ew')
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        configure_table(table)
        self.tables[key] = table
        return table

    def _pending(self, key):
        self.status[key].set('尚未接入实机操作，待界面采证后启用。')

    def _build_fishing(self, page):
        ttk.Label(page, text='自动钓鱼', font=(FONT_FAMILY, 10, 'bold')).pack(anchor='w')
        ttk.Label(page, text='在渔场前,保证大海在前方,隐藏宠物', wraplength=620).pack(anchor='w', pady=(3, 8))
        self._entry(page, '钓获次数（0＝不限）', 'fishing_rounds', '0')
        self._check(page, '操作前切回游戏', 'fishing_foreground', True)
        self._button(page, '开始钓鱼', 'fishing_start', lambda: self._submit('fishing'))
        ttk.Label(page, textvariable=self._variable('fishing_counts', '成功轮数：0　失败／超时：0　已核对钓获：0')).pack(anchor='w', pady=5)
        table = self._table(page, 'fishing_loot', ('钓获物', '数量', '实测出现率'), height=10)
        table.master.pack_configure(fill='x', expand=False)
        self._size_fishing_table()
        self.fishing_stats = None
        self.status['fishing'].set('未开始')

    def _size_fishing_table(self):
        table = self.tables['fishing_loot']
        body = font.Font(root=table, font=ttk.Style(table).lookup(table['style'], 'font') or 'TkDefaultFont')
        width = body.measure('中'*8)+scaled(table, 8)
        table.column('c0', width=width, minwidth=width, stretch=False)

    def _build_parttime(self, page):
        self._workflow(page, '自动兼职', '读取本轮全部兼职 → 接取 → 完成目标 → 交付 → 领取奖励，全部完成后停止')
        self._button(page, '读取兼职清单', 'parttime_read', enabled=False)
        self._table(page, 'parttime', ('兼职任务', '目标进度', '状态'))
        self._check(page, '采集工具耐久不足时自动修理', 'parttime_repair', True)
        self._button(page, '完成全部兼职', 'parttime_start', enabled=False)
        self._pending('parttime')

    def _build_noticeboard(self, page):
        self._workflow(page, '自动任务布告栏', '前往布告栏 → 购买可用任务卷轴 → 使用 → 完成任务 → 交付并领奖')
        self._entry(page, '购买金币预算', 'noticeboard_budget', '0')
        ttk.Label(page, text='预算为0时不购买；仅处理已确认的任务和报价。', wraplength=620).pack(anchor='w')
        self._button(page, '读取布告栏任务', 'noticeboard_read', enabled=False)
        self._table(page, 'noticeboard', ('任务／卷轴', '购买条件', '完成状态'))
        self._check(page, '采集工具耐久不足时自动修理', 'noticeboard_repair', True)
        self._button(page, '购买并完成所选任务', 'noticeboard_start', enabled=False)
        self._pending('noticeboard')

    def _build_gather(self, page):
        self._workflow(page, '自动采集', '选择材料 → 确认获得方式 → 设置循环次数 → 采集 → 核对材料净增')
        row = ttk.Frame(page)
        row.pack(fill='x', pady=3)
        ttk.Label(row, text='采集材料', width=24).pack(side='left')
        material = self._variable('gather_material', next(iter(GATHER_NODE), ''))
        ttk.Combobox(row, textvariable=material, values=sorted(GATHER_NODE)).pack(side='left', fill='x', expand=True)
        source = self._variable('gather_source', '')
        ttk.Label(page, textvariable=source, wraplength=620).pack(anchor='w', pady=4)

        def show_source(*_):
            skill, detail = GATHER_NODE.get(material.get().strip(), ('', ''))
            source.set(f'登记来源：{skill}／{detail}' if skill else '开始时从游戏中确认可用获得方式。')

        material.trace_add('write', show_source)
        show_source()
        self._entry(page, '循环次数（0＝不限）', 'gather_rounds', '0')
        self._check(page, '低耐久时自动修理并接续采集', 'gather_repair', True)
        self._button(page, '开始循环采集', 'gather_start', lambda: self._submit('gather'))

    def _build_workbench(self, page):
        self._workflow(page, '自动加工与领取', '筛选工作台 → 勾选配方 → 核对材料 → 加工／领取 → 缺料时按设置补料')
        filters = ttk.Frame(page)
        filters.pack(fill='x')
        facility = self._variable('workbench_facility', '全部工作台')
        ttk.Combobox(filters, textvariable=facility, values=tuple(FACILITIES), state='readonly', width=16).pack(side='left')
        ttk.Checkbutton(filters, text='只看已勾选', variable=self._variable('workbench_selected_only', False),
                        command=self._render_recipes).pack(side='left', padx=8)
        facility.trace_add('write', lambda *_: self._render_recipes())
        table = self._table(page, 'recipes', ('选用', '配方', '最近背包材料可做'), height=6)
        table.column('c0', width=scaled(table, 45), stretch=False)
        table.bind('<Button-1>', self._recipe_click)
        table.bind('<space>', lambda event: self._toggle_recipe(table.focus()))
        table.bind('<<TreeviewSelect>>', lambda event: self._show_materials())
        ttk.Label(page, textvariable=self._variable('workbench_materials', '选择配方可查看每批材料与背包数量。'),
                  wraplength=620).pack(anchor='w', pady=2)
        select_row = ttk.Frame(page)
        select_row.pack(fill='x')
        ttk.Button(select_row, text='全选此列表', command=lambda: self._select_visible(True)).pack(side='left')
        ttk.Button(select_row, text='取消此列表', command=lambda: self._select_visible(False)).pack(side='left', padx=4)
        ttk.Label(select_row, textvariable=self._variable('workbench_selected_count', '已勾选0项')).pack(side='right')
        options = ttk.Frame(page)
        options.pack(fill='x', pady=3)
        for text, key, default in (('自动领取', 'workbench_claim', True), ('自动加工', 'workbench_feed', True),
                                   ('缺料采集', 'workbench_gather', False), ('低耐久自动修理', 'workbench_repair', True)):
            ttk.Checkbutton(options, text=text, variable=self._variable(key, default)).pack(side='left', padx=(0, 10))
        self._button(page, '开始加工与领取', 'workbench_start', lambda: self._submit('workbench'))
        ttk.Label(page, text='加工进度（最近快照）').pack(anchor='w', pady=(5, 0))
        self._table(page, 'queues', ('工作台', '加工品', '状态／剩余时间'), height=2)
        self._render_recipes()

    def _build_repair(self, page):
        self._workflow(page, '工具修理', '读取已装备工具耐久 → 前往铁匠 → 全部修理 → 核对耐久回升')
        ttk.Label(page, text='工具已满耐久时直接结束；普通采集和工作台也可按设置插入修理。', wraplength=620).pack(anchor='w')
        self._table(page, 'tools', ('工具', '当前／最大耐久', '状态'))
        self._button(page, '修理全部工具', 'repair_start', lambda: self._submit('repair'))

    def _render_recipes(self):
        table = self.tables['recipes']
        focused, scroll = table.focus(), table.yview()[0]
        rows = table.get_children()
        if rows:
            table.delete(*rows)
        facility = FACILITIES[self.variables['workbench_facility'].get()]
        selected_only = self.variables['workbench_selected_only'].get()
        known = self.snapshot is not None and self.snapshot.ok
        for iid, name in self._recipe_rows.items():
            recipe = RECIPES[name]
            if facility and recipe.facility != facility or selected_only and name not in self.selected_recipes:
                continue
            batches = min(self.snapshot.items.get(mat, 0)//count for mat, count in recipe.inputs.items()) if known else None
            table.insert('', 'end', iid=iid, values=('☑' if name in self.selected_recipes else '☐', name,
                                                   f'{batches}批' if batches is not None else '未读取'))
        if focused and table.exists(focused):
            table.focus(focused)
            table.selection_set(focused)
        table.yview_moveto(scroll)
        self.variables['workbench_selected_count'].set(f'已勾选{len(self.selected_recipes)}项')
        configure_table(table)
        self._show_materials()

    def _show_materials(self):
        name = self._recipe_rows.get(self.tables['recipes'].focus())
        if name is None:
            self.variables['workbench_materials'].set('选择配方可查看每批材料与背包数量。')
            return
        known = self.snapshot is not None and self.snapshot.ok
        parts = [f'{material}：每批{count}／背包{self.snapshot.items.get(material, 0) if known else "未读取"}'
                 for material, count in RECIPES[name].inputs.items()]
        self.variables['workbench_materials'].set(f'{name}　'+'；'.join(parts))

    def _recipe_click(self, event):
        table = self.tables['recipes']
        if table.identify_region(event.x, event.y) == 'cell' and table.identify_column(event.x) == '#1':
            return self._toggle_recipe(table.identify_row(event.y))

    def _toggle_recipe(self, iid):
        name = self._recipe_rows.get(iid)
        if name is not None:
            if name in self.selected_recipes:
                self.selected_recipes.remove(name)
            else:
                self.selected_recipes.add(name)
            self._render_recipes()
        return 'break'

    def _select_visible(self, selected):
        names = {self._recipe_rows[iid] for iid in self.tables['recipes'].get_children()}
        if selected:
            self.selected_recipes.update(names)
        else:
            self.selected_recipes.difference_update(names)
        self._render_recipes()

    def _submit(self, mode):
        if mode not in {'gather', 'workbench', 'repair', 'fishing'}:
            if mode in self.status:
                self._pending(mode)
            return
        get = lambda key: self.variables[key].get()
        try:
            if mode == 'fishing':
                try:
                    rounds = int(get('fishing_rounds'))
                except ValueError:
                    raise ValueError('钓获次数须为0～9999的整数') from None
                task = LifeTask('fishing', rounds=rounds, foreground=get('fishing_foreground'))
            elif mode == 'gather':
                try:
                    rounds = int(get('gather_rounds'))
                except ValueError:
                    raise ValueError('循环次数须为0～9999的整数') from None
                task = LifeTask(mode, material=get('gather_material').strip(), rounds=rounds,
                                auto_repair=get('gather_repair'))
            elif mode == 'workbench':
                task = LifeTask(mode, recipes=tuple(name for name in RECIPES if name in self.selected_recipes),
                    auto_claim=get('workbench_claim'), auto_feed=get('workbench_feed'),
                    auto_gather=get('workbench_gather'), auto_repair=get('workbench_repair'))
            else:
                task = LifeTask('repair')
            accepted = self.start(task)
            self.status[mode].set('准备中，将重新读取本次任务所需数据。' if accepted is not False
                                  else '未能启动，请查看上方状态。')
        except (ValueError, TypeError) as exc:
            self.status[mode].set(str(exc))

    def refresh(self, state):
        loop = state.fishing
        if loop is not None:
            stats = {'completed': loop.completed, 'failed': loop.failed, 'caught': dict(loop.caught),
                     'occurrences': dict(loop.occurrences)}
            if stats != self.fishing_stats:
                self.fishing_stats = stats
                self.variables['fishing_counts'].set(f'成功轮数：{loop.completed}　失败／超时：{loop.failed}　已核对钓获：{sum(loop.caught.values())}')
                table = self.tables['fishing_loot']
                scroll = table.yview()[0]
                if table.get_children():table.delete(*table.get_children())
                for name, count in sorted(loop.caught.items(), key=lambda row: (-loop.occurrences.get(row[0], 0), row[0])):
                    chance = f'{100*loop.occurrences.get(name, 0)/loop.completed:.1f}%' if loop.completed else '—'
                    table.insert('', 'end', values=(name, count, chance))
                configure_table(table)
                self._size_fishing_table()
                table.yview_moveto(scroll)
        task = state.task
        mode = task.mode if task is not None else None
        if self._last_mode != mode and self._last_mode in {'gather', 'workbench', 'repair', 'fishing'}:
            self.status[self._last_mode].set('未运行')
        self._last_mode = mode
        if mode in {'gather', 'workbench', 'repair', 'fishing'}:
            progress = f'已完成{state.task_completed}轮' if mode == 'gather' else ''
            if mode == 'gather' and task.rounds:
                progress += f'／目标{task.rounds}轮'
            label = '已暂停' if state.paused else '准备中' if state.preparing else '运行中' if state.running else '已结束'
            self.status[mode].set('　'.join(text for text in (label, progress, state.current_action) if text))
        if state.snapshot is self.snapshot:
            return
        self.snapshot = state.snapshot
        self._render_recipes()
        for key in ('queues', 'tools'):
            rows = self.tables[key].get_children()
            if rows:
                self.tables[key].delete(*rows)
        snap = self.snapshot
        if snap is None or not snap.ok:
            return
        facility_labels = {value: key for key, value in FACILITIES.items() if value}
        for facility, slots in snap.facilities.items():
            for slot in slots:
                status = '已完成' if slot.done else f'剩余{max(0, int(slot.remain_s))}秒' if slot.remain_s is not None else '加工中（时间未读）'
                self.tables['queues'].insert('', 'end', values=(facility_labels.get(facility, facility), slot.recipe, status))
        if 'tools_unreadable' not in snap.error:
            for tool in snap.tools:
                text = f'{tool.durability:g}／{tool.max_durability:g}' if tool.max_durability > 0 else f'{tool.durability:g}／未读'
                self.tables['tools'].insert('', 'end', values=(tool.name, text,
                    '低耐久' if tool.durability < DURABILITY_REPAIR_BELOW else '可用'))
        for key in ('queues', 'tools'):
            configure_table(self.tables[key])
