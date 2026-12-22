# -*- coding: utf-8 -*-
"""Material 3 配色与圆角绘制工具。

只放"颜色 + 纯绘制函数"，不含任何窗口逻辑，方便复用到卡片/按钮/下拉。

圆角绘制说明（v0.1.1）：
  · 矢量版的 Canvas 矩形+圆弧完全没有抗锯齿，缩放/放大会看到明显阶梯锯齿。
  · 补丁3 起不再依赖 Pillow：直接调 Windows 自带的 gdiplus.dll 做抗锯齿光栅化，
    再把像素用 zlib 写成内存 PNG，交给 Tk 8.6 的 PhotoImage 解码（带缓存复用）。
    这样既保留了平滑边缘，也把 Pillow 那 13MB+（AVIF/FreeType/WebP 等扩展以及
    它间接拉进来的 ssl/libcrypto）从 exe 里彻底去掉。GDI+ 不可用时自动退回矢量画法。
  · 顶层窗口圆角优先用 Win11 的 DWM 圆角（系统级抗锯齿，也带原生阴影），
    Win10 或调用失败时退回 GDI 圆角区域（SetWindowRgn）。
"""
import base64
import ctypes
import struct
import sys
import time
import zlib

# Material 3 tonal palettes（深色 = seed #6750a4 的暗色副本）
DARK = dict(
    surface='#141218', low='#1d1b20', container='#211f26',
    high='#2b2930', highest='#36343b',
    on_surface='#ede6f0', on_variant='#cac4d0',
    outline='#938f99', outline_variant='#49454f',
    primary='#d0bcff', on_primary='#381e72',
    pri_container='#4f378b', on_pri_container='#eaddff',
    sec_container='#4a4458', on_sec_container='#e8def8',
    ter_container='#633b48', on_ter_container='#ffd8e4',
    success='#7dd3a8', warning='#ffc46b', error='#ffb4ab',
    win_min='#febc2e', win_max='#28c840', win_close='#ff5f57',
    win_fg='#141218',
)

LIGHT = dict(
    surface='#fdf7ff', low='#f7f2fa', container='#f1ebf5',
    high='#ebe6ef', highest='#e6e0ea',
    on_surface='#1d1b20', on_variant='#49454f',
    outline='#79747e', outline_variant='#cac4d0',
    primary='#6750a4', on_primary='#ffffff',
    pri_container='#eaddff', on_pri_container='#21005d',
    sec_container='#e8def8', on_sec_container='#1d192b',
    ter_container='#ffd8e4', on_ter_container='#31111d',
    success='#1b6b4f', warning='#8a5a00', error='#b3261e',
    win_min='#febc2e', win_max='#28c840', win_close='#ff5f57',
    win_fg='#1d1b20',
)

_IMG_CACHE = {}


def _rgb(color):
    s = (color or '#000000').lstrip('#')
    if len(s) == 3:
        s = ''.join(ch * 2 for ch in s)
    try:
        return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return (0, 0, 0)


def _argb(color):
    r, g, b = _rgb(color)
    return 0xFF000000 | (r << 16) | (g << 8) | b


def _cached(key, maker):
    img = _IMG_CACHE.get(key)
    if img is not None:
        return img
    img = maker()
    _IMG_CACHE[key] = img
    return img


# ---------- 颜色混合 / 补间动画 ----------
def mix(c1, c2, t):
    """按比例 t（0→1）混合两个 #rrggbb 颜色，供悬停/切换的平滑过渡使用。"""
    r1, g1, b1 = _rgb(c1)
    r2, g2, b2 = _rgb(c2)
    t = 0.0 if t < 0 else 1.0 if t > 1 else float(t)
    return '#%02x%02x%02x' % (
        int(round(r1 + (r2 - r1) * t)),
        int(round(g1 + (g2 - g1) * t)),
        int(round(b1 + (b2 - b1) * t)),
    )


def ease_out(t):
    """回车缓动：起步快、收尾慢，控件反馈显得轻盈。"""
    t = 0.0 if t < 0 else 1.0 if t > 1 else float(t)
    u = 1.0 - t
    return 1.0 - u * u * u


