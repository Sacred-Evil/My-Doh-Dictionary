# -*- coding: utf-8 -*-
"""圆角控件：卡片托盘、标题条、药丸按钮、开关、可滚动区域。

tkinter 原生控件是直角的，这里用 Canvas 画圆角背景 + place 嵌入原生容器的方式，
做出接近 Material 3 的圆角/药丸观感，同时保留原生行为。
"""
import ctypes
import tkinter as tk
from tkinter import font as tkfont

from fonts import ui as F
from theme import (Motion, draw_github, draw_oval, draw_round_rect, draw_switch,
                   mix)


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


class LabelHover:
    """给普通 tk.Label（标题栏圆点 / 月亮 / 齿轮等图标按钮）加平滑的悬停底色淡入淡出。"""

    def __init__(self, widget, bg, hover_bg, fg=None, hover_fg=None, ms=120):
        self._w = widget
        self._bg, self._hbg = bg, hover_bg
        self._fg = fg
        self._hfg = hover_fg if hover_fg is not None else fg
        self._ms = ms
        self._motion = Motion(widget, self._paint)
        self._motion.set('t', 0.0)
        widget.bind('<Enter>', lambda e: self._motion.to('t', 1.0, ms), add='+')
        widget.bind('<Leave>', lambda e: self._motion.to('t', 0.0, ms), add='+')

    def _paint(self):
        t = self._motion.get('t')
        kw = {'bg': mix(self._bg, self._hbg, t)}
        if self._fg is not None:
            kw['fg'] = mix(self._fg, self._hfg, t)
        try:
            self._w.configure(**kw)
        except Exception:
            pass


class RoundedHeader(tk.Canvas):
    """圆角标题条：左侧主标题 + 中间小字 + 右侧可选的小药丸操作按钮（带悬停/按压动效）。"""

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
        self._hovering = False
        self._pressed = False
        self._motion = Motion(self, self._paint)
        self._motion.set('hover', 0.0)
        self._motion.set('press', 0.0)
        self.bind('<Configure>', self._paint)
        self.bind('<ButtonPress-1>', self._press)
        self.bind('<ButtonRelease-1>', self._release)
        self.bind('<Motion>', self._motion_evt)
        self.bind('<Leave>', self._leave)

    def _paint(self, _event=None):
        try:
            if not self.winfo_exists():
                return
            w, h = self.winfo_width(), self.winfo_height()
        except Exception:
            return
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
            bx0 = right - bw
            by0 = (h - bh) // 2
            self._btn_rect = (bx0, by0, bx0 + bw, by0 + bh)
            hov = self._motion.get('hover')
            prs = self._motion.get('press')
            # 悬停时朝文字色方向混一点（变亮/变深），按下再深一些
            tint = min(1.0, 0.17 * hov + 0.15 * prs)
            btn_bg = mix(self._action_bg, self._action_fg, tint)
            inset = 1 if prs > 0.5 else 0      # 按下时药丸轻微收缩，像被按下去
            bx1, by1 = bx0 + inset, by0 + inset
            bw2, bh2 = bw - 2 * inset, bh - 2 * inset
            draw_round_rect(self, bx1, by1, bx1 + bw2, by1 + bh2, bh2 // 2, btn_bg,
                            bg=self._fill)
            self.create_text(bx1 + bw2 // 2, by1 + bh2 // 2, text=self._action_text,
                             fill=self._action_fg, font=F(8, 'bold'))
            right = bx0 - 8
        else:
            self._btn_rect = None
        if self._note:
            self.create_text(right, h // 2, text=self._note, anchor='e',
                             fill=self._fg, font=self._notefont)

    def _in_btn(self, x, y):
        r = self._btn_rect
        return bool(r and r[0] <= x <= r[2] and r[1] <= y <= r[3])

    def _motion_evt(self, e):
        if not self._on_action:
            return
        inside = self._in_btn(e.x, e.y)
        if inside != self._hovering:
            self._hovering = inside
            try:
                self.configure(cursor='hand2' if inside else '')
            except Exception:
                pass
        self._motion.to('hover', 1.0 if inside else 0.0, 110)

    def _press(self, e):
        if self._on_action and self._in_btn(e.x, e.y):
            self._pressed = True
            self._motion.to('press', 1.0, 70)
            self._motion.to('hover', 1.0, 70)

    def _release(self, e):
        was = self._pressed
        self._pressed = False
        self._motion.to('press', 0.0, 150)
        if was and self._on_action and self._in_btn(e.x, e.y):
            self._on_action()

    def _leave(self, _e=None):
        self._hovering = False
        self._pressed = False
        self._motion.to('press', 0.0, 120)
        self._motion.to('hover', 0.0, 130)
        try:
            self.configure(cursor='')
        except Exception:
            pass


