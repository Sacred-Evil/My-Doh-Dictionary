# -*- coding: utf-8 -*-
"""自绘下拉选择控件（触发框 + 圆角弹层 + 胶囊滚动条）。

替代 ttk.Combobox：原生 listbox 是系统方框风格、单行文本会截断、滚动条也很原始。
这里用 Canvas 完全自绘：每项两行（主文字如 IP/域名 + 说明如地区·名称），
右侧可显示延迟；弹层加宽；右侧滚动条是胶囊滑块。
"""
import tkinter as tk

from fonts import ui as F
from theme import Motion, draw_round_rect, mix, round_window
from widgets import text_width


def fit_text(text, font, max_w):
    """文本超出可用宽度时截断并加省略号，避免压到右侧箭头/延迟数字。"""
    text = text or ''
    if not text or max_w <= 0:
        return ''
    if text_width(text, font) <= max_w:
        return text
    ell = '…'
    ew = text_width(ell, font)
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if text_width(text[:mid], font) + ew <= max_w:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + ell


class RoundedSelect(tk.Canvas):
    ROW_H = 46
    PAD = 8

    def __init__(self, master, c, *, outer, field, field_hover, width=260, height=40,
                 radius=12, placeholder='', on_change=None):
        super().__init__(master, bg=outer, highlightthickness=0, bd=0,
                         width=width, height=height)
        self.c = c
        self._outer = outer
        self._field = field
        self._field_hover = field_hover
        self._radius = radius
        self._placeholder = placeholder
        self._items = []
        self._value = ''
        self._on_change = on_change
        self._popup = None
        self._hover = False
        self._popup_open = False
        self.configure(cursor='hand2')
        self._motion = Motion(self, self._paint)
        self._motion.set('hover', 0.0)
        self.bind('<Configure>', lambda e: self._paint())
        self.bind('<Enter>', lambda e: self._hover_set(True))
        self.bind('<Leave>', lambda e: self._hover_set(False))
        self.bind('<Button-1>', lambda e: self.open())
        self.bind('<Destroy>', self._on_destroy)

    # ---------- 数据接口 ----------
    def set_options(self, options):
        self._items = list(options or [])
        self._paint()

    def get(self):
        return self._value

    def has_value(self, value):
        """当前选项列表里是否存在该值（用于主题/语言重建后恢复未落盘的选择）。"""
        return any(opt.get('value', '') == value for opt in self._items)

    def set(self, value, notify=False):
        value = value if value is not None else ''
        if value != self._value:
            self._value = value
            self._paint()
            if notify and self._on_change:
                self._on_change(value)

    def _current(self):
        for opt in self._items:
            if opt.get('value', '') == self._value:
                return opt
        return None

    # ---------- 绘制 ----------
    def _hover_target(self):
        return 1.0 if (self._hover or self._popup_open) else 0.0

    def _hover_set(self, v):
        if self._hover == v:
            return
        self._hover = v
        self._motion.to('hover', self._hover_target(), 130)

    def _paint(self):
        try:
            if not self.winfo_exists():
                return
            w, h = self.winfo_width(), self.winfo_height()
        except Exception:
            return
        if w < 2 or h < 2:
            return
        c = self.c
        self.delete('all')
        ht = self._motion.get('hover')
        bg = mix(self._field, self._field_hover, ht)
        draw_round_rect(self, 0, 0, w - 1, h - 1, self._radius, bg)
        opt = self._current()
        if opt is not None:
            sub = opt.get('sub', '')
            right = opt.get('right')
            right_w = (text_width(right, F(9, 'bold')) + 10) if right else 0
            max_w = w - 14 - 24 - right_w
            if sub:
                self.create_text(14, h // 2 - 8,
                                 text=fit_text(opt.get('title', ''), F(10, 'bold'), max_w),
                                 anchor='w', fill=c['on_surface'], font=F(10, 'bold'))
                self.create_text(14, h // 2 + 8, text=fit_text(sub, F(8), max_w), anchor='w',
                                 fill=c['on_variant'], font=F(8))
            else:
                self.create_text(14, h // 2,
                                 text=fit_text(opt.get('title', ''), F(10, 'bold'), max_w),
                                 anchor='w', fill=c['on_surface'], font=F(10, 'bold'))
            if right:
                self.create_text(w - 30, h // 2 + 1, text=right, anchor='e',
                                 fill=opt.get('right_color') or c['on_variant'],
                                 font=F(9, 'bold'))
        else:
            self.create_text(14, h // 2, text=self._placeholder or '', anchor='w',
                             fill=c['on_variant'], font=F(9))
        self.create_text(w - 14, h // 2, text='▴' if self._popup_open else '▾',
                         anchor='center',
                         fill=mix(c['on_variant'], c['primary'], ht),
                         font=F(10, 'bold'))

    # ---------- 弹层 ----------
    def open(self):
        if self._popup is not None or not self._items:
            return
        self._popup_open = True
        self._popup = _DropdownPopup(self, self._items, self._value, self.c)
        self._motion.to('hover', 1.0, 110)
        self._paint()

    def _choose(self, value):
        self._popup = None
        self._popup_open = False
        self._value = value
        self._motion.to('hover', self._hover_target(), 140)
        self._paint()
        if self._on_change:
            self._on_change(value)

    def _closed(self):
        self._popup = None
        self._popup_open = False
        try:
            self._motion.to('hover', self._hover_target(), 140)
            self._paint()
        except Exception:
            pass

    def _on_destroy(self, e):
        if e.widget is self and self._popup is not None:
            self._popup.close()