class Motion:
    """控件的多属性平滑补间（基于 after 定时器，约 60fps）。

    用法：
        self._motion = Motion(self, self._paint)
        self._motion.set('hover', 0.0)          # 设定初值（不触发重绘）
        self._motion.to('hover', 1.0, 140)      # 从当前值缓动到目标（毫秒）
    所有补间结束后自动停止定时器，静止时不占 CPU；控件销毁后也会自行退出。
    """

    def __init__(self, widget, render, interval=16):
        self.widget = widget
        self.render = render
        self.interval = interval
        self.vals = {}
        self.tweens = {}
        self._after = None

    def get(self, name, default=0.0):
        return self.vals.get(name, default)

    def set(self, name, value):
        self.vals[name] = float(value)
        self.tweens.pop(name, None)

    def to(self, name, target, ms=150):
        try:
            if not self.widget.winfo_exists():
                return
        except Exception:
            return
        now = time.perf_counter()
        self._advance(now)
        start = float(self.vals.get(name, target))
        target = float(target)
        if abs(target - start) < 1e-4 or ms <= 0:
            self.vals[name] = target
            self.tweens.pop(name, None)
        else:
            self.vals[name] = start
            self.tweens[name] = (start, target, now, ms / 1000.0)
        self._schedule()

    def stop(self):
        if self._after is not None:
            try:
                self.widget.after_cancel(self._after)
            except Exception:
                pass
            self._after = None
        self.tweens.clear()

    def _advance(self, now):
        for name in list(self.tweens):
            start, target, t0, dur = self.tweens[name]
            p = (now - t0) / dur if dur > 0 else 1.0
            if p >= 1.0:
                self.vals[name] = target
                del self.tweens[name]
            else:
                self.vals[name] = start + (target - start) * ease_out(p)

    def _schedule(self):
        if self._after is not None or not self.tweens:
            return
        try:
            if not self.widget.winfo_exists():
                return
            self._after = self.widget.after(self.interval, self._frame)
        except Exception:
            self._after = None

    def _frame(self):
        self._after = None
        try:
            alive = bool(self.widget.winfo_exists())
        except Exception:
            alive = False
        if not alive:
            self.tweens.clear()
            return
        self._advance(time.perf_counter())
        try:
            self.render()
        except Exception:
            pass
        if self.tweens:
            self._schedule()


# ---------- GitHub 图标（矢量路径 → 抗锯齿位图） ----------
# 官方 GitHub mark（Simple Icons，24×24 viewBox）。只存路径数据，按目标尺寸
# 展平成多边形交给 GDI+ 填充：任意颜色/尺寸都能随主题与悬停渐变实时重绘。
_GITHUB_PATH = (
    'M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 '
    '0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 '
    '3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 '
    '1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 '
    '0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 '
    '1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 '
    '3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 '
    '5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57'
    'C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12'
)

_GH_CONTOURS = {}


