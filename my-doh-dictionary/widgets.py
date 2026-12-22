# -*- coding: utf-8 -*-
"""圆角控件：卡片托盘、标题条、药丸按钮、开关、可滚动区域。

tkinter 原生控件是直角的，这里用 Canvas 画圆角背景 + place 嵌入原生容器的方式，
做出接近 Material 3 的圆角/药丸观感，同时保留原生行为。
"""
import tkinter as tk
from tkinter import font as tkfont

from fonts import ui as F
from theme import draw_round_rect, draw_switch


_WIDTH_CACHE = {}


def text_width(text, font):
    """按字体测量文字像素宽度（带缓存，避免每次重算 Tk 字体度量）。"""
    try:
        key = (tuple(font) if isinstance(font, (list, tuple)) else font, text)
    except Exception:
        key = None
    if key is not None and key in _WIDTH_CACHE:
        return _WIDTH_CACHE[key]
    try:
        w = tkfont.Font(font=font).measure(text)
    except Exception:
        w = len(text) * 8
    if key is not None:
        _WIDTH_CACHE[key] = w
    return w


class RoundedCard(tk.Canvas):
    """圆角卡片：Canvas 画圆角背景，内部 .body Frame 供 pack 子控件。"""

    def __init__(self, master, *, fill, outer, radius=18, pad=6, height=100, **kw):
        super().__init__(master, bg=outer, highlightthickness=0, bd=0,
                         height=height, **kw)
        self._fill = fill
        self._radius = radius
        self._pad = max(pad, int(radius * 0.32) + 1)
        self.body = tk.Frame(self, bg=fill, bd=0, highlightthickness=0)
        self._pad = pad
        # 用 place 让 body 跟随 Canvas 尺寸（留出圆角 padding），内部 pack 才能拿到真实宽度
        self.body.place(x=pad, y=pad)
        self.bind('<Configure>', self._on_cfg)

    def _place_body(self, w, h):
        self.body.place(x=self._pad, y=self._pad,
                        width=max(1, w - 2 * self._pad),
                        height=max(1, h - 2 * self._pad))

    def _on_cfg(self, _event=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 2 or h < 2:
            return
        self.delete('_bg')
        draw_round_rect(self, 0, 0, w - 1, h - 1, self._radius, self._fill, tags='_bg')
        self._place_body(w, h)
        self.tag_lower('_bg')


class RoundedHeader(tk.Canvas):
    """圆角标题条：左侧主标题 + 中间小字 + 右侧可选的小药丸操作按钮。"""

    def __init__(self, master, *, text, note='', fill, outer, fg,
                 action_text=None, action_bg=None, action_fg=None, on_action=None,
                 radius=14, height=34, font=None, notefont=None):
        super().__init__(master, bg=outer, highlightthickness=0, bd=0, height=height)
        self._fill, self._fg = fill, fg
        self._radius = radius
        self._text, self._note = text, note
        self._action_text = action_text
        self._action_bg = action_bg or fill
        self._action_fg = action_fg or fg
        self._on_action = on_action
        self._font = font or F(10, 'bold')
        self._notefont = notefont or F(7)
        self._btn_rect = None
        self.bind('<Configure>', self._paint)
        self.bind('<Button-1>', self._click)
        self.bind('<Motion>', self._motion)

    def _paint(self, _event=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 2 or h < 2:
            return
        self.delete('all')
        draw_round_rect(self, 0, 0, w - 1, h - 1, self._radius, self._fill)
        self.create_text(14, h // 2, text=self._text, anchor='w',
                         fill=self._fg, font=self._font)
        right = w - 8
        if self._action_text:
            bw = text_width(self._action_text, F(8, 'bold')) + 22
            bh = min(h - 8, 24)
            bx1 = right - bw
            by1 = (h - bh) // 2
            self._btn_rect = (bx1, by1, bx1 + bw, by1 + bh)
            draw_round_rect(self, bx1, by1, bx1 + bw, by1 + bh, bh // 2, self._action_bg,
                            bg=self._fill)
            self.create_text(bx1 + bw // 2, h // 2, text=self._action_text,
                             fill=self._action_fg, font=F(8, 'bold'))
            right = bx1 - 8
        else:
            self._btn_rect = None
        if self._note:
            self.create_text(right, h // 2, text=self._note, anchor='e',
                             fill=self._fg, font=self._notefont)

    def _in_btn(self, x, y):
        r = self._btn_rect
        return bool(r and r[0] <= x <= r[2] and r[1] <= y <= r[3])

    def _click(self, e):
        if self._in_btn(e.x, e.y) and self._on_action:
            self._on_action()

    def _motion(self, e):
        try:
            self.configure(cursor='hand2' if self._in_btn(e.x, e.y) else '')
        except Exception:
            pass


class PillButton(tk.Canvas):
    """药丸按钮：整颗都是圆角，支持 hover 变色。"""

    def __init__(self, master, text, command, *, outer, bg, fg,
                 active_bg, active_fg, width=96, height=34, font=None):
        self._bg, self._fg = bg, fg
        self._abg, self._afg = active_bg, active_fg
        self._text = text
        self._font = font or F(9, 'bold')
        # 按文字实际宽度自动撑开药丸，避免文字溢出（不同语言/长文案）
        need = text_width(text, self._font) + 30
        if need > width:
            width = need
        super().__init__(master, bg=outer, highlightthickness=0, bd=0,
                         width=width, height=height)
        self.configure(cursor='hand2')
        self.bind('<Configure>', self._paint)
        self.bind('<Enter>', lambda e: self._paint(_hover=True))
        self.bind('<Leave>', lambda e: self._paint(_hover=False))
        self.bind('<Button-1>', lambda e: command())

    def _paint(self, _event=None, _hover=False):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 2 or h < 2:
            return
        fill = self._abg if _hover else self._bg
        fg = self._afg if _hover else self._fg
        self.delete('all')
        draw_round_rect(self, 0, 0, w - 1, h - 1, h // 2, fill)
        self.create_text(w // 2, h // 2, text=self._text, fill=fg, font=self._font)


class PillSwitch(tk.Canvas):
    """M3 风格开关：胶囊轨道 + 圆形滑块，点击切换。"""

    def __init__(self, master, *, value=False, outer, track_on, track_off,
                 thumb_on, thumb_off, width=42, height=24, on_change=None):
        super().__init__(master, bg=outer, highlightthickness=0, bd=0,
                         width=width, height=height)
        self._bg = outer
        self._on = bool(value)
        self._track_on, self._track_off = track_on, track_off
        self._thumb_on, self._thumb_off = thumb_on, thumb_off
        self._on_change = on_change
        self._hover = False
        self.configure(cursor='hand2')
        self.bind('<Configure>', self._paint)
        self.bind('<Button-1>', self._click)
        self.bind('<Enter>', lambda e: self._hover_set(True))
        self.bind('<Leave>', lambda e: self._hover_set(False))

    def get(self):
        return self._on

    def set(self, value):
        v = bool(value)
        if v != self._on:
            self._on = v
        self._paint()

    def _click(self, _e=None):
        self._on = not self._on
        self._paint()
        if self._on_change:
            self._on_change(self._on)

    def _hover_set(self, v):
        self._hover = v
        self._paint()

    def _paint(self, _e=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 2 or h < 2:
            return
        self.delete('all')
        on = self._on
        track = self._track_on if on else self._track_off
        thumb = self._thumb_on if on else self._thumb_off
        # 整颗开关合成一张抗锯齿位图：滑块方框的四角不再在轨道圆角外露底色
        draw_switch(self, w, h, on, track, thumb, self._bg)


class ScrollArea(tk.Canvas):
    """可滚动区域：内部 .inner Frame，右侧自绘胶囊滚动条（支持滚轮/拖动）。"""

    def __init__(self, master, *, bg, thumb, track, width=360, height=260):
        super().__init__(master, bg=bg, highlightthickness=0, bd=0,
                         width=width, height=height)
        self.inner = tk.Frame(self, bg=bg, bd=0, highlightthickness=0)
        self._offset = 0
        self._thumb_color, self._track_color = thumb, track
        self._bar_w = 16
        self._drag = False
        self.bind('<Configure>', self._on_cfg)
        self.inner.bind('<Configure>', self._on_inner)
        self.bind('<MouseWheel>', self._on_wheel)
        self.bind('<Button-1>', self._on_press)
        self.bind('<B1-Motion>', self._on_drag)
        self.bind('<ButtonRelease-1>', self._on_release)
        self._layout()

    # ---- 内部布局 ----
    def _on_cfg(self, _e=None):
        self._clamp()
        self._layout()
        self._paint_bar()

    def _on_inner(self, _e=None):
        self._clamp()
        self._layout()
        self._paint_bar()

    def _max(self):
        return max(0, self.inner.winfo_reqheight() - max(1, self.winfo_height()))

    def _clamp(self):
        self._offset = max(0, min(self._offset, self._max()))

    def _layout(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 2 or h < 2:
            return
        self.inner.place(x=0, y=-self._offset, width=max(1, w - self._bar_w))

    def _paint_bar(self):
        self.delete('bar')
        w, h = self.winfo_width(), self.winfo_height()
        req = self.inner.winfo_reqheight()
        if req <= h + 1 or h < 20:
            return
        x1, x2 = w - 10, w - 4
        draw_round_rect(self, x1, 6, x2, h - 6, 3, self._track_color, tags='bar')
        th = max(28, int((h - 12) * h / req))
        max_off = max(1, req - h)
        ty = 6 + int((h - 12 - th) * (self._offset / max_off))
        # 滑块圆角按「轨道色」混合，避免圆角处露出背景色小缺口
        draw_round_rect(self, x1, ty, x2, ty + th, 3, self._thumb_color, tags='bar',
                        bg=self._track_color)

    # ---- 交互 ----
    def refresh(self):
        self._clamp()
        self._layout()
        self._paint_bar()
        self._bind_wheel(self.inner)

    def _bind_wheel(self, widget):
        try:
            widget.bind('<MouseWheel>', self._on_wheel, add='+')
        except Exception:
            pass
        for ch in widget.winfo_children():
            self._bind_wheel(ch)

    def _on_wheel(self, e):
        self._offset -= int(e.delta / 120) * 46
        self._clamp()
        self._layout()
        self._paint_bar()

    def _jump(self, y):
        w, h = self.winfo_width(), self.winfo_height()
        req = self.inner.winfo_reqheight()
        if req <= h:
            return
        th = max(28, int((h - 12) * h / req))
        track = h - 12 - th
        if track <= 0:
            return
        ratio = max(0.0, min(1.0, (y - 6 - th / 2) / track))
        self._offset = int(ratio * (req - h))
        self._layout()
        self._paint_bar()

    def _on_press(self, e):
        w, h = self.winfo_width(), self.winfo_height()
        if self.inner.winfo_reqheight() <= h:
            return
        self._drag = True
        self._jump(e.y)

    def _on_drag(self, e):
        if self._drag:
            self._jump(e.y)

    def _on_release(self, _e=None):
        self._drag = False