class PillButton(tk.Canvas):
    """药丸按钮：悬停/按下颜色平滑过渡，按下时轻微收缩回弹。"""

    def __init__(self, master, text, command, *, outer, bg, fg,
                 active_bg, active_fg, width=96, height=34, font=None):
        self._bg, self._fg = bg, fg
        self._abg, self._afg = active_bg, active_fg
        self._text = text
        self._command = command
        self._font = font or F(9, 'bold')
        self._pressed = False
        # 按文字实际宽度自动撑开药丸，避免文字溢出（不同语言/长文案）
        need = text_width(text, self._font) + 30
        if need > width:
            width = need
        super().__init__(master, bg=outer, highlightthickness=0, bd=0,
                         width=width, height=height)
        self.configure(cursor='hand2')
        self._motion = Motion(self, self._paint)
        self._motion.set('hover', 0.0)
        self._motion.set('press', 0.0)
        self._motion.set('pulse', 0.0)
        self._pulse_color = active_bg
        self.bind('<Configure>', self._paint)
        self.bind('<Enter>', self._on_enter)
        self.bind('<Leave>', self._on_leave)
        self.bind('<ButtonPress-1>', self._on_press)
        self.bind('<ButtonRelease-1>', self._on_release)

    def _on_enter(self, _e=None):
        self._motion.to('hover', 1.0, 140)

    def _on_leave(self, _e=None):
        self._pressed = False
        self._motion.to('hover', 0.0, 160)
        self._motion.to('press', 0.0, 120)

    def _on_press(self, _e=None):
        self._pressed = True
        self._motion.to('press', 1.0, 70)
        self._motion.to('hover', 1.0, 70)

    def _on_release(self, e):
        was = self._pressed
        self._pressed = False
        w, h = self.winfo_width(), self.winfo_height()
        inside = -1 <= e.x <= w + 1 and -1 <= e.y <= h + 1
        self._motion.to('press', 0.0, 160)
        if not inside:
            self._motion.to('hover', 0.0, 150)
        elif was and self._command:
            self._command()

    def _paint(self, _event=None):
        try:
            if not self.winfo_exists():
                return
            w, h = self.winfo_width(), self.winfo_height()
        except Exception:
            return
        if w < 2 or h < 2:
            return
        hov = self._motion.get('hover')
        prs = self._motion.get('press')
        pul = self._motion.get('pulse')
        t = min(1.0, 0.18 * hov + 0.16 * prs)
        fill = mix(self._bg, self._abg, t)
        fg = mix(self._fg, self._afg, t)
        if prs > 0.02:
            fill = mix(fill, fg, 0.10 * prs)   # 按下时再压暗一点，反馈更明确
        if pul > 0.01:
            fill = mix(fill, self._pulse_color, 0.62 * pul)  # 成功瞬间的柔和脉冲
        inset = 1 if prs > 0.5 else 0          # 按压时整颗药丸收缩 1px
        self.delete('all')
        draw_round_rect(self, inset, inset, w - 1 - inset, h - 1 - inset,
                        max(1, (h - 2 * inset) // 2), fill)
        self.create_text(w // 2, h // 2, text=self._text, fill=fg, font=self._font)

    def success_pulse(self, color):
        """操作成功后按钮短暂泛起成功色再柔和回落，给点击一个明确回执。"""
        try:
            if not self.winfo_exists():
                return
            self._pulse_color = color
            self._motion.set('pulse', 0.0)
            self._motion.to('pulse', 1.0, 130)
            self.after(170, lambda: self._motion.to('pulse', 0.0, 480))
        except Exception:
            pass


class PillSwitch(tk.Canvas):
    """M3 风格开关：胶囊轨道 + 圆形滑块，点击切换时有平滑的滑动/变色动画。"""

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
        self._motion = Motion(self, self._paint)
        self._motion.set('pos', 1.0 if self._on else 0.0)
        self._motion.set('grow', 0.0)
        self.bind('<Configure>', self._paint)
        self.bind('<Button-1>', self._click)
        self.bind('<Enter>', lambda e: self._hover_set(True))
        self.bind('<Leave>', lambda e: self._hover_set(False))

    def get(self):
        return self._on

    def set(self, value, animate=True):
        v = bool(value)
        self._on = v
        target = 1.0 if v else 0.0
        if animate:
            self._motion.to('pos', target, 170)
        else:
            self._motion.stop()
            self._motion.set('pos', target)
            self._motion.set('grow', 0.0)
            self._paint()

    def _click(self, _e=None):
        self._on = not self._on
        self._motion.to('pos', 1.0 if self._on else 0.0, 170)
        if self._on_change:
            self._on_change(self._on)

    def _hover_set(self, v):
        if self._hover == v:
            return
        self._hover = v
        # 悬停时滑块轻轻放大一点，像 macOS/Win11 的字形反馈
        self._motion.to('grow', 1.0 if v else 0.0, 110)

    def _paint(self, _e=None):
        try:
            if not self.winfo_exists():
                return
            w, h = self.winfo_width(), self.winfo_height()
        except Exception:
            return
        if w < 2 or h < 2:
            return
        # 位置量化到 1/16：位图可复用缓存，动画更顺且不无限涨内存
        pos = round(max(0.0, min(1.0, self._motion.get('pos'))) * 16) / 16.0
        grow = max(0.0, min(1.0, self._motion.get('grow')))
        track = mix(self._track_off, self._track_on, pos)
        thumb = mix(self._thumb_off, self._thumb_on, pos)
        self.delete('all')
        # 整颗开关合成一张抗锯齿位图：滑块方框的四角不再在轨道圆角外露底色
        draw_switch(self, w, h, track, thumb, self._bg, pos=pos, grow=grow)


class GitHubLink(tk.Canvas):
    """关于页的 GitHub 图标按钮：悬停淡入圆形底并轻轻放大、颜色过渡，点击打开项目主页。"""

    def __init__(self, master, url, *, outer, fg, hover_fg, size=30, pad=10, command=None):
        self._url = url
        self._bg = outer
        self._fg, self._hfg = fg, hover_fg
        self._size, self._pad = size, pad
        self._command = command
        self._pressed = False
        w = h = size + pad * 2
        super().__init__(master, bg=outer, highlightthickness=0, bd=0,
                         width=w, height=h)
        self.configure(cursor='hand2')
        self._motion = Motion(self, self._paint)
        self._motion.set('hover', 0.0)
        self._motion.set('press', 0.0)
        self.bind('<Configure>', self._paint)
        self.bind('<Enter>', lambda e: self._motion.to('hover', 1.0, 150))
        self.bind('<Leave>', self._leave)
        self.bind('<ButtonPress-1>', self._press)
        self.bind('<ButtonRelease-1>', self._release)

    def _leave(self, _e=None):
        self._pressed = False
        self._motion.to('hover', 0.0, 180)
        self._motion.to('press', 0.0, 120)

    def _press(self, _e=None):
        self._pressed = True
        self._motion.to('press', 1.0, 70)
        self._motion.to('hover', 1.0, 70)

    def _release(self, e):
        was = self._pressed
        self._pressed = False
        self._motion.to('press', 0.0, 160)
        w, h = self.winfo_width(), self.winfo_height()
        inside = -1 <= e.x <= w + 1 and -1 <= e.y <= h + 1
        if not inside:
            self._motion.to('hover', 0.0, 150)
        elif was:
            self._open()

    def _open(self):
        if self._command is not None:
            self._command()
            return
        try:
            ctypes.windll.shell32.ShellExecuteW(None, 'open', self._url, None, None, 1)
        except Exception:
            pass

    def _paint(self, _event=None):
        try:
            if not self.winfo_exists():
                return
            w, h = self.winfo_width(), self.winfo_height()
        except Exception:
            return
        if w < 2 or h < 2:
            return
        # 量化到 1/12：动画帧复用同一批位图缓存，不随每帧无限增长
        hov = round(max(0.0, min(1.0, self._motion.get('hover'))) * 12) / 12.0
        prs = max(0.0, min(1.0, self._motion.get('press')))
        self.delete('all')
        under = self._bg
        if hov > 0.0:
            # 悬停圆形状态底：从容器底色柔和混向图标色，克制不抢眼
            under = mix(self._bg, self._fg, 0.12 * hov + 0.05 * prs)
            draw_oval(self, 0, 0, w - 1, h - 1, under, bg=self._bg)
        fill = mix(self._fg, self._hfg, hov)
        if prs > 0.02:
            fill = mix(fill, self._bg, 0.14 * prs)
        grow = int(round(2.0 * hov * (1.0 - 0.6 * prs)))   # 悬停放大 2px，按下收回一点
        size = self._size + grow
        x = (w - size) // 2
        y = (h - size) // 2
        draw_github(self, x, y, size, fill, under)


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