def _svg_path_contours(d, steps=8):
    """把只含 M/L/H/V/C/S/Z 的 SVG 路径展平成折线轮廓（相对/绝对均支持）。

    只服务于内置 GitHub 图标，因此不引入 SVG 解析库；三次贝塞尔每段取
    `steps` 段折线，在 30px 左右尺寸下肉眼已看不出折角。
    """
    import re
    tokens = re.findall(
        r'[MmLlHhVvCcSsQqTtZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?', d)
    i, n = 0, len(tokens)
    contours, cur = [], []
    x = y = sx = sy = 0.0
    last_c = None          # 上一个三次曲线的第二控制点（供 S/s 反射）
    cmd = None

    def num():
        nonlocal i
        v = float(tokens[i])
        i += 1
        return v

    def cubic(c1x, c1y, c2x, c2y, ex, ey):
        nonlocal x, y
        x0, y0 = x, y
        for k in range(1, steps + 1):
            t = k / float(steps)
            u = 1.0 - t
            px = (u ** 3) * x0 + 3 * u * u * t * c1x + 3 * u * t * t * c2x + t ** 3 * ex
            py = (u ** 3) * y0 + 3 * u * u * t * c1y + 3 * u * t * t * c2y + t ** 3 * ey
            cur.append((px, py))
        x, y = ex, ey

    def quad(cx, cy, ex, ey):
        nonlocal x, y
        x0, y0 = x, y
        for k in range(1, steps + 1):
            t = k / float(steps)
            u = 1.0 - t
            cur.append((u * u * x0 + 2 * u * t * cx + t * t * ex,
                        u * u * y0 + 2 * u * t * cy + t * t * ey))
        x, y = ex, ey

    while i < n:
        tok = tokens[i]
        if tok.isalpha():
            cmd = tok
            i += 1
            if cmd in 'Zz':
                if cur:
                    x, y = sx, sy
                    contours.append(cur)
                    cur = []
                last_c = None
                continue
        elif cmd is None:
            raise ValueError('SVG path must start with a command')
        c = cmd
        rel = c.islower()
        C = c.upper()
        if C == 'M':
            nx, ny = num(), num()
            if rel:
                nx += x
                ny += y
            if cur:
                contours.append(cur)
            cur = [(nx, ny)]
            x = sx = nx
            y = sy = ny
            cmd = 'l' if rel else 'L'      # 紧跟 M 的后续坐标对按 lineto 处理
            last_c = None
        elif C == 'L':
            nx, ny = num(), num()
            if rel:
                nx += x
                ny += y
            x, y = nx, ny
            cur.append((x, y))
            last_c = None
        elif C == 'H':
            nx = num()
            x = x + nx if rel else nx
            cur.append((x, y))
            last_c = None
        elif C == 'V':
            ny = num()
            y = y + ny if rel else ny
            cur.append((x, y))
            last_c = None
        elif C == 'C':
            c1x, c1y, c2x, c2y, ex, ey = (num() for _ in range(6))
            if rel:
                c1x += x; c1y += y; c2x += x; c2y += y; ex += x; ey += y
            cubic(c1x, c1y, c2x, c2y, ex, ey)
            last_c = (c2x, c2y)
        elif C == 'S':
            c2x, c2y, ex, ey = (num() for _ in range(4))
            if rel:
                c2x += x; c2y += y; ex += x; ey += y
            if last_c is not None:
                c1x, c1y = 2 * x - last_c[0], 2 * y - last_c[1]
            else:
                c1x, c1y = x, y
            cubic(c1x, c1y, c2x, c2y, ex, ey)
            last_c = (c2x, c2y)
        elif C == 'Q':
            cx, cy, ex, ey = (num() for _ in range(4))
            if rel:
                cx += x; cy += y; ex += x; ey += y
            quad(cx, cy, ex, ey)
            last_c = None
        elif C == 'T':
            ex, ey = num(), num()
            if rel:
                ex += x; ey += y
            quad(2 * x - (last_c[0] if last_c else x),
                 2 * y - (last_c[1] if last_c else y), ex, ey)
            last_c = None
        else:
            raise ValueError('unsupported SVG path command: %s' % c)
    if cur:
        contours.append(cur)
    return contours


def _github_contours(size):
    """按目标像素尺寸缓存 GitHub 图标的展平轮廓（24 单位 viewBox → size×size）。"""
    key = int(size)
    pts = _GH_CONTOURS.get(key)
    if pts is None:
        s = key / 24.0
        pts = [[(px * s, py * s) for px, py in c] for c in _svg_path_contours(_GITHUB_PATH)]
        _GH_CONTOURS[key] = pts
    return pts


class _GdiPointF(ctypes.Structure):
    _fields_ = [('x', ctypes.c_float), ('y', ctypes.c_float)]


# ---------- GDI+ 抗锯齿位图 ----------
_PF_ARGB32 = 0x26200A                               # PixelFormat32bppARGB


class _GdiplusStartupInput(ctypes.Structure):
    _fields_ = [('GdiplusVersion', ctypes.c_uint32),
                ('DebugEventCallback', ctypes.c_void_p),
                ('SuppressBackgroundThread', ctypes.c_int),
                ('SuppressExternalCodecs', ctypes.c_int)]