class _DropdownPopup:
    """下拉弹层（无边框圆角 Toplevel + Canvas 自绘全部内容）。"""

    def __init__(self, owner, options, current, c):
        self.owner = owner
        self.options = options
        self.current = current
        self.c = c
        self.row_h = RoundedSelect.ROW_H
        self.pad = RoundedSelect.PAD
        self.hover = -1
        self.offset = 0
        self.dragging = False
        self.closed = False
        self._root_bind = None

        n = max(1, len(options))
        content_h = self.pad * 2 + self.row_h * n
        self.pw = max(owner.winfo_width() + 80, 400)
        sw = owner.winfo_screenwidth()
        if self.pw > sw - 16:
            self.pw = sw - 16
        self.ph = min(content_h, 320)
        self.max_off = max(0, content_h - self.ph)
        self.scroll_w = 16 if self.max_off else 0

        self.top = tk.Toplevel(owner)
        self.top.overrideredirect(True)
        try:
            self.top.attributes('-topmost', True)
        except Exception:
            pass
        self.top.configure(bg=c['container'])
        self.canvas = tk.Canvas(self.top, bg=c['container'], highlightthickness=0, bd=0)
        self.canvas.pack(fill='both', expand=True)
        self._position()
        self.top.geometry('%dx%d+%d+%d' % (self.pw, self.ph, self.x, self.y))

        self.canvas.bind('<Motion>', self._on_motion)
        self.canvas.bind('<ButtonPress-1>', self._on_press)
        self.canvas.bind('<B1-Motion>', self._on_drag)
        self.canvas.bind('<ButtonRelease-1>', self._on_release)
        self.canvas.bind('<MouseWheel>', self._on_wheel)
        self.canvas.bind('<Button-4>', lambda e: self._wheel(-1))
        self.canvas.bind('<Button-5>', lambda e: self._wheel(1))
        self.top.bind('<Escape>', lambda e: self.close())
        self.top.bind('<Return>', self._on_return)
        self.top.bind('<Up>', lambda e: self._move(-1))
        self.top.bind('<Down>', lambda e: self._move(1))
        self.top.bind('<FocusOut>', self._on_focus_out)
        self._paint()
        self.top.lift()
        try:
            self.top.focus_force()
        except Exception:
            pass
        self.top.after(1, self._post_open)

    def _position(self):
        ox, oy = self.owner.winfo_rootx(), self.owner.winfo_rooty()
        oh = self.owner.winfo_height()
        sw, sh = self.owner.winfo_screenwidth(), self.owner.winfo_screenheight()
        sx = ox
        sy = oy + oh + 3
        if sy + self.ph > sh - 8:
            sy = oy - self.ph - 3
        if sy < 8:
            sy = 8
        if sx + self.pw > sw - 8:
            sx = sw - self.pw - 8
        if sx < 8:
            sx = 8
        self.x, self.y = sx, sy

    def _post_open(self):
        if self.closed:
            return
        round_window(self.top, 14)
        try:
            root = self.owner.winfo_toplevel()
            self._root_bind = root.bind('<Button-1>', self._on_root_click, add='+')
        except Exception:
            self._root_bind = None

    # ---------- 绘制 ----------
    def _paint(self):
        if self.closed:
            return
        cv = self.canvas
        cv.delete('all')
        c = self.c
        w, h = self.pw, self.ph
        draw_round_rect(cv, 0, 0, w - 1, h - 1, 14, c['container'],
                        outline=c['outline_variant'])
        right_edge = w - self.scroll_w - 8
        if not self.options:
            cv.create_text(w // 2, h // 2, text='—', fill=c['on_variant'],
                           font=F(10))
            return
        for i, opt in enumerate(self.options):
            y = self.pad + i * self.row_h - self.offset
            if y + self.row_h < 0 or y > h:
                continue
            if i == self.hover:
                draw_round_rect(cv, 5, y + 2, right_edge + 2, y + self.row_h - 2, 10, c['high'])
            sel = opt.get('value', '') == self.current
            if sel:
                draw_round_rect(cv, 6, y + 12, 9, y + self.row_h - 12, 1, c['primary'])
            cv.create_text(17, y + 15, text=opt.get('title', ''), anchor='w',
                           fill=c['primary'] if sel else c['on_surface'],
                           font=F(10, 'bold'))
            if opt.get('sub'):
                cv.create_text(17, y + 32, text=opt.get('sub', ''), anchor='w',
                               fill=c['on_variant'], font=F(8))
            right = opt.get('right')
            if right:
                cv.create_text(right_edge - 4, y + 22, text=right, anchor='e',
                               fill=opt.get('right_color') or c['on_variant'],
                               font=F(9, 'bold'))
        if self.max_off > 0:
            track_top, track_bot = 8, h - 8
            x1, x2 = w - 13, w - 7
            draw_round_rect(cv, x1, track_top, x2, track_bot, 3, c['high'])
            content_h = self.pad * 2 + self.row_h * len(self.options)
            th = max(30, int((track_bot - track_top) * h / content_h))
            ty = track_top + int((track_bot - track_top - th) * (self.offset / self.max_off))
            draw_round_rect(cv, x1, ty, x2, ty + th, 3, c['outline'], bg=c['high'])

    # ---------- 命中 ----------
    def _hit(self, y):
        i = int((y + self.offset - self.pad) // self.row_h)
        return i if 0 <= i < len(self.options) else -1

    def _in_scroll(self, x):
        return self.max_off > 0 and x >= self.pw - self.scroll_w - 2

    # ---------- 事件 ----------
    def _on_motion(self, e):
        if self.dragging:
            return
        if self._in_scroll(e.x):
            i = -1
        elif e.x > self.pw - self.scroll_w - 2:
            i = -1
        else:
            i = self._hit(e.y)
        if i != self.hover:
            self.hover = i
            self._paint()
        try:
            self.canvas.configure(cursor='hand2' if (i >= 0 or self._in_scroll(e.x)) else 'arrow')
        except Exception:
            pass

    def _on_press(self, e):
        if self._in_scroll(e.x):
            self.dragging = True
            self._scroll_to(e.y)
            return
        i = self._hit(e.y)
        if i >= 0:
            value = self.options[i].get('value', '')
            self.close()
            self.owner._choose(value)

    def _on_drag(self, e):
        if self.dragging:
            self._scroll_to(e.y)

    def _on_release(self, _e=None):
        self.dragging = False

    def _on_wheel(self, e):
        self._wheel(-(int(e.delta) // 120))

    def _wheel(self, steps):
        if self.max_off <= 0:
            return
        self.offset = max(0, min(self.max_off, self.offset + steps * self.row_h))
        self.hover = -1
        self._paint()

    def _scroll_to(self, y):
        h = self.ph
        content_h = self.pad * 2 + self.row_h * len(self.options)
        if content_h <= h:
            return
        th = max(30, int((h - 16) * h / content_h))
        track = h - 16 - th
        if track <= 0:
            return
        ratio = max(0.0, min(1.0, (y - 8 - th / 2) / track))
        self.offset = int(ratio * self.max_off)
        self._paint()

    def _move(self, step):
        n = len(self.options)
        if n == 0:
            return
        i = self.hover + step
        if i < 0:
            i = 0
        if i >= n:
            i = n - 1
        self.hover = i
        row_top = self.pad + i * self.row_h
        row_bot = row_top + self.row_h
        if row_top < self.offset + self.pad:
            self.offset = row_top - self.pad
        if row_bot > self.offset + self.ph - self.pad:
            self.offset = row_bot - self.ph + self.pad
        self.offset = max(0, min(self.max_off, self.offset))
        self._paint()

    def _on_return(self, _e=None):
        if self.hover < 0:
            for i, opt in enumerate(self.options):
                if opt.get('value', '') == self.current:
                    self.hover = i
                    break
        if 0 <= self.hover < len(self.options):
            value = self.options[self.hover].get('value', '')
            self.close()
            self.owner._choose(value)

    def _on_root_click(self, _e=None):
        self.close()

    def _on_focus_out(self, _e=None):
        if self.closed:
            return
        try:
            self.top.after(120, self._check_focus)
        except Exception:
            pass

    def _check_focus(self):
        if self.closed:
            return
        try:
            f = self.top.focus_get()
        except Exception:
            f = None
        if f is None:
            self.close()

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            if self._root_bind:
                self.owner.winfo_toplevel().unbind('<Button-1>', self._root_bind)
        except Exception:
            pass
        try:
            self.top.destroy()
        except Exception:
            pass
        if self.owner._popup is self:
            self.owner._closed()
