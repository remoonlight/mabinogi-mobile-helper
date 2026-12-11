from __future__ import annotations

import tkinter as tk
from tkinter import font, ttk

FONT_FAMILY = 'Microsoft YaHei'


def configure_fonts(root):
    for name in font.names(root=root):
        font.nametofont(name, root=root).configure(family=FONT_FAMILY)
    root.option_add('*Font', 'TkDefaultFont')
    ttk.Style(root).configure('.', font='TkDefaultFont')


def scaled(widget, value):
    return round(value * float(widget.winfo_fpixels('1i')) / 96)


def configure_table(tree):
    style = ttk.Style(tree)
    body_spec = style.lookup('Treeview', 'font') or 'TkDefaultFont'
    heading_spec = style.lookup('Treeview.Heading', 'font') or 'TkHeadingFont'
    body = font.Font(root=tree, font=body_spec)
    heading = font.Font(root=tree, font=heading_spec)
    padding = max(4, scaled(tree, 4))
    style.configure('MmAssist.Treeview', font=body_spec, rowheight=body.metrics('linespace')+padding*2)
    style.configure('MmAssist.Treeview.Heading', font=heading_spec, padding=(padding, padding))
    tree.configure(style='MmAssist.Treeview')
    scale = float(tree.winfo_fpixels('1i')) / 96
    ratio = scale / getattr(tree, '_layout_scale', 1.0)
    rows = [tree.item(iid, 'values') for iid in tree.get_children()]
    for index, column in enumerate(tree['columns']):
        content = max((body.measure(str(row[index])) for row in rows if len(row) > index), default=0)
        minimum = max(round(tree.column(column, 'minwidth')*ratio),
                      heading.measure(tree.heading(column, 'text'))+padding*2, content+padding*2)
        tree.column(column, minwidth=minimum,
                    width=max(minimum, round(tree.column(column, 'width')*ratio), content+padding*2))
    tree._layout_scale = scale


def fit_dialog(window, width, height):
    margin = scaled(window, 32)
    available_width = max(240, window.winfo_screenwidth()-margin*2)
    available_height = max(240, window.winfo_screenheight()-margin*2)
    width = min(scaled(window, width), available_width)
    height = min(scaled(window, height), available_height)
    window.geometry(f'{width}x{height}')
    window.minsize(min(width, scaled(window, 480)), min(height, scaled(window, 320)))


def scrollable_page(parent):
    page = ttk.Frame(parent)
    height = min(scaled(parent, 420), round(parent.winfo_screenheight()*.45))
    canvas = tk.Canvas(page, highlightthickness=0, width=scaled(parent, 620), height=height)
    content = ttk.Frame(canvas, padding=scaled(parent, 8))
    item = canvas.create_window(0, 0, window=content, anchor='nw')
    vertical = ttk.Scrollbar(page, orient='vertical', command=canvas.yview)
    horizontal = ttk.Scrollbar(page, orient='horizontal', command=canvas.xview)
    canvas.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    canvas.grid(row=0, column=0, sticky='nsew')
    vertical.grid(row=0, column=1, sticky='ns')
    horizontal.grid(row=1, column=0, sticky='ew')
    page.rowconfigure(0, weight=1)
    page.columnconfigure(0, weight=1)
    content.bind('<Configure>', lambda event: canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.bind('<Configure>', lambda event:
                canvas.itemconfigure(item, width=max(event.width, content.winfo_reqwidth())))
    return page, content