class _Gdiplus:
    """gdiplus.dll 的极简 ctypes 封装：只用来把圆角矩形 / 椭圆抗锯齿地画进内存位图。"""

    def __init__(self):
        g = ctypes.WinDLL('gdiplus')
        self.g = g
        P = ctypes.c_void_p
        F = ctypes.c_float

        def defn(name, args, res=ctypes.c_int):
            fn = getattr(g, name)
            fn.argtypes = args
            fn.restype = res
            return fn

        defn('GdiplusStartup', [ctypes.POINTER(ctypes.c_size_t),
                                ctypes.POINTER(_GdiplusStartupInput), P])
        defn('GdipCreateBitmapFromScan0', [ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                           ctypes.c_int, P, ctypes.POINTER(P)])
        defn('GdipGetImageGraphicsContext', [P, ctypes.POINTER(P)])
        for n in ('GdipSetSmoothingMode', 'GdipSetPixelOffsetMode', 'GdipSetCompositingQuality'):
            defn(n, [P, ctypes.c_int])
        defn('GdipCreateSolidFill', [ctypes.c_uint32, ctypes.POINTER(P)])
        defn('GdipCreatePath', [ctypes.c_int, ctypes.POINTER(P)])
        defn('GdipAddPathArc', [P] + [F] * 6)
        defn('GdipAddPathRectangle', [P] + [F] * 4)
        defn('GdipAddPathPolygon', [P, ctypes.POINTER(_GdiPointF), ctypes.c_int])
        defn('GdipClosePathFigure', [P])
        defn('GdipFillPath', [P, P, P])
        defn('GdipCreatePen1', [ctypes.c_uint32, F, ctypes.c_int, ctypes.POINTER(P)])
        defn('GdipDrawPath', [P, P, P])
        defn('GdipDrawEllipse', [P, P] + [F] * 4)
        defn('GdipFillEllipse', [P, P] + [F] * 4)
        for n in ('GdipDeleteBrush', 'GdipDeletePath', 'GdipDeletePen',
                  'GdipDeleteGraphics', 'GdipDisposeImage'):
            defn(n, [P])

        tok = ctypes.c_size_t()
        inp = _GdiplusStartupInput(1, None, 0, 0)
        st = g.GdiplusStartup(ctypes.byref(tok), ctypes.byref(inp), None)
        if st != 0:
            raise OSError('GdiplusStartup failed: %s' % st)
        self.token = tok                              # 进程期内保持 GDI+ 存活

    def _draw(self, buf, w, h, shape, fill, outline, outline_w, box=None):
        """在 buf（BGRA，底色已填满）上抗锯齿地画圆角矩形（shape=radius）或椭圆（shape=None）。

        box=(x, y, bw, bh) 可把形状限制在位图的某个子区域里（默认铺满整张位图）。
        """
        g = self.g
        bm, gfx = ctypes.c_void_p(), ctypes.c_void_p()
        try:
            if g.GdipCreateBitmapFromScan0(w, h, w * 4, _PF_ARGB32,
                                           buf, ctypes.byref(bm)) != 0:
                raise RuntimeError('GdipCreateBitmapFromScan0 failed')
            if g.GdipGetImageGraphicsContext(bm, ctypes.byref(gfx)) != 0:
                raise RuntimeError('GdipGetImageGraphicsContext failed')
            g.GdipSetSmoothingMode(gfx, 4)            # AntiAlias
            g.GdipSetPixelOffsetMode(gfx, 2)          # HighQuality
            g.GdipSetCompositingQuality(gfx, 2)       # HighQuality

            if box is None:
                bx, by, bw, bh = 0.0, 0.0, float(w), float(h)
            else:
                bx, by, bw, bh = (float(v) for v in box)
            inset = (outline_w / 2.0) if outline else 0.0
            x0 = bx + inset
            y0 = by + inset
            ww, hh = bw - 2 * inset, bh - 2 * inset

            brush = ctypes.c_void_p()
            if g.GdipCreateSolidFill(_argb(fill), ctypes.byref(brush)) != 0:
                raise RuntimeError('GdipCreateSolidFill failed')
            path = ctypes.c_void_p()
            try:
                if shape is None:                     # 椭圆
                    g.GdipFillEllipse(gfx, brush, x0, y0, ww, hh)
                    if outline:
                        pen = ctypes.c_void_p()
                        if g.GdipCreatePen1(_argb(outline), float(outline_w), 2,
                                            ctypes.byref(pen)) == 0:
                            g.GdipDrawEllipse(gfx, pen, x0, y0, ww, hh)
                            g.GdipDeletePen(pen)
                    return
                radius = max(0.0, min(float(shape) - inset, ww / 2.0, hh / 2.0))
                if g.GdipCreatePath(1, ctypes.byref(path)) != 0:   # Winding
                    raise RuntimeError('GdipCreatePath failed')
                if radius <= 0.01:
                    g.GdipAddPathRectangle(path, x0, y0, ww, hh)
                else:
                    d = 2.0 * radius
                    g.GdipAddPathArc(path, x0, y0, d, d, 180.0, 90.0)
                    g.GdipAddPathArc(path, x0 + ww - d, y0, d, d, 270.0, 90.0)
                    g.GdipAddPathArc(path, x0 + ww - d, y0 + hh - d, d, d, 0.0, 90.0)
                    g.GdipAddPathArc(path, x0, y0 + hh - d, d, d, 90.0, 90.0)
                    g.GdipClosePathFigure(path)
                g.GdipFillPath(gfx, brush, path)
                if outline:
                    pen = ctypes.c_void_p()
                    if g.GdipCreatePen1(_argb(outline), float(outline_w), 2,
                                        ctypes.byref(pen)) == 0:
                        g.GdipDrawPath(gfx, pen, path)
                        g.GdipDeletePen(pen)
            finally:
                if path:
                    g.GdipDeletePath(path)
                g.GdipDeleteBrush(brush)
        finally:
            if gfx:
                g.GdipDeleteGraphics(gfx)
            if bm:
                g.GdipDisposeImage(bm)

    def _new_buf(self, w, h, bg):
        buf = (ctypes.c_ubyte * (w * h * 4))()
        br, bgc, bb = _rgb(bg)
        ctypes.memmove(buf, bytes((bb, bgc, br, 255)) * (w * h), w * h * 4)
        return buf

    def _encode_png(self, buf, w, h):
        data = bytes(buf)
        stride = w * 4
        raw = bytearray()
        for y in range(h):
            row = data[y * stride:(y + 1) * stride]
            out = bytearray(w * 3)
            out[0::3] = row[2::4]                      # R
            out[1::3] = row[1::4]                      # G
            out[2::3] = row[0::4]                      # B
            raw.append(0)                              # PNG filter: None
            raw += out

        def chunk(tag, payload):
            return (struct.pack('>I', len(payload)) + tag + payload +
                    struct.pack('>I', zlib.crc32(tag + payload) & 0xFFFFFFFF))

        return (b'\x89PNG\r\n\x1a\n' +
                chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) +
                chunk(b'IDAT', zlib.compress(bytes(raw), 6)) +
                chunk(b'IEND', b''))

    def png(self, w, h, *, radius, fill, bg, outline=None, outline_w=1, oval=False):
        """绘制并返回 PNG 字节流（RGB 24bit，底色已合成）。radius=None 表示椭圆。"""
        buf = self._new_buf(w, h, bg)
        self._draw(buf, w, h, None if oval else radius, fill, outline, outline_w)
        return self._encode_png(buf, w, h)

    def switch_png(self, w, h, *, track, thumb, bg, pos=0.0, grow=0.0):
        """把整颗开关（轨道 + 滑块）一次画进同一张位图。

        以前轨道和滑块分两张图各带底色，滑块方框的四角会在轨道圆角外
        露出底色方块（就是按钮后面那一小块白色/浅色边角）。
        pos: 滑块位置 0（关）→ 1（开）；grow: 悬停时滑块轻微放大 0→1。
        两者都支持小数，动画中间帧才能画出连续移动的滑块。
        """
        buf = self._new_buf(w, h, bg)
        self._draw(buf, w, h, h / 2.0, track, None, 1)
        d = float(h - 6)                       # 静止时的滑块直径
        span = w - 6.0 - d                     # 滑块可移动的水平距离
        grow_px = 2.0 * max(0.0, min(1.0, grow))
        s = d + 1.0 + grow_px                  # 实际绘制的椭圆外框尺寸
        cx = 3.5 + d / 2.0 + span * max(0.0, min(1.0, pos))
        cy = 3.0 + (d + 1.0) / 2.0
        self._draw(buf, w, h, None, thumb, None, 1,
                   box=(cx - s / 2.0, cy - s / 2.0, s, s))
        return self._encode_png(buf, w, h)

    def mark_png(self, w, h, *, fill, bg, contours):
        """把若干闭合折线轮廓（已换算为像素坐标）用逐个填充的方式画进 w×h 位图。

        用于 GitHub 图标这类矢量图形：曲线先展平成多边形，再由 GDI+ 抗锯齿
        填充（Winding 规则），颜色可以随主题 / 悬停动画任意指定。
        """
        buf = self._new_buf(w, h, bg)
        g = self.g
        bm, gfx = ctypes.c_void_p(), ctypes.c_void_p()
        try:
            if g.GdipCreateBitmapFromScan0(w, h, w * 4, _PF_ARGB32,
                                           buf, ctypes.byref(bm)) != 0:
                raise RuntimeError('GdipCreateBitmapFromScan0 failed')
            if g.GdipGetImageGraphicsContext(bm, ctypes.byref(gfx)) != 0:
                raise RuntimeError('GdipGetImageGraphicsContext failed')
            g.GdipSetSmoothingMode(gfx, 4)
            g.GdipSetPixelOffsetMode(gfx, 2)
            g.GdipSetCompositingQuality(gfx, 2)
            brush = ctypes.c_void_p()
            if g.GdipCreateSolidFill(_argb(fill), ctypes.byref(brush)) != 0:
                raise RuntimeError('GdipCreateSolidFill failed')
            path = ctypes.c_void_p()
            try:
                if g.GdipCreatePath(1, ctypes.byref(path)) != 0:   # Winding
                    raise RuntimeError('GdipCreatePath failed')
                for pts in contours:
                    if len(pts) < 3:
                        continue
                    arr = (_GdiPointF * len(pts))()
                    for k, (px, py) in enumerate(pts):
                        arr[k].x = float(px)
                        arr[k].y = float(py)
                    g.GdipAddPathPolygon(path, arr, len(pts))
                g.GdipFillPath(gfx, brush, path)
            finally:
                if path:
                    g.GdipDeletePath(path)
                g.GdipDeleteBrush(brush)
        finally:
            if gfx:
                g.GdipDeleteGraphics(gfx)
            if bm:
                g.GdipDisposeImage(bm)
        return self._encode_png(buf, w, h)


