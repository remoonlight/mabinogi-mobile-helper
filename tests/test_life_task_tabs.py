import tkinter as tk
from dataclasses import replace

import pytest

from mm_assist.life_plan import bar_ui, controller
from mm_assist.life_plan.recipes import RECIPES
from mm_assist.life_plan.task_ui import TASK_PAGES
from mm_assist.life_plan.tasks import LifeTask
from mm_assist.life_plan.types import LifeSnapshot, QueueSlot, ToolDurability


@pytest.fixture(scope='module')
def tk_root():
    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def panel(monkeypatch, tk_root):
    root = tk.Toplevel(tk_root)
    root.withdraw()
    controller.reset_controller_for_tests()
    calls = []
    monkeypatch.setattr(bar_ui, 'pump_thread_alive', lambda: False)
    monkeypatch.setattr(bar_ui, 'start_life_prepare', lambda *a, **kw: calls.append(kw) or True)
    monkeypatch.setattr('mm_assist.life_plan.cmd_file.consume_life_cmd', lambda **kw: '')
    monkeypatch.setattr('mm_assist.life_plan.execution_records.checkpoint', lambda: None)
    panes = bar_ui.attach_life_plan_controls(root, tk_mod=tk)
    yield root, panes, calls
    root.destroy()
    controller.reset_controller_for_tests()


def test_separate_task_tabs_follow_requested_business_order_without_starting_tasks(panel):
    root, panes, calls = panel
    main = panes.main_notebook
    assert [main.tab(tab, 'text') for tab in main.tabs()] == ['生活备料', '生活工具']
    assert [panes.notebook.tab(tab, 'text') for tab in panes.notebook.tabs()] == [label for _, label in TASK_PAGES]
    main.select(1)
    for page in panes.notebook.tabs():
        panes.notebook.select(page)
    root.update_idletasks()
    assert not calls


def test_gather_and_repair_buttons_send_exact_requests_through_original_lifecycle(panel, monkeypatch):
    root, panes, calls = panel
    panes.variables['gather_material'].set('樹液')
    panes.variables['gather_rounds'].set('3')
    panes.variables['gather_repair'].set(False)
    panes.buttons['gather_start'].invoke()
    assert calls[-1]['task'] == LifeTask('gather', material='樹液', rounds=3, auto_repair=False)
    panes.buttons['repair_start'].invoke()
    assert calls[-1]['task'] == LifeTask('repair')
    assert len(calls) == 2
    monkeypatch.setattr(bar_ui, 'pump_thread_alive', lambda: True)
    panes.buttons['gather_start'].invoke()
    assert len(calls) == 2
    assert '未能启动' in panes.status['gather'].get()


def test_workbench_filter_preserves_hidden_selection_and_selected_flags(panel):
    root, panes, calls = panel
    panes.variables['workbench_facility'].set('木材')
    panes._select_visible(True)
    wood = {name for name, recipe in RECIPES.items() if recipe.facility == 'wood'}
    assert panes.selected_recipes == wood
    panes.variables['workbench_facility'].set('布料')
    panes._select_visible(True)
    cloth = {name for name, recipe in RECIPES.items() if recipe.facility == 'cloth'}
    panes.variables['workbench_claim'].set(False)
    panes.variables['workbench_gather'].set(True)
    panes.buttons['workbench_start'].invoke()
    task = calls[-1]['task']
    assert set(task.recipes) == wood | cloth
    assert task.auto_feed and not task.auto_claim and task.auto_gather
    panes._select_visible(False)
    assert panes.selected_recipes == wood


def test_unwired_task_buttons_remain_disabled_and_never_dispatch(panel):
    root, panes, calls = panel
    keys = ('parttime_read', 'parttime_start',
            'noticeboard_read', 'noticeboard_start')
    for key in keys:
        assert panes.buttons[key].instate(('disabled',))
        panes.buttons[key].invoke()
    for key in ('parttime', 'noticeboard'):
        panes._submit(key)
    assert not calls
    assert all('尚未接入实机操作' in panes.status[key].get() for key in ('parttime', 'noticeboard'))


def test_fishing_start_uses_shared_lifecycle_and_shows_verified_statistics(panel):
    from mm_assist.life_plan.fishing import FishingLoop
    root, panes, calls = panel
    panes.variables['fishing_rounds'].set('2')
    panes.variables['fishing_foreground'].set(False)
    panes.buttons['fishing_start'].invoke()
    assert calls[-1]['task'] == LifeTask('fishing', rounds=2, foreground=False)
    loop = FishingLoop(completed=2, failed=1, caught={'鱼': 3}, occurrences={'鱼': 2})
    panes.refresh(controller.LifeController(task=calls[-1]['task'], fishing=loop, paused=True))
    table = panes.tables['fishing_loot']
    assert table.item(table.get_children()[0], 'values') == ('鱼', '3', '100.0%')
    assert '成功轮数：2' in panes.variables['fishing_counts'].get()
    assert '已暂停' in panes.status['fishing'].get()
    panes.variables['fishing_rounds'].set('abc')
    panes.buttons['fishing_start'].invoke()
    assert len(calls) == 1 and '整数' in panes.status['fishing'].get()


