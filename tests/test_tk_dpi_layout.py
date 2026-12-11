import tkinter as tk
from tkinter import ttk, font

import pytest

from mm_assist.life_plan import task_ui, execution_records
from mm_assist.platform.tk_layout import configure_table, configure_fonts, scaled


@pytest.fixture(scope="module")
def root():
    window = tk.Tk()
    window.withdraw()
    configure_fonts(window)
    yield window
    window.destroy()


@pytest.fixture(autouse=True)
def cleanup(root):
    yield
    for child in root.winfo_children():
        child.destroy()


def apply_scale(root, scale):
    root.tk.call('tk','scaling',scale*96/72)
    for name in ('TkDefaultFont','TkHeadingFont','TkTextFont'):
        current = font.nametofont(name,root=root)
        current.configure(size=current.cget('size'))


@pytest.mark.parametrize('scale', [1, 1.5, 2])
def test_fishing_loot_keeps_eight_character_width_at_each_scale(root, scale):
    from mm_assist.life_plan import controller
    from mm_assist.life_plan.fishing import FishingLoop
    from mm_assist.life_plan.tasks import LifeTask
    apply_scale(root, scale)
    panes = task_ui.LifeTaskPanels(root, start=lambda *a: pytest.fail('layout must not start tasks'))
    name = '这是一段超过八个中文字的钓获物名称'
    loop = FishingLoop(completed=1, caught={name: 1}, occurrences={name: 1})
    panes.refresh(controller.LifeController(task=LifeTask('fishing'), fishing=loop))
    tree = panes.tables['fishing_loot']
    body = font.Font(root=tree, font=ttk.Style(tree).lookup(tree['style'], 'font'))
    assert int(tree['height']) == 10 and tree['yscrollcommand']
    assert tree.column('c0', 'width') == tree.column('c0', 'minwidth') == body.measure('中'*8)+scaled(tree,8)
    assert not tree.column('c0', 'stretch')


@pytest.mark.parametrize('scale',[1,1.5,2])
def test_recipe_rows_headers_and_long_names_fit_scaled_fonts(root,scale):
    apply_scale(root,scale)
    panes = task_ui.LifeTaskPanels(root,start=lambda *a:pytest.fail('layout must not start tasks'))
    root.update_idletasks()
    tree = panes.tables['recipes']
    style = ttk.Style(tree)
    style_name = tree['style'] or 'Treeview'
    body = font.Font(root=tree,font=style.lookup(style_name,'font'))
    heading = font.Font(root=tree,font=style.lookup(style_name+'.Heading','font'))
    assert body.actual('family') in ('Microsoft YaHei', '微软雅黑')
    assert heading.actual('family') in ('Microsoft YaHei', '微软雅黑')
    rowheight = style.lookup(style_name,'rowheight')
    if rowheight:
        assert int(rowheight) >= body.metrics('linespace')+scaled(tree,8)
    assert tree.winfo_reqheight() >= int(tree['height'])*body.metrics('linespace')
    for column in tree['columns']:
        assert tree.column(column,'minwidth') >= heading.measure(tree.heading(column,'text'))
    longest = max((body.measure(name) for name in panes._recipe_rows.values()))
    assert tree.column('c1','width') >= longest
    assert tree.column('c1','minwidth') >= longest
    assert tree['xscrollcommand'] and tree['yscrollcommand']
    assert all(any(isinstance(w,tk.Canvas) for w in page.winfo_children()) for page in panes.pages.values())
    widths = [tree.column(c,'width') for c in tree['columns']]
    configure_table(tree)
    assert widths == [tree.column(c,'width') for c in tree['columns']]


@pytest.mark.parametrize('scale',[1,1.5,2])
def test_records_dialog_fits_screen_and_uses_readable_rows(root,monkeypatch,scale):
    apply_scale(root,scale)
    original = tk.Toplevel
    windows = []
    def hidden(*a,**k):
        win = original(*a,**k)
        win.withdraw()
        windows.append(win)
        return win
    monkeypatch.setattr(tk,'Toplevel',hidden)
    monkeypatch.setattr(execution_records,'_get',lambda:None)
    execution_records.show_records(root)
    win, = windows
    root.update_idletasks()
    def descendants(widget):
        for child in widget.winfo_children():
            yield child
            yield from descendants(child)
    tree, = (child for child in descendants(win) if isinstance(child,ttk.Treeview))
    style = ttk.Style(tree)
    style_name = tree['style'] or 'Treeview'
    body = font.Font(root=tree,font=style.lookup(style_name,'font'))
    rowheight = style.lookup(style_name,'rowheight')
    if rowheight:
        assert int(rowheight) >= body.metrics('linespace')+scaled(tree,8)
    assert tree.winfo_reqheight() >= int(tree['height'])*body.metrics('linespace')
    width,height = map(int,win.geometry().split('+')[0].split('x'))
    assert width <= win.winfo_screenwidth() and height <= win.winfo_screenheight()
    assert width == min(scaled(win,1000),win.winfo_screenwidth()-scaled(win,32)*2)
    assert tree['xscrollcommand'] and tree['yscrollcommand']
