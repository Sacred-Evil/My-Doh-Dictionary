# -*- coding: utf-8 -*-
"""设置窗口：左侧导航（通用 / DNS 管理 / DoH 管理 / 关于）+ 右侧内容页。

- 通用：界面语言（正常语言名，含繁中）、主题、导入语言 JSON
- DNS 管理：一览全部 DNS，可添加 / 删除 / 恢复默认
- DoH 管理：一览全部域名型 DoH，可添加 / 删除 / 恢复默认
- 关于：图标、软件名、版本、创建日期、GitHub 项目链接
"""
import os
import tkinter as tk
from tkinter import messagebox, filedialog

import paths
from dns_lib import is_ip, is_domain_url
from dropdown import RoundedSelect
from fonts import ui as F
from theme import Motion, draw_round_rect, mix, round_window, set_owner
from widgets import GitHubLink, LabelHover, RoundedCard, PillButton, ScrollArea

NAV = (('general', 'nav_general'),
       ('dns', 'nav_dns'),
       ('doh', 'nav_doh'),
       ('about', 'nav_about'))


class SettingsWindow:
    W, H = 720, 480

    def __init__(self, app):
        self.app = app
        self.page = 'general'
        self._nav_boxes = []
        self._about_img = None
        self._drag = {'x': 0, 'y': 0}

        self.win = tk.Toplevel(app.root)
        self.win.overrideredirect(True)
        self.win.configure(bg=app.c['surface'])
        try:
            self.win.transient(app.root)
        except Exception:
            pass
        rx, ry = app.root.winfo_rootx(), app.root.winfo_rooty()
        rw, rh = app.root.winfo_width(), app.root.winfo_height()
        x = rx + (rw - self.W) // 2
        y = ry + (rh - self.H) // 2
        sw, sh = app.root.winfo_screenwidth(), app.root.winfo_screenheight()
        x = max(16, min(x, sw - self.W - 16))
        y = max(16, min(y, sh - self.H - 48))
        self.win.geometry('%dx%d+%d+%d' % (self.W, self.H, x, y))
        app.set_window_icon(self.win)
        self.win.bind('<Escape>', lambda e: self.close())

        self._build()
        self.win.update_idletasks()
        # overrideredirect 下 Tk 的 transient() 不生效，显式补 Win32 owner，
        # 否则主窗口被激活（截图回来、切回应用等）时设置窗会掉到后面没法点。
        set_owner(self.win, app.root)
        self.win.lift()
        try:
            self.win.focus_force()
        except Exception:
            pass
        self.win.after(50, self._round)
        self.win.after(120, self._round)

    # ---------- 基础 ----------
    def _round(self):
        if self.win.winfo_exists():
            round_window(self.win, 22)

    def t(self, key):
        return self.app.t(key)

    def close(self):
        try:
            self.win.destroy()
        except Exception:
            pass
        if getattr(self.app, 'settings_win', None) is self:
            self.app.settings_win = None

    def lift(self):
        try:
            self.win.lift()
            self.win.focus_force()
        except Exception:
            pass

    def _drag_start(self, e):
        self._drag['x'], self._drag['y'] = e.x, e.y

    def _drag_move(self, e):
        self.win.geometry('+%d+%d' % (e.x_root - self._drag['x'], e.y_root - self._drag['y']))

    def _rebuild(self):
        self._build()
        self.win.after(30, self._round)

    # ---------- 整体骨架 ----------
    def _build(self):
        for w in self.win.winfo_children():
            w.destroy()
        self._pages = {}
        c = self.app.c
        self.win.configure(bg=c['surface'])

        bar = tk.Frame(self.win, bg=c['surface'], height=46)
        bar.pack(fill='x')
        bar.pack_propagate(False)
        bar.bind('<ButtonPress-1>', self._drag_start)
        bar.bind('<B1-Motion>', self._drag_move)
        title = tk.Label(bar, text=self.t('settings'), bg=c['surface'], fg=c['on_surface'],
                         font=F(12, 'bold'))
        title.pack(side='left', padx=20)
        title.bind('<ButtonPress-1>', self._drag_start)
        title.bind('<B1-Motion>', self._drag_move)
        dot = tk.Label(bar, text='●', fg=c['win_close'], bg=c['surface'],
                       font=F(14), cursor='hand2', padx=6, pady=2)
        dot.pack(side='right', padx=10)
        dot.bind('<Button-1>', lambda e: self.close())
        LabelHover(dot, c['surface'], mix(c['surface'], c['win_close'], 0.16))

        body = tk.Frame(self.win, bg=c['surface'])
        body.pack(fill='both', expand=True, padx=14, pady=(0, 14))
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        self.nav = tk.Canvas(body, bg=c['surface'], highlightthickness=0, bd=0, width=150)
        self.nav.grid(row=0, column=0, sticky='ns', padx=(0, 12))
        self._nav_hover_key = None
        self._nav_hovering = False
        self._nav_anim = Motion(self.nav, self._paint_nav)
        self._nav_anim.set('fade', 0.0)
        self.nav.bind('<Configure>', lambda e: self._paint_nav())
        self.nav.bind('<Button-1>', self._nav_click)
        self.nav.bind('<Motion>', self._nav_motion)
        self.nav.bind('<Leave>', self._nav_leave)

        card = RoundedCard(body, fill=c['container'], outer=c['surface'], radius=18, height=380)
        card.grid(row=0, column=1, sticky='nsew')
        self.page_card = card
        self.page_frame = card.body

        self._paint_nav()
        self.show_page(self.page)

    # ---------- 左侧导航 ----------
    def _paint_nav(self, _event=None):
        try:
            if not self.nav.winfo_exists():
                return
            c = self.app.c
            w, h = self.nav.winfo_width(), self.nav.winfo_height()
        except Exception:
            return
        if w < 2 or h < 2:
            return
        self.nav.delete('all')
        self._nav_boxes = []
        anim = getattr(self, '_nav_anim', None)
        fade = anim.get('fade') if anim is not None else 0.0
        hk = self._nav_hover_key if fade > 0.002 else None
        y = 6
        for key, label_key in NAV:
            box = (4, y, w - 4, y + 40)
            self._nav_boxes.append((key, box))
            if key == self.page:
                draw_round_rect(self.nav, box[0], box[1], box[2], box[3], 20, c['sec_container'])
                fg = c['on_sec_container']
                weight = 'bold'
            elif key == hk:
                # 悬停底色淡入：从页面底色平滑混到高亮色
                draw_round_rect(self.nav, box[0], box[1], box[2], box[3], 20,
                                mix(c['surface'], c['high'], fade))
                fg = mix(c['on_variant'], c['on_surface'], fade)
                weight = 'normal'
            else:
                fg = c['on_variant']
                weight = 'normal'
            self.nav.create_text(18, y + 20, text=self.t(label_key), anchor='w',
                                 fill=fg, font=F(10, weight))
            y += 46

    def _nav_hover(self, y):
        for key, box in self._nav_boxes:
            if box[1] <= y <= box[3]:
                return key
        return None

    def _nav_motion(self, e):
        hk = self._nav_hover(e.y)
        if hk == self._nav_hover_key and self._nav_hovering:
            return                      # 悬停项没变就不重绘，减少鼠标移动时的掉帧
        self._nav_hovering = True
        if hk != self._nav_hover_key:
            self._nav_hover_key = hk
            self._nav_anim.set('fade', 0.0)
        self._nav_anim.to('fade', 1.0, 130)
        try:
            self.nav.configure(cursor='hand2' if hk else '')
        except Exception:
            pass

    def _nav_leave(self, _e=None):
        self._nav_hovering = False
        self._nav_anim.to('fade', 0.0, 140)
        try:
            self.nav.configure(cursor='')
        except Exception:
            pass

    def _nav_click(self, e):
        hk = self._nav_hover(e.y)
        if hk and hk != self.page:
            self.show_page(hk)

    def show_page(self, key, refresh=False):
        """切换右侧页面；每一页首次打开时构建并缓存，之后切换只是置顶，不再重建控件。"""
        self.page = key
        if not getattr(self, 'page_frame', None) or not self.page_frame.winfo_exists():
            return
        pages = getattr(self, '_pages', None)
        if pages is None:
            pages = self._pages = {}
        for ch in list(self.page_frame.winfo_children()):
            if ch not in pages.values():
                ch.destroy()
        if refresh and key in pages:
            try:
                pages.pop(key).destroy()
            except Exception:
                pass
        frame = pages.get(key)
        if frame is None or not frame.winfo_exists():
            frame = tk.Frame(self.page_frame, bg=self.app.c['container'])
            frame.place(x=0, y=0, relwidth=1, relheight=1)
            pages[key] = frame
            outer_frame = self.page_frame
            self.page_frame = frame
            try:
                {
                    'general': self._page_general,
                    'dns': self._page_dns,
                    'doh': self._page_doh,
                    'about': self._page_about,
                }[key]()
            finally:
                self.page_frame = outer_frame
        for k, fr in pages.items():
            try:
                if fr.winfo_exists():
                    fr.place(x=0, y=0, relwidth=1, relheight=1)
                    if k == key:
                        fr.lift()
            except Exception:
                pass
        self._paint_nav()

    # ---------- 通用 ----------
    def _page_general(self):
        c = self.app.c
        p = self.page_frame

        tk.Label(p, text=self.t('language'), bg=c['container'], fg=c['on_variant'],
                 font=F(9, 'bold')).pack(anchor='w', padx=20, pady=(18, 5))
        lang_opts = [{'value': code, 'title': self.app.lang_name(code), 'sub': '', 'right': None}
                     for code in self.app.lang_codes()]
        sel = RoundedSelect(p, c, outer=c['container'], field=c['high'],
                            field_hover=c['highest'], width=320, height=40,
                            on_change=self._change_lang)
        sel.set_options(lang_opts)
        sel.set(self.app.lang)
        sel.pack(anchor='w', padx=20)

        tk.Label(p, text=self.t('theme'), bg=c['container'], fg=c['on_variant'],
                 font=F(9, 'bold')).pack(anchor='w', padx=20, pady=(16, 5))
        theme_opts = [{'value': 'dark', 'title': self.t('dark'), 'sub': '', 'right': None},
                      {'value': 'light', 'title': self.t('light'), 'sub': '', 'right': None}]
        th = RoundedSelect(p, c, outer=c['container'], field=c['high'],
                           field_hover=c['highest'], width=320, height=40,
                           on_change=self._change_theme)
        th.set_options(theme_opts)
        th.set('dark' if self.app.dark else 'light')
        th.pack(anchor='w', padx=20)

        tk.Label(p, text=self.t('custom_lang'), bg=c['container'], fg=c['on_variant'],
                 font=F(9, 'bold')).pack(anchor='w', padx=20, pady=(18, 5))
        btn_row = tk.Frame(p, bg=c['container'])
        btn_row.pack(anchor='w', padx=20)
        self._small_button(btn_row, self.t('import'), self._import_lang, 'pri', outer=c['container']).pack(side='left')

    def _change_lang(self, code):
        if code == self.app.lang or code not in self.app.langs:
            return
        self.app.switch_lang(code)
        self._rebuild()

    def _change_theme(self, value):
        want_dark = (value == 'dark')
        if want_dark != self.app.dark:
            self.app.toggle_theme()
            self._rebuild()

    def _import_lang(self):
        path = filedialog.askopenfilename(parent=self.win, filetypes=[('JSON', '*.json')])
        if not path:
            return
        try:
            key = self.app.import_language(path)
            self.app.switch_lang(key)
            self._rebuild()
        except Exception as e:
            messagebox.showerror(self.t('err'), str(e), parent=self.win)

    # ---------- DNS 管理 ----------
    def _page_dns(self):
        c = self.app.c
        p = self.page_frame
        top = tk.Frame(p, bg=c['container'])
        top.pack(fill='x', padx=18, pady=(14, 8))
        tk.Label(top, text=self.t('nav_dns'), bg=c['container'], fg=c['on_surface'],
                 font=F(12, 'bold')).pack(side='left')
        self._small_button(top, self.t('add'), self._add_dns_form, 'pri').pack(side='right')
        self._small_button(top, self.t('restore_defaults'), self._restore_defaults, 'out').pack(side='right', padx=8)

        area = ScrollArea(p, bg=c['container'], thumb=c['outline'], track=c['high'],
                          width=460, height=300)
        area.pack(fill='both', expand=True, padx=(10, 6), pady=(0, 10))
        self._fill_rows(area, self.app.lib.dns_rows(), self._dns_row)

    def _fill_rows(self, area, rows, maker, chunk=12):
        """分批往滚动区塞条目：先瞬间显示页头/按钮，条目在几十毫秒内陆续补齐，
        不会点一下「DNS 管理」就整窗卡住。"""
        inner = area.inner
        total = len(rows)
        state = {'i': 0}

        def feed():
            try:
                if not area.winfo_exists():
                    return
                end = min(total, state['i'] + chunk)
                for item in rows[state['i']:end]:
                    maker(inner, item)
                state['i'] = end
                area.refresh()
                if end < total:
                    self.win.after(1, feed)
            except Exception:
                pass

        if total == 0:
            area.refresh()
        else:
            feed()

    def _dns_row(self, parent, row):
        """单个 IP 一行：IP 主标题 + 地区 · 服务商 · 协议，右侧移除按钮。"""
        c = self.app.c
        card = RoundedCard(parent, fill=c['high'], outer=c['container'], radius=12, height=50)
        card.pack(fill='x', padx=2, pady=3)
        body = card.body
        left = tk.Frame(body, bg=c['high'])
        left.pack(side='left', fill='x', expand=True, padx=(8, 0))
        tk.Label(left, text=row['ip'], bg=c['high'], fg=c['on_surface'],
                 font=('Consolas', 11, 'bold')).pack(anchor='w')
        fam_txt = self.t('v4') if row['family'] == 'v4' else self.t('v6')
        tk.Label(left, text='%s · %s · %s' % (row['region'], row['name'], fam_txt),
                 bg=c['high'], fg=c['on_variant'], font=F(8)).pack(anchor='w')
        PillButton(body, self.t('remove'), lambda ip=row['ip']: self._remove_dns(ip),
                   outer=c['high'], bg=c['highest'], fg=c['error'],
                   active_bg=c['error'], active_fg=c['surface'],
                   width=60, height=26, font=F(8, 'bold')).pack(side='right', padx=8)

    def _remove_dns(self, ip):
        self.app.lib.remove_dns(ip)
        self.app.on_library_changed()
        self.show_page('dns', refresh=True)

    def _restore_defaults(self):
        self.app.lib.restore_defaults()
        self.app.on_library_changed()
        self.show_page(self.page, refresh=True)

    def _add_dns_form(self):
        # DNS 只管 DNS：DoH 模板在「DoH 管理」里单独维护
        specs = [('name', self.t('name'), '', ''),
                 ('region', self.t('region'), '', 'US'),
                 ('v4', self.t('ipv4_list'), '', '1.1.1.1, 1.0.0.1'),
                 ('v6', self.t('ipv6_list'), '', '2606:4700::1111')]

        def submit(vals):
            import re
            name = vals.get('name', '').strip()
            reg = vals.get('region', '').strip().upper() or '--'
            if not name:
                raise ValueError(self.t('err_need_name'))
            v4 = [x for x in re.split(r'[,，;；\s]+', vals.get('v4', '')) if x]
            v6 = [x for x in re.split(r'[,，;；\s]+', vals.get('v6', '')) if x]
            for ip in v4:
                if ':' in ip or not is_ip(ip):
                    raise ValueError('%s %s' % (self.t('err_bad_ip'), ip))
            for ip in v6:
                if ':' not in ip or not is_ip(ip):
                    raise ValueError('%s %s' % (self.t('err_bad_ip'), ip))
            if not v4 and not v6:
                raise ValueError(self.t('err_no_ip'))
            try:
                self.app.lib.add_dns(reg, name, v4, v6)
            except ValueError as ex:
                raise ValueError('%s %s' % (self.t('err_exists'), ex))
            self.app.on_library_changed()
            self.show_page('dns', refresh=True)

        self._form_dialog(self.t('add_dns'), specs, submit)

    # ---------- DoH 管理 ----------
    def _page_doh(self):
        c = self.app.c
        p = self.page_frame
        top = tk.Frame(p, bg=c['container'])
        top.pack(fill='x', padx=18, pady=(14, 8))
        tk.Label(top, text=self.t('nav_doh'), bg=c['container'], fg=c['on_surface'],
                 font=F(12, 'bold')).pack(side='left')
        self._small_button(top, self.t('add'), self._add_doh_form, 'pri').pack(side='right')
        self._small_button(top, self.t('restore_defaults'), self._restore_defaults, 'out').pack(side='right', padx=8)

        area = ScrollArea(p, bg=c['container'], thumb=c['outline'], track=c['high'],
                          width=460, height=300)
        area.pack(fill='both', expand=True, padx=(10, 6), pady=(0, 10))
        self._fill_rows(area, self.app.lib.doh_entries(), self._doh_row, chunk=6)

    def _doh_row(self, parent, entry):
        c = self.app.c
        card = RoundedCard(parent, fill=c['high'], outer=c['container'], radius=12, height=52)
        card.pack(fill='x', padx=2, pady=3)
        body = card.body
        left = tk.Frame(body, bg=c['high'])
        left.pack(side='left', fill='x', expand=True, padx=(8, 0))
        tk.Label(left, text='%s · %s' % (entry['region'], entry['name']), bg=c['high'],
                 fg=c['on_surface'], font=F(10, 'bold')).pack(anchor='w')
        tk.Label(left, text=entry['url'], bg=c['high'], fg=c['on_variant'],
                 font=F(8)).pack(anchor='w')
        PillButton(body, self.t('remove'), lambda u=entry['url']: self._remove_doh(u),
                   outer=c['high'], bg=c['highest'], fg=c['error'],
                   active_bg=c['error'], active_fg=c['surface'],
                   width=60, height=26, font=F(8, 'bold')).pack(side='right', padx=8)

    def _remove_doh(self, url):
        self.app.lib.remove_doh(url)
        self.app.on_library_changed()
        self.show_page('doh', refresh=True)

    def _add_doh_form(self):
        specs = [('name', self.t('name'), '', ''),
                 ('region', self.t('region'), '', 'US'),
                 ('url', self.t('doh_url'), 'https://', 'https://example.com/dns-query')]

        def submit(vals):
            name = vals.get('name', '').strip() or 'Custom'
            reg = vals.get('region', '').strip().upper() or '--'
            url = vals.get('url', '').strip()
            if not is_domain_url(url):
                raise ValueError(self.t('err_bad_doh'))
            if any(e['url'] == url for e in self.app.lib.doh_entries()):
                raise ValueError(self.t('err_exists'))
            self.app.lib.add_doh(reg, name, url)
            self.app.on_library_changed()
            self.show_page('doh', refresh=True)

        self._form_dialog(self.t('add_doh'), specs, submit)

    # ---------- 关于 ----------
    def _page_about(self):
        c = self.app.c
        p = self.page_frame
        wrap = tk.Frame(p, bg=c['container'])
        wrap.pack(expand=True, fill='both')
        img = self.app._load_icon_image(96)
        if img is not None:
            self._about_img = img
            tk.Label(wrap, image=img, bg=c['container']).pack(pady=(24, 8))
        tk.Label(wrap, text=paths.APP_NAME, bg=c['container'], fg=c['on_surface'],
                 font=F(18, 'bold')).pack()
        tk.Label(wrap, text='%s  v%s' % (self.t('about_version'), paths.VERSION),
                 bg=c['container'], fg=c['primary'],
                 font=F(10, 'bold')).pack(pady=(8, 2))
        tk.Label(wrap, text='%s  %s' % (self.t('about_created'), paths.CREATED.replace('-', '/')),
                 bg=c['container'], fg=c['on_variant'],
                 font=F(9)).pack(pady=(0, 12))
        tk.Label(wrap, text=self.t('about_desc'), bg=c['container'], fg=c['on_variant'],
                 font=F(9)).pack()
        # GitHub 项目入口：图标按钮，悬停有圆底淡入与轻微放大，点击用系统默认浏览器打开
        GitHubLink(wrap, paths.GITHUB_URL, outer=c['container'],
                   fg=c['on_variant'], hover_fg=c['primary'],
                   size=30, pad=10).pack(pady=(14, 0))

    # ---------- 小工具 ----------
    def _small_button(self, parent, text, fn, kind, outer=None):
        c = self.app.c
        if kind == 'pri':
            bg, fg, ab, af = c['primary'], c['on_primary'], c['on_pri_container'], c['on_primary']
        else:
            bg, fg, ab, af = c['high'], c['on_surface'], c['highest'], c['on_surface']
        return PillButton(parent, text, fn, outer=outer or c['container'], bg=bg, fg=fg,
                          active_bg=ab, active_fg=af, width=70, height=30,
                          font=F(8, 'bold'))

    def _form_dialog(self, title, specs, on_submit):
        """无边框小表单对话框：specs = [(key, label, default, hint)]。

        高度按内容实际需求动态计算，按钮行固定贴在底部，
        字段再多也不会把「保存 / 取消」挤出窗口。
        """
        c = self.app.c
        W = 460
        dlg = tk.Toplevel(self.win)
        dlg.overrideredirect(True)
        dlg.configure(bg=c['surface'])
        dlg.withdraw()
        self.app.set_window_icon(dlg)
        try:
            dlg.transient(self.win)
        except Exception:
            pass

        drag = {'x': 0, 'y': 0}

        def ds(e):
            drag['x'], drag['y'] = e.x, e.y

        def dm(e):
            dlg.geometry('+%d+%d' % (e.x_root - drag['x'], e.y_root - drag['y']))

        bar = tk.Frame(dlg, bg=c['surface'], height=46)
        bar.pack(fill='x')
        bar.pack_propagate(False)
        bar.bind('<ButtonPress-1>', ds)
        bar.bind('<B1-Motion>', dm)
        tl = tk.Label(bar, text=title, bg=c['surface'], fg=c['on_surface'],
                      font=F(11, 'bold'))
        tl.pack(side='left', padx=18)
        tl.bind('<ButtonPress-1>', ds)
        tl.bind('<B1-Motion>', dm)

        def cancel():
            try:
                dlg.grab_release()
            except Exception:
                pass
            dlg.destroy()

        dot = tk.Label(bar, text='●', fg=c['win_close'], bg=c['surface'],
                       font=F(13), cursor='hand2', padx=6, pady=2)
        dot.pack(side='right', padx=12)
        dot.bind('<Button-1>', lambda e: cancel())
        LabelHover(dot, c['surface'], mix(c['surface'], c['win_close'], 0.16))

        entries = {}

        def submit(*_a):
            vals = {k: v.get() for k, v in entries.items()}
            try:
                on_submit(vals)
            except Exception as ex:
                messagebox.showerror(self.t('err'), str(ex), parent=dlg)
                return
            try:
                dlg.grab_release()
            except Exception:
                pass
            dlg.destroy()

        # 按钮行先贴底（side='bottom'），输入区再填满中间剩余空间
        btn_row = tk.Frame(dlg, bg=c['surface'])
        btn_row.pack(side='bottom', fill='x', padx=18, pady=10)
        PillButton(btn_row, self.t('cancel'), cancel, outer=c['surface'],
                   bg=c['high'], fg=c['on_surface'],
                   active_bg=c['highest'], active_fg=c['on_surface'],
                   width=68, height=32, font=F(9, 'bold')).pack(side='right')
        PillButton(btn_row, self.t('save'), submit, outer=c['surface'],
                   bg=c['primary'], fg=c['on_primary'],
                   active_bg=c['on_pri_container'], active_fg=c['on_primary'],
                   width=76, height=32, font=F(9, 'bold')).pack(side='right', padx=(0, 8))

        body = tk.Frame(dlg, bg=c['surface'])
        body.pack(fill='both', expand=True, padx=18)
        for key, label, default, hint in specs:
            tk.Label(body, text=label, bg=c['surface'], fg=c['on_variant'],
                     font=F(8, 'bold')).pack(anchor='w', pady=(4, 2))
            e = tk.Entry(body, bg=c['high'], fg=c['on_surface'], insertbackground=c['on_surface'],
                         relief='flat', highlightthickness=1,
                         highlightbackground=c['outline_variant'], highlightcolor=c['primary'],
                         font=F(10))
            if default:
                e.insert(0, default)
            e.pack(fill='x', ipady=5)
            entries[key] = e
            if hint:
                tk.Label(body, text=hint, bg=c['surface'], fg=c['outline'],
                         font=F(7)).pack(anchor='w')

        dlg.bind('<Return>', lambda e: submit())
        dlg.bind('<Escape>', lambda e: cancel())

        # 按实际内容请求高度定尺寸，并相对设置窗口居中
        dlg.update_idletasks()
        req = dlg.winfo_reqheight()
        H = max(200, req)
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        H = min(H, sh - 96)
        x = self.win.winfo_rootx() + (self.W - W) // 2
        y = self.win.winfo_rooty() + (self.H - H) // 2
        x = max(12, min(x, sw - W - 12))
        y = max(12, min(y, sh - H - 56))
        dlg.geometry('%dx%d+%d+%d' % (W, H, x, y))
        dlg.deiconify()
        dlg.update_idletasks()
        set_owner(dlg, self.win)
        dlg.lift()
        try:
            dlg.focus_force()
            dlg.grab_set()
        except Exception:
            pass
        round_window(dlg, 18)
        first = next(iter(entries.values()), None)
        if first is not None:
            first.focus_set()