_GDI = None
_GDI_TRIED = False


def _gdi():
    """懒加载 GDI+（首次绘制时启动，而不是 import 时）。失败返回 None。"""
    global _GDI, _GDI_TRIED
    if not _GDI_TRIED:
        _GDI_TRIED = True
        try:
            _GDI = _Gdiplus()
        except Exception:
            _GDI = None
    return _GDI


def _photo_from_png(png):
    import tkinter as tk
    return tk.PhotoImage(data=base64.b64encode(png), format='png')


def _round_photo(w, h, radius, fill, bg, outline=None, outline_w=1):
    """生成一张 w×h 的抗锯齿圆角位图（已与 bg 底色合成）。"""
    def make():
        gd = _gdi()
        if gd is None:
            raise RuntimeError('GDI+ unavailable')
        return _photo_from_png(gd.png(w, h, radius=radius, fill=fill, bg=bg,
                                      outline=outline, outline_w=outline_w))
    return _cached(('r', w, h, int(radius), fill, bg, outline, outline_w), make)


def _oval_photo(w, h, fill, bg, outline=None):
    """生成一张 w×h 的抗锯齿椭圆位图（已与 bg 底色合成）。"""
    def make():
        gd = _gdi()
        if gd is None:
            raise RuntimeError('GDI+ unavailable')
        return _photo_from_png(gd.png(w, h, radius=None, fill=fill, bg=bg,
                                      outline=outline, oval=True))
    return _cached(('o', w, h, fill, bg, outline), make)