def test_fishing_loot_has_ten_rows_scrolls_and_sorts_by_numeric_occurrence(panel):
    from tkinter import font, ttk
    from mm_assist.life_plan.fishing import FishingLoop
    from mm_assist.platform.tk_layout import scaled
    root, panes, calls = panel
    assert 'fishing_export' not in panes.buttons and not hasattr(panes, '_export_fishing')
    loop = FishingLoop(completed=20,
        caught={f'物品{i}': 100-i for i in range(1, 15)},
        occurrences={f'物品{i}': i for i in range(1, 15)})
    panes.refresh(controller.LifeController(task=LifeTask('fishing'), fishing=loop))
    root.update_idletasks()
    tree = panes.tables['fishing_loot']
    assert int(tree['height']) == 10 and tree['yscrollcommand']
    assert tree.item(tree.get_children()[0], 'values') == ('物品14', '86', '70.0%')
    rates = [float(tree.item(i, 'values')[2][:-1]) for i in tree.get_children()]
    assert rates == sorted(rates, reverse=True)
    body = font.Font(root=tree, font=ttk.Style(tree).lookup(tree['style'], 'font'))
    assert tree.column('c0', 'width') == body.measure('中'*8)+scaled(tree, 8)
    assert not tree.column('c0', 'stretch')
    tree.yview_moveto(1)
    assert tree.yview()[0] > 0
    scroll = tree.yview()[0]
    loop.caught['物品1'] += 1
    panes.refresh(controller.LifeController(task=LifeTask('fishing'), fishing=loop))
    assert tree.yview()[0] == scroll and not calls


def test_fishing_page_keeps_only_requested_preparation_note(panel):
    root, panes, calls = panel
    def text(widget):
        result = []
        if 'text' in widget.keys():result.append(str(widget.cget('text')))
        for child in widget.winfo_children():result.extend(text(child))
        return result
    labels = text(panes.pages['fishing'])
    assert '在渔场前,保证大海在前方,隐藏宠物' in labels
    assert not any('最高级' in label or '切换专心' in label or '导出钓获' in label for label in labels)


def test_invalid_ui_requests_do_not_start_a_worker(panel):
    root, panes, calls = panel
    panes.variables['gather_rounds'].set('三次')
    panes.buttons['gather_start'].invoke()
    assert '整数' in panes.status['gather'].get()
    panes.buttons['workbench_start'].invoke()
    assert '至少选择' in panes.status['workbench'].get()
    assert not calls


def test_recent_snapshots_and_pause_are_displayed_without_turning_unknown_into_zero(panel):
    root, panes, calls = panel
    tree = panes.tables['recipes']
    wood_row = next(iid for iid, name in panes._recipe_rows.items() if name == '木材')
    assert tree.set(wood_row, 'c2') == '未读取'
    snap = LifeSnapshot(True, items={'原木': 20}, tools=(ToolDurability('斧头', .5, 100),),
                        facilities={'wood': (QueueSlot('木材', True),)})
    state = controller.LifeController(task=LifeTask('gather', material='樹液', rounds=3),
        paused=True, task_completed=1, snapshot=snap, current_action='已暂停')
    panes.refresh(state)
    assert tree.set(wood_row, 'c2') == '2批'
    tree.focus(wood_row)
    panes._show_materials()
    assert '原木：每批10／背包20' in panes.variables['workbench_materials'].get()
    assert '已暂停' in panes.status['gather'].get() and '目标3轮' in panes.status['gather'].get()
    tools = panes.tables['tools']
    assert tools.item(tools.get_children()[0], 'values') == ('斧头', '0.5／100', '低耐久')
    panes.refresh(replace(state, snapshot=LifeSnapshot(False)))
    assert tree.set(wood_row, 'c2') == '未读取'
    assert not tools.get_children()
    assert not calls


def test_shared_pause_remains_outside_both_main_tabs(panel):
    root, panes, calls = panel
    main_parent = panes.main_notebook.master
    buttons = [widget for frame in main_parent.winfo_children() for widget in frame.winfo_children()
               if isinstance(widget, tk.Button)]
    pause = next(button for button in buttons if button.cget('text') == '暂停')
    panes.main_notebook.select(1)
    panes.notebook.select(panes.pages['workbench'])
    pause.invoke()
    assert controller.get_controller().paused
    assert not controller.get_controller().running
    assert not calls
    assert pause.master.master == main_parent