def _switch_photo(w, h, pos, track, thumb, bg, grow=0.0):
    def make():
        gd = _gdi()
        if gd is None:
            raise RuntimeError('GDI+ unavailable')
        return _photo_from_png(gd.switch_png(w, h, track=track, thumb=thumb,
                                             bg=bg, pos=pos, grow=grow))
    return _cached(('s', w, h, round(pos, 4), round(grow, 4), track, thumb, bg), make)


def draw_switch(canvas, w, h, track, thumb, bg, pos=0.0, grow=0.0):
    """在 Canvas 上画整颗 M3 开关（轨道 + 滑块合成一张图，支持动画中间位置）。"""
    if w < 2 or h < 2:
        return []
    pos = max(0.0, min(1.0, float(pos)))
    grow = max(0.0, min(1.0, float(grow)))
    try:
        img = _switch_photo(w, h, pos, track, thumb, bg, grow)
    except Exception:
        img = None
    if img is not None:
        return [canvas.create_image(0, 0, anchor='nw', image=img)]
    # GDI+ 不可用时的矢量回退
    draw_round_rect(canvas, 0, 0, w - 1, h - 1, h // 2, track)
    d = h - 6
    x = 3 + (w - 6 - d) * pos
    draw_oval(canvas, x, 3, x + d, 3 + d, thumb, bg=track)
    return []


def _github_photo(size, fill, bg):
    """生成一张 size×size 的 GitHub 图标位图（已与 bg 底色合成）。"""
    def make():
        gd = _gdi()
        if gd is None:
            raise RuntimeError('GDI+ unavailable')
        return _photo_from_png(gd.mark_png(size, size, fill=fill, bg=bg,
                                           contours=_github_contours(size)))
    return _cached(('gh', int(size), fill, bg), make)


def draw_github(canvas, x, y, size, fill, bg):
    """在 Canvas 的 (x, y) 处画一颗 GitHub mark（左上角对齐）。

    bg 是图标下面的实际底色（有悬停圆底时传圆底色，保证抗锯齿边缘不露边）。
    返回创建的 item id；GDI+ 不可用时退回为文字占位。
    """
    size = int(size)
    if size < 4:
        return None
    try:
        img = _github_photo(size, fill, bg)
        return canvas.create_image(int(x), int(y), anchor='nw', image=img)
    except Exception:
        return canvas.create_text(int(x) + size // 2, int(y) + size // 2,
                                  text='GitHub', fill=fill,
                                  font=('Segoe UI', max(7, size // 4)))


def _canvas_bg(canvas):
    try:
        return canvas.cget('bg')
    except Exception:
        return '#000000'


def draw_round_rect(canvas, x1, y1, x2, y2, radius, fill, outline=None, tags=None, bg=None):
    """在 tkinter Canvas 上画一个抗锯齿圆角矩形（失败时退回矢量拼合法）。

    bg: 该形状下面的底色（默认取 Canvas 自身背景）；圆角与底色半透明混合需要它。
    返回创建的 item id 列表；若给了 tags，会一并打上，方便整体删除/下移。
    """
    xi1, yi1 = int(round(x1)), int(round(y1))
    xi2, yi2 = int(round(x2)), int(round(y2))
    w, h = xi2 - xi1 + 1, yi2 - yi1 + 1
    if w >= 2 and h >= 2:
        try:
            img = _round_photo(w, h, radius, fill, bg or _canvas_bg(canvas), outline)
            item = canvas.create_image(xi1, yi1, anchor='nw', image=img)
            if tags:
                canvas.addtag_withtag(tags, item)
            return [item]
        except Exception:
            pass
    # ---- GDI+ 不可用时的矢量回退 ----
    r = max(0, min(radius, int((xi2 - xi1) / 2), int((yi2 - yi1) / 2)))
    line = dict(fill=fill, outline=outline or fill)
    items = [
        canvas.create_rectangle(xi1 + r, yi1, xi2 - r, yi2, **line),
        canvas.create_rectangle(xi1, yi1 + r, xi2, yi2 - r, **line),
        canvas.create_arc(xi1, yi1, xi1 + 2 * r, yi1 + 2 * r, start=90, extent=90, **line),
        canvas.create_arc(xi2 - 2 * r, yi1, xi2, yi1 + 2 * r, start=0, extent=90, **line),
        canvas.create_arc(xi1, yi2 - 2 * r, xi1 + 2 * r, yi2, start=180, extent=90, **line),
        canvas.create_arc(xi2 - 2 * r, yi2 - 2 * r, xi2, yi2, start=270, extent=90, **line),
    ]
    if tags:
        for it in items:
            canvas.addtag_withtag(tags, it)
    return items


def draw_oval(canvas, x1, y1, x2, y2, fill, bg=None, outline=None, tags=None):
    """在 Canvas 上画抗锯齿椭圆（默认与 Canvas 底色合成，bg 可指定下层颜色）。"""
    xi1, yi1 = int(round(x1)), int(round(y1))
    xi2, yi2 = int(round(x2)), int(round(y2))
    w, h = xi2 - xi1 + 1, yi2 - yi1 + 1
    if w >= 2 and h >= 2:
        try:
            img = _oval_photo(w, h, fill, bg or _canvas_bg(canvas), outline)
            item = canvas.create_image(xi1, yi1, anchor='nw', image=img)
            if tags:
                canvas.addtag_withtag(tags, item)
            return [item]
        except Exception:
            pass
    item = canvas.create_oval(xi1, yi1, xi2, yi2, fill=fill, outline=outline or fill)
    if tags:
        canvas.addtag_withtag(tags, item)
    return [item]


# ---------- 顶层窗口圆角 ----------
def _win_build():
    try:
        return sys.getwindowsversion().build
    except Exception:
        return 0


def round_window(win, radius=20):
    """把顶层窗口裁成圆角（Windows）。

    · Win11 (build ≥ 22000)：用 DWM 原生圆角（抗锯齿 + 原生阴影），radius=0 表示不圆角；
    · Win10 或 DWM 调用失败：退回 SetWindowRgn 的 GDI 圆角区域（无抗锯齿但可用）。
    同时会清掉之前可能残留的 GDI 区域，避免两套裁切叠加。
    """
    try:
        win.update_idletasks()
        w, h = win.winfo_width(), win.winfo_height()
        if w < 2 or h < 2:
            return
        u = ctypes.windll.user32
        g = ctypes.windll.gdi32
        hwnd = win.winfo_id()
        parent = u.GetParent(hwnd)
        top = parent or hwnd

        if _win_build() >= 22000:
            try:
                pref = ctypes.c_int(2 if radius > 0 else 1)   # ROUND / DONOTROUND
                hr = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    top, 33, ctypes.byref(pref), ctypes.sizeof(pref))  # DWMWA_WINDOW_CORNER_PREFERENCE
                if hr == 0:
                    for target in {top, hwnd}:
                        u.SetWindowRgn(target, None, True)
                    return
            except Exception:
                pass

        if radius <= 0:
            for target in {top, hwnd}:
                u.SetWindowRgn(target, None, True)
            return
        for target in {top, hwnd}:
            rgn = g.CreateRoundRectRgn(0, 0, w + 1, h + 1, radius, radius)
            u.SetWindowRgn(target, rgn, True)
    except Exception:
        pass


def set_owner(child, owner):
    """把无边框 Toplevel 变成 owner 的 owned window，保证它始终压在 owner 之上。

    Tk 的 `transient()` 对 overrideredirect 窗口不会设置 Win32 owner
    （GWLP_HWNDPARENT 仍是 0），所以主窗口一被激活（比如截图后回到应用），
    设置窗就会掉到主窗口后面。这里直接补上 Win32 owner 关系。
    """
    try:
        child.update_idletasks()
        u = ctypes.windll.user32
        ch = child.winfo_id()
        ch = u.GetParent(ch) or ch
        oh = owner.winfo_id()
        oh = u.GetParent(oh) or oh
        if not ch or not oh or ch == oh:
            return
        fn = getattr(u, 'SetWindowLongPtrW', None) or u.SetWindowLongW
        fn(ch, -8, oh)                          # GWLP_HWNDPARENT
    except Exception:
        pass
