# -*- coding: utf-8 -*-
"""主窗口：标题栏、系统状态卡、IPv4/IPv6 双列设置、操作按钮。"""
import ctypes
import json
import os
import queue
import threading
import tkinter as tk
from tkinter import messagebox, filedialog

import core
import notify
import paths
import fonts
from dns_lib import short_url
from fonts import ui as F
from dropdown import RoundedSelect
from store import Library
from theme import DARK, LIGHT, mix, round_window
from widgets import LabelHover, RoundedCard, PillButton, RoundedHeader, PillSwitch, text_width

APP = paths.APP
ELEVATED_FLAG = '--mdd-elevated'


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title(paths.APP_NAME)
        self.W, self.H = 780, 522
        self.root.geometry(self._normal_geometry())
        self.root.minsize(self.W, self.H)
        self.root.resizable(False, False)
        self.root.overrideredirect(True)
        self.root.attributes('-topmost', False)
        self._max = False
        self._drag = {'x': 0, 'y': 0}
        self.settings_win = None

        self.langs = {}
        self.lang = 'zh-CN'
        self.dark = True
        self.lib = Library()
        self.adapter = ''
        self.adapters = []
        self.state = {'dns4': [], 'dns6': [], 'doh': {}}
        self.state_loaded = False
        self.ms4, self.ms6 = {}, {}
        self.ui_queue = queue.Queue()
        self._icon = None
        self._busy = False
        self._state_token = 0
        # 开关写入的防抖 / 合并队列：快速连点多个开关时只写最新意图，不丢点击、不倒退状态
        self._switch_after = None
        self._switch_dirty = False
        self._switch_busy = False
        # 点「应用」时若后台仍在写，登记排队而不是静默丢弃
        self._pending_apply = False
        self.sw_doh_main, self.sw_doh_back = {}, {}
        self.sw_fb_main, self.sw_fb_back = {}, {}

        self.load_language_files()
        self.set_window_icon(self.root)
        self.apply_palette()
        self.build()
        self.root.after(60, self.apply_round)

        # 先把窗口显示出来并带到最前（不要等 PowerShell，否则要黑等 5-6 秒）
        self.show_window()
        self.root.after(140, self.bring_to_front)

        self.pump_ui_queue()
        threading.Thread(target=self.init_worker, daemon=True).start()
        threading.Thread(target=self.ping_worker, daemon=True).start()

    # ---------- 图标 ----------
    def set_window_icon(self, win):
        ico = paths.bundled(paths.ICON_ICO)
        try:
            if os.path.exists(ico):
                win.iconbitmap(ico)
        except Exception:
            pass

    def _load_icon_image(self, size=64):
        """把打包的 icon.png 加载成标题栏/关于页可用的小图（失败返回 None）。"""
        try:
            png = paths.bundled(paths.ICON_PNG)
            if not os.path.exists(png):
                return None
            img = tk.PhotoImage(file=png)
            sub = max(1, img.width() // size)
            if sub > 1:
                img = img.subsample(sub, sub)
            return img
        except Exception:
            return None

    # ---------- 窗口启动 / 置前 ----------
    def _top_hwnd(self):
        u = ctypes.windll.user32
        h = self.root.winfo_id()
        p = u.GetParent(h)
        return p or h

    def show_window(self):
        try:
            self.root.deiconify()
            self.root.update_idletasks()
            self.root.update()
        except Exception:
            pass

    def bring_to_front(self):
        """把窗口带到最前，并给它加任务栏按钮，防止被别的窗口盖住后找不到。"""
        try:
            u = ctypes.windll.user32
            hwnd = self._top_hwnd()
            GWL_EXSTYLE = -20
            ex = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
            ex2 = (ex & ~0x80) | 0x40000      # 去掉 WS_EX_TOOLWINDOW，加 WS_EX_APPWINDOW
            if ex2 != ex:
                u.SetWindowLongW(hwnd, GWL_EXSTYLE, ex2)
                u.ShowWindow(hwnd, 0)
                u.ShowWindow(hwnd, 5)
            self.root.lift()
            self.root.attributes('-topmost', True)
            self.root.focus_force()
            u.BringWindowToTop(hwnd)
            u.SetForegroundWindow(hwnd)
            self.root.after(280, self._drop_topmost)
        except Exception:
            pass

    def _drop_topmost(self):
        try:
            self.root.attributes('-topmost', False)
        except Exception:
            pass

    def apply_round(self):
        round_window(self.root, 0 if self._max else 26)

    # ---------- 后台初始化 ----------
    def init_worker(self):
        try:
            adapters, st = core.probe_initial()
        except Exception:
            adapters, st = ['(default)'], None
        self.ui_queue.put(lambda: self.on_initial(adapters, st))

    def on_initial(self, adapters, st):
        self.adapters = adapters
        if self.adbox is not None:
            opts = [{'value': a, 'title': a, 'sub': ''} for a in adapters]
            self.adbox.set_options(opts)
            self.adbox.set(adapters[0])
        self.adapter = adapters[0]
        if st is not None:
            self.apply_state(st)
        else:
            self.refresh_current()

    def refresh_worker(self, tok=None):
        try:
            alias = self.adapter
            st = core.probe_state(alias) if alias else {}
        except Exception:
            st = {}
        self.ui_queue.put(lambda: self._refresh_done(tok, st))

    def has_unsaved_selections(self):
        """界面上是否存在尚未点「应用」落盘的 DNS / DoH 下拉选择。"""
        for fam in ('v4', 'v6'):
            cur = self.fam_ips(fam)
            sys_vals = {
                'main': cur[0] if len(cur) > 0 else '',
                'backup': cur[1] if len(cur) > 1 else '',
                'doh': self.doh_for(fam, cur[0]) if len(cur) > 0 else '',
                'backupdoh': self.doh_for(fam, cur[1]) if len(cur) > 1 else '',
            }
            for key, sys_val in sys_vals.items():
                sel = getattr(self, fam + '_' + key, None)
                if sel is not None and sel.winfo_exists() and sel.get() != sys_val:
                    return True
        return False

    def apply_state(self, st, force=False):
        """把系统状态同步到界面。

        force=False（后台探测 / 开关写入回读）：首次加载时对齐系统当前 DNS / DoH；
          此后只更新状态条与开关，保留用户尚未点「应用」的下拉选择，避免先前设置被回滚。
        force=True（应用 / 恢复自动成功落盘 / 切换网卡）：下拉框对齐到系统状态。
        """
        if not self.root.winfo_exists():
            return
        # 首次拿到系统状态时，下拉框还是空的，必须无条件对齐系统值，
        # 否则空值会被误判为「用户尚未落盘的选择」而显示不出当前 DNS / DoH
        first_load = not self.state_loaded
        self.state = st or {'dns4': [], 'dns6': [], 'doh': {}}
        self.state_loaded = True
        self.update_status_text()
        # 有尚未落盘的开关意图时，不让旧状态把开关拨回去
        if not (self._switch_dirty or self._switch_busy):
            self.sync_switches()
        prefer = True if (force or first_load) else not self.has_unsaved_selections()
        for fam in ('v4', 'v6'):
            self.rebuild_options(fam, prefer_system=prefer)

    def _refresh_done(self, tok, st):
        # 若期间已发起更新的探测（或刚完成一次写入），丢弃旧的探测结果，避免状态回跳
        if tok != self._state_token or not self.root.winfo_exists():
            return
        # 切换网卡后，旧网卡上未落盘的选择不该带到新网卡
        force = getattr(self, '_adapter_switching', False)
        self._adapter_switching = False
        self.apply_state(st, force=force)

    # ---------- 语言 ----------
    def _load_langs_from(self, folder):
        if not os.path.isdir(folder):
            return
        for fn in sorted(os.listdir(folder)):
            if fn.lower().endswith('.json'):
                try:
                    with open(os.path.join(folder, fn), encoding='utf-8') as f:
                        d = json.load(f)
                    if isinstance(d, dict) and d:
                        self.langs[os.path.splitext(fn)[0]] = d
                except Exception:
                    pass

    def load_language_files(self):
        # 内置语言包（随 exe 打包，只读）
        self._load_langs_from(paths.bundled('langs'))
        # 用户目录里的自定义/覆盖语言包（data/langs，优先）
        self._load_langs_from(paths.DATA_LANGS)
        # 恢复偏好
        cfg = paths.load_json(paths.CONFIG, {}) or {}
        if cfg.get('lang') in self.langs:
            self.lang = cfg['lang']
        self.dark = bool(cfg.get('dark', True))
        fonts.set_lang(self.lang)

    def lang_name(self, code):
        d = self.langs.get(code, {})
        return d.get('_name') or code

    def lang_codes(self):
        base = ['zh-CN', 'zh-TW', 'en', 'ja', 'ko']
        codes = [c for c in base if c in self.langs]
        for c in sorted(self.langs):
            if c not in codes:
                codes.append(c)
        return codes

    def t(self, key):
        return self.langs.get(self.lang, {}).get(key, key)

    def apply_palette(self):
        self.c = DARK if self.dark else LIGHT

    # ---------- 窗口按钮 ----------
    def _work_area(self):
        """屏幕工作区（排除任务栏），用于真正居中显示。"""
        class RECT(ctypes.Structure):
            _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long),
                        ('right', ctypes.c_long), ('bottom', ctypes.c_long)]
        r = RECT()
        try:
            if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):
                w, h = r.right - r.left, r.bottom - r.top
                if w > 0 and h > 0:
                    return r.left, r.top, w, h
        except Exception:
            pass
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def _normal_geometry(self):
        ax, ay, aw, ah = self._work_area()
        return '%dx%d+%d+%d' % (self.W, self.H,
                                ax + (aw - self.W) // 2,
                                ay + (ah - self.H) // 2)

    def drag_start(self, e):
        self._drag['x'], self._drag['y'] = e.x, e.y

    def drag_move(self, e):
        if self._max:
            return
        self.root.geometry('+%d+%d' % (e.x_root - self._drag['x'], e.y_root - self._drag['y']))

    def win_min(self):
        # overrideredirect(True) 下 Tk 的 iconify() 无效，直接走 Win32 ShowWindow
        try:
            ctypes.windll.user32.ShowWindowAsync(self._top_hwnd(), 6)  # SW_MINIMIZE
        except Exception:
            try:
                self.root.iconify()
            except Exception:
                pass

    def win_max(self):
        if self._max:
            self._max = False
            self.root.geometry(self._normal_geometry())
        else:
            ax, ay, aw, ah = self._work_area()
            self._max = True
            self.root.geometry('%dx%d+%d+%d' % (aw, ah, ax, ay))
        self.root.after(60, self.apply_round)
        self.root.after(80, self.build)
        self.root.after(120, self.refresh_current)

    def win_close(self):
        self.root.destroy()

    def pump_ui_queue(self):
        try:
            while True:
                self.ui_queue.get_nowait()()
        except queue.Empty:
            pass
        try:
            if self.root.winfo_exists():
                self.root.after(40, self.pump_ui_queue)
        except Exception:
            pass

    # ---------- 系统状态 ----------
    def refresh_current(self):
        if not self.root.winfo_exists():
            return
        self._state_token += 1
        tok = self._state_token
        threading.Thread(target=self.refresh_worker, args=(tok,), daemon=True).start()

    def doh_info(self, ip):
        return self.state.get('doh', {}).get(ip, {'tpl': '', 'flags': 0})

    def doh_for(self, fam, ip):
        return self.doh_info(ip).get('tpl', '') if ip else ''

    def fam_ips(self, fam):
        return self.state.get('dns4' if fam == 'v4' else 'dns6', [])

    def doh_enabled_at(self, fam, idx):
        """主（0）/ 备（1）槽位当前的 DoH 启用状态。"""
        ips = self.fam_ips(fam)
        if idx >= len(ips):
            return False
        info = self.doh_info(ips[idx])
        return bool(info.get('tpl') and core.flags_enabled(info.get('flags', 0)))

    def doh_fallback_at(self, fam, idx):
        """主（0）/ 备（1）槽位当前的明文回退状态（仅对已启用 DoH 的槽位有意义）。"""
        ips = self.fam_ips(fam)
        if idx >= len(ips):
            return False
        info = self.doh_info(ips[idx])
        flags = info.get('flags', 0)
        return bool(info.get('tpl') and core.flags_enabled(flags)
                    and core.flags_fallback(flags))

    def sync_switches(self):
        for fam in ('v4', 'v6'):
            for store, idx in ((self.sw_doh_main, 0), (self.sw_doh_back, 1)):
                sw = store.get(fam)
                if sw is not None and sw.winfo_exists():
                    sw.set(self.doh_enabled_at(fam, idx))
            for store, idx in ((self.sw_fb_main, 0), (self.sw_fb_back, 1)):
                sw = store.get(fam)
                if sw is not None and sw.winfo_exists():
                    sw.set(self.doh_fallback_at(fam, idx))

    def update_status_text(self):
        if not hasattr(self, 'status_var'):
            return
        if not getattr(self, 'state_loaded', False):
            self.status_var.set(self.t('loading_state'))
            return
        s = self.state

        def side(fam):
            ips = s.get('dns4', []) if fam == 'v4' else s.get('dns6', [])
            if not ips:
                return self.t('dhcp')
            parts = []
            for ip in ips[:2]:
                info = self.doh_info(ip)
                tpl = info.get('tpl', '')
                if tpl and core.flags_enabled(info.get('flags', 0)):
                    parts.append('%s [DoH✓]' % ip)
                else:
                    parts.append('%s [%s]' % (ip, self.t('plain')))
            return '   '.join(parts)

        self.status_var.set('%s: %s\n%s: %s' % (self.t('v4'), side('v4'), self.t('v6'), side('v6')))

    def set_status(self, color, text):
        lbl = getattr(self, 'status_main_lbl', None)
        if lbl is not None and lbl.winfo_exists():
            lbl.configure(text=text, fg=color)

    # ---------- 选项构建 ----------
    def all_entries(self):
        return self.lib.dns_entries()

    def lookup(self, ip):
        return self.lib.find(ip)

    def pool_ips(self, fam):
        idx = 2 if fam == 'v4' else 3
        out = []
        for entry in self.all_entries():
            for ip in entry[idx]:
                if ip not in out:
                    out.append(ip)
        cur = self.state.get('dns4', []) if fam == 'v4' else self.state.get('dns6', [])
        for ip in cur:
            if ip and ip not in out:
                out.append(ip)
        return out

    def ms_color(self, ms):
        if ms < 50:
            return self.c['success']
        if ms < 120:
            return self.c['warning']
        return self.c['on_variant']

    def rebuild_options(self, fam, prefer_system=False):
        if not self.root.winfo_exists():
            return
        ms = self.ms4 if fam == 'v4' else self.ms6
        cur = self.state.get('dns4', []) if fam == 'v4' else self.state.get('dns6', [])

        # ---- DNS 选项：两行显示（第一行 IP，第二行 地区 · 名称）+ 右侧延迟 ----
        items = []
        for ip in self.pool_ips(fam):
            reg, name = self.lookup(ip)
            m = ms.get(ip)
            right, rcol = None, None
            if m is not None and m < 99999:
                right = '%d ms' % m
                rcol = self.ms_color(m)
            items.append((m if (m is not None and m < 99999) else 99999, ip, reg, name, right, rcol))
        items.sort(key=lambda x: (x[0], x[1]))
        dns_opts = []
        for _, ip, reg, name, right, rcol in items:
            dns_opts.append({'value': ip, 'title': ip, 'sub': '%s · %s' % (reg, name),
                             'right': right, 'right_color': rcol})
        dns_opts.append({'value': '', 'title': self.t('unset'), 'sub': '', 'right': None})
        valid_ip = {o['value'] for o in dns_opts}

        for key, cur_val in (('main', cur[0] if len(cur) > 0 else ''),
                             ('backup', cur[1] if len(cur) > 1 else '')):
            sel = getattr(self, fam + '_' + key, None)
            if sel is None:
                continue
            sel.set_options(dns_opts)
            old = sel.get()
            if prefer_system or old not in valid_ip:
                sel.set(cur_val)
            elif old != '':
                sel.set(old)

        # ---- DoH 选项：只保留域名型模板（两行：域名 + 地区 · 名称） ----
        doh_opts = [{'value': '', 'title': self.t('no_doh'), 'sub': '', 'right': None}]
        seen = {''}
        for e in self.lib.doh_entries():
            url = e['url']
            if url in seen:
                continue
            seen.add(url)
            doh_opts.append({'value': url, 'title': short_url(url),
                             'sub': '%s · %s' % (e['region'], e['name']), 'right': None})
        # 系统里当前存在、但库里没有的模板也列出来，避免状态对不上
        for ip in cur:
            info = self.doh_info(ip)
            tpl = info.get('tpl', '')
            if tpl and tpl not in seen:
                seen.add(tpl)
                active = core.flags_enabled(info.get('flags', 0))
                doh_opts.append({'value': tpl, 'title': short_url(tpl),
                                 'sub': self.t('doh_current' if active else 'doh_saved'),
                                 'right': None})
        valid_doh = {o['value'] for o in doh_opts}

        main_tpl = self.doh_for(fam, cur[0]) if len(cur) > 0 else ''
        back_tpl = self.doh_for(fam, cur[1]) if len(cur) > 1 else ''
        for key, cur_val in (('doh', main_tpl), ('backupdoh', back_tpl)):
            sel = getattr(self, fam + '_' + key, None)
            if sel is None:
                continue
            sel.set_options(doh_opts)
            old = sel.get()
            if prefer_system or old not in valid_doh:
                sel.set(cur_val)
            else:
                sel.set(old)

    # ---------- 操作 ----------
    def is_admin(self):
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False

    def need_admin(self):
        """写 DNS 前检查权限；非管理员则询问并以管理员重启。返回 True 表示可继续。"""
        if self.is_admin():
            return True
        answer = messagebox.askyesno(
            self.t('admin_title'), self.t('admin_need'), parent=self.root)
        if not answer:
            return False
        try:
            if paths.elevate():
                self.root.destroy()
            else:
                messagebox.showerror(self.t('err'), 'ShellExecute failed', parent=self.root)
        except Exception as e:
            messagebox.showerror(self.t('err'), str(e), parent=self.root)
        return False

    def sel_value(self, fam, key):
        sel = getattr(self, fam + '_' + key, None)
        return sel.get() if sel is not None else ''

    def default_doh_for_ip(self, ip):
        reg, name = self.lookup(ip)
        return self.lib.doh_for_dns(reg, name)

    def resolve_doh_tpl(self, fam, selkey, ip):
        """某槽位将要写入的 DoH 模板：下拉选择 > 系统现有模板 > 该 IP 的默认模板。"""
        sel = self.sel_value(fam, selkey)
        if sel:
            return sel
        info = self.state.get('doh', {}).get(ip) or {}
        tpl = info.get('tpl', '')
        if tpl:
            return tpl
        return self.default_doh_for_ip(ip) or ''

    def _async(self, busy_key, work, done):
        """后台执行系统写操作：界面不冻结，结束后回到 UI 线程调 done(结果, 异常)。"""
        if self._busy:
            return False
        self._busy = True
        prev = None
        lbl = getattr(self, 'status_main_lbl', None)
        if lbl is not None:
            try:
                prev = (lbl.cget('fg'), lbl.cget('text'))
            except Exception:
                prev = None
        if busy_key:
            self.set_status(self.c['warning'], self.t(busy_key))

        def finish(res=None, err=None):
            self._busy = False
            if not self.root.winfo_exists():
                return
            if err is not None and prev is not None:
                try:
                    self.set_status(prev[0], prev[1])
                except Exception:
                    pass
            try:
                done(res, err)
            finally:
                # 当前操作占用后台通道时到达的开关点击：等通道空出来后合并写入
                if self._switch_dirty and self._switch_after is None and not self._busy:
                    self._schedule_switch_flush(40)
                self._maybe_run_pending_apply()

        def runner():
            try:
                res = work()
            except Exception as e:
                self.ui_queue.put(lambda e=e: finish(None, e))
            else:
                self.ui_queue.put(lambda res=res: finish(res, None))

        threading.Thread(target=runner, daemon=True).start()
        return True

    def _write_busy(self):
        return bool(self._busy or self._switch_busy or self._switch_dirty or
                    self._switch_after is not None)

    def _maybe_run_pending_apply(self):
        """后台写操作全部结束后，补跑排队中的「应用」，避免点击被静默吞掉。"""
        if not self._pending_apply or self._write_busy():
            return
        if not self.root.winfo_exists():
            return
        self._pending_apply = False
        self.root.after(30, self.apply)

    def apply(self):
        if self._write_busy():
            self._pending_apply = True
            self.set_status(self.c['warning'], self.t('applying_queued'))
            return
        if not self.need_admin():
            return
        # 「应用」本身会按当前界面状态写入全部 DNS 与 DoH，取消尚未触发的开关防抖即可
        self._cancel_switch_flush()
        alias = self.adapter
        if not alias:
            messagebox.showinfo(self.t('settings'), self.t('no_adapter'), parent=self.root)
            return
        # 在 UI 线程收集控件里的选择，再交给后台一次性写入（合并成一次 PowerShell）
        actions = []
        for fam in ('v4', 'v6'):
            main_ip = self.sel_value(fam, 'main')
            backup_ip = self.sel_value(fam, 'backup')
            sw_m = bool(self.sw_doh_main[fam].get())
            sw_b = bool(self.sw_doh_back[fam].get())
            fb_m = bool(self.sw_fb_main[fam].get())
            fb_b = bool(self.sw_fb_back[fam].get())

            # 主 / 备各自独立决定是否启用 DoH 与是否允许明文回退；主备填了同一个 IP 时合并
            slots = []
            for ip, selkey, want, fb in ((main_ip, 'doh', sw_m, fb_m),
                                         (backup_ip, 'backupdoh', sw_b, fb_b)):
                if not ip:
                    continue
                for s in slots:
                    if s['ip'] == ip:
                        if want and not s['want']:
                            s['want'], s['selkey'], s['fb'] = True, selkey, fb
                        break
                else:
                    slots.append({'ip': ip, 'want': want, 'selkey': selkey, 'fb': fb})
            if not slots:
                continue

            fam_actions = []
            for s in slots:
                ip, info = s['ip'], self.state.get('doh', {}).get(s['ip']) or {}
                orig = info.get('flags', 0) or 0
                if s['want']:
                    tpl = self.resolve_doh_tpl(fam, s['selkey'], ip)
                    if not tpl:
                        self.sync_switches()
                        messagebox.showinfo(self.t('settings'), self.t('no_doh_tpl'),
                                            parent=self.root)
                        return
                    fam_actions.append(('doh', fam, ip, tpl,
                                        core.combine_flags(orig, True, s['fb'])))
                elif info:
                    # 该槽位没开 DoH：清掉启用位，保留模板以便下次一键打开
                    fam_actions.append(('doh', fam, ip, None, core.combine_flags(orig, False, False)))
            # 先写 DNS 再写该族的 DoH
            actions.append(('dns', fam, [s['ip'] for s in slots]))
            actions.extend(fam_actions)
        if not actions:
            self.set_status(self.c['warning'], self.t('need_dns_first'))
            return
        self._state_token += 1
        self._async('applying', lambda: core.apply_plan(alias, actions), self._apply_done)

    def _apply_done(self, st, err):
        if err is not None:
            messagebox.showerror(self.t('err'), str(err), parent=self.root)
            return
        if st is not None:
            self.apply_state(st, force=True)
        self.set_status(self.c['success'], '✓ ' + self.t('done'))
        btn = getattr(self, 'apply_btn', None)
        if btn is not None:
            try:
                btn.success_pulse(self.c['success'])
            except Exception:
                pass
        notify.notify(paths.APP_NAME, self.t('notify_applied'), hwnd=self._top_hwnd())

    def reset_family(self, fam):
        if self._busy:
            return
        if not self.need_admin():
            return
        self._cancel_switch_flush()
        if not self.adapter:
            messagebox.showinfo(self.t('settings'), self.t('no_adapter'), parent=self.root)
            return
        alias = self.adapter

        def work():
            core.reset_dns(alias, fam)
            return core.probe_state(alias)

        def done(st, err):
            if err is not None:
                messagebox.showerror(self.t('err'), str(err), parent=self.root)
                return
            if st is not None:
                self.apply_state(st, force=True)
            self.set_status(self.c['success'], '✓ ' + self.t('auto_reset_done'))

        self._state_token += 1
        self._async(None, work, done)

    def flush(self):
        if self._busy:
            return

        def done(_res, err):
            if err is not None:
                messagebox.showerror(self.t('err'), str(err), parent=self.root)
                return
            self.set_status(self.c['success'], '✓ ' + self.t('flush_done'))

        self._async(None, core.flush_cache, done)

    def _schedule_switch_flush(self, delay=140):
        """登记一次开关变更，延迟合并：连点多个开关只触发一次写入。"""
        self._switch_dirty = True
        if self._switch_after is not None:
            try:
                self.root.after_cancel(self._switch_after)
            except Exception:
                pass
            self._switch_after = None
        try:
            if self.root.winfo_exists():
                self._switch_after = self.root.after(delay, self._flush_switch)
        except Exception:
            self._switch_after = None

    def _cancel_switch_flush(self):
        if self._switch_after is not None:
            try:
                self.root.after_cancel(self._switch_after)
            except Exception:
                pass
            self._switch_after = None
        self._switch_dirty = False

    def _switch_actions(self):
        """按开关控件当前值生成全部 DoH 标志的写入动作（不改 DNS）。"""
        actions = []
        for fam in ('v4', 'v6'):
            ips = self.fam_ips(fam)[:2]
            on_main = bool(self.sw_doh_main[fam].get())
            on_back = bool(self.sw_doh_back[fam].get())
            fb_main = bool(self.sw_fb_main[fam].get())
            fb_back = bool(self.sw_fb_back[fam].get())
            for idx, ip in enumerate(ips):
                want = on_main if idx == 0 else on_back
                fb = fb_main if idx == 0 else fb_back
                info = self.state.get('doh', {}).get(ip)
                orig = (info or {}).get('flags', 0) or 0
                if want:
                    tpl = self.resolve_doh_tpl(fam, 'doh' if idx == 0 else 'backupdoh', ip)
                    if not tpl:
                        return None, 'no_doh_tpl'
                    flags = core.combine_flags(orig, True, fb)
                    # 与系统现有状态完全一致时不重复写入（快速点了又点回原值时零操作）
                    if info and info.get('tpl') == tpl and orig == flags:
                        continue
                    actions.append(('doh', fam, ip, tpl, flags))
                elif info:
                    # 该槽位 DoH 关闭：清启用/回退位，保留模板以便下次一键再开
                    flags = core.combine_flags(orig, False, False)
                    if orig == flags:
                        continue
                    actions.append(('doh', fam, ip, None, flags))
        return actions, None

    def _flush_switch(self):
        try:
            self._flush_switch_impl()
        finally:
            self._maybe_run_pending_apply()

    def _flush_switch_impl(self):
        """把界面上最新的开关意图合并成一次后台写入；写入期间再点只等下一轮。"""
        self._switch_after = None
        if not self.root.winfo_exists() or not self._switch_dirty:
            return
        if self._busy:
            return
        self._switch_dirty = False
        alias = self.adapter
        if not alias or not self.is_admin():
            self.sync_switches()
            return
        actions, err_key = self._switch_actions()
        if err_key:
            self.sync_switches()
            messagebox.showinfo(self.t('settings'), self.t(err_key), parent=self.root)
            return
        if not actions:
            self.sync_switches()
            self.refresh_current()
            return
        self._switch_busy = True
        self._state_token += 1

        def done(st, err):
            self._switch_busy = False
            if err is not None:
                self._switch_dirty = False
                self.sync_switches()
                messagebox.showerror(self.t('err'), str(err), parent=self.root)
                return
            if self._switch_dirty:
                # 写入期间又拨了别的开关：别用这次返回的旧状态覆盖界面，马上合并下一轮
                if self._switch_after is None:
                    self._schedule_switch_flush(30)
                return
            if st is not None:
                self.apply_state(st)

        if not self._async(None, lambda: core.apply_plan(alias, actions), done):
            self._switch_busy = False
            self._schedule_switch_flush(60)

    def on_switch(self, fam, kind, value):
        """点击主/备的 DoH 或明文回退开关：界面立即响应，后台防抖合并写入。"""
        on_main = bool(self.sw_doh_main[fam].get())
        on_back = bool(self.sw_doh_back[fam].get())
        # 回退只对已启用 DoH 的槽位有意义，该槽位 DoH 没开时不允许拨
        if kind == 'fb_main' and not on_main:
            self.sync_switches()
            return
        if kind == 'fb_back' and not on_back:
            self.sync_switches()
            return
        if not self.need_admin():
            self.sync_switches()
            return
        alias = self.adapter
        ips = self.fam_ips(fam)[:2]
        slot = 0 if kind in ('doh_main', 'fb_main') else 1
        if not alias or not ips or (kind.startswith('doh') and len(ips) <= slot):
            # 该槽位还没设置 DNS（主/备）或没选网卡
            messagebox.showinfo(self.t('settings'), self.t('need_dns_first'), parent=self.root)
            self.sync_switches()
            return
        if kind.startswith('doh') and value:
            # 打开前先确认该槽位有可用的 DoH 模板，避免稍后写入时才发现
            idx = 0 if kind == 'doh_main' else 1
            ip = ips[idx]
            if not self.resolve_doh_tpl(fam, 'doh' if idx == 0 else 'backupdoh', ip):
                self.sync_switches()
                messagebox.showinfo(self.t('settings'), self.t('no_doh_tpl'), parent=self.root)
                return
        # 关掉某槽位 DoH 时，该槽位的明文回退开关同步落回关闭
        if kind == 'doh_main' and not value:
            self.sw_fb_main[fam].set(False)
        elif kind == 'doh_back' and not value:
            self.sw_fb_back[fam].set(False)
        self._schedule_switch_flush()

    def start_ping(self):
        threading.Thread(target=self.ping_worker, daemon=True).start()

    def ping_worker(self):
        self.ui_queue.put(lambda: self.set_status(self.c['warning'], self.t('speeding')))
        res = {}
        res['v4'] = core.ping_pool(self.pool_ips('v4'))
        res['v6'] = core.ping_pool(self.pool_ips('v6'))
        self.ui_queue.put(lambda: self.finish_ping(res))

    def finish_ping(self, res):
        if not self.root.winfo_exists():
            return
        self.ms4 = res.get('v4', {})
        self.ms6 = res.get('v6', {})
        self.rebuild_options('v4')
        self.rebuild_options('v6')
        self.set_status(self.c['success'], '%d DNS · %s' % (len(self.ms4) + len(self.ms6), self.t('sorted')))

    # ---------- UI 构建 ----------
    def label(self, parent, text, **kw):
        return tk.Label(parent, text=text, bg=kw.pop('bg', self.c['surface']),
                        fg=kw.pop('fg', self.c['on_surface']),
                        font=kw.pop('font', F(9)), **kw)

    def _capture_selections(self):
        saved = {}
        for fam in ('v4', 'v6'):
            for key in ('main', 'backup', 'doh', 'backupdoh'):
                sel = getattr(self, fam + '_' + key, None)
                if sel is not None and sel.winfo_exists():
                    saved[(fam, key)] = sel.get()
        return saved

    def _restore_selections(self, saved):
        """主题/语言切换重建界面后，恢复尚未点「应用」的下拉选择。"""
        for (fam, key), val in saved.items():
            sel = getattr(self, fam + '_' + key, None)
            if sel is not None and sel.winfo_exists() and (val == '' or sel.has_value(val)):
                sel.set(val)

    def build(self):
        saved = self._capture_selections()
        for w in self.root.winfo_children():
            if isinstance(w, tk.Toplevel):
                continue
            w.destroy()
        c = self.c
        self.root.configure(bg=c['surface'])

        # ---------- 标题栏 ----------
        bar = tk.Frame(self.root, bg=c['pri_container'], height=52)
        bar.pack(fill='x')
        bar.pack_propagate(False)
        bar.bind('<ButtonPress-1>', self.drag_start)
        bar.bind('<B1-Motion>', self.drag_move)

        icon_img = self._load_icon_image(32)
        if icon_img is not None:
            self._icon = icon_img
            logo = tk.Label(bar, image=icon_img, bg=c['pri_container'], bd=0)
            logo.pack(side='left', padx=(18, 8))
            logo.bind('<ButtonPress-1>', self.drag_start)
            logo.bind('<B1-Motion>', self.drag_move)
        else:
            logo = self.label(bar, '▣', fg=c['on_pri_container'], bg=c['pri_container'],
                              font=F(17, 'bold'))
            logo.pack(side='left', padx=(20, 8))
            logo.bind('<ButtonPress-1>', self.drag_start)
            logo.bind('<B1-Motion>', self.drag_move)

        title_lbl = self.label(bar, self.t('title'), fg=c['on_pri_container'],
                               bg=c['pri_container'], font=F(12, 'bold'))
        title_lbl.pack(side='left')
        title_lbl.bind('<ButtonPress-1>', self.drag_start)
        title_lbl.bind('<B1-Motion>', self.drag_move)

        theme_btn = self.label(bar, '☾' if self.dark else '☀', fg=c['on_pri_container'],
                               bg=c['pri_container'], font=F(15), cursor='hand2',
                               padx=6)
        theme_btn.pack(side='right', padx=(4, 14))
        theme_btn.bind('<Button-1>', lambda e: self.toggle_theme())
        LabelHover(theme_btn, c['pri_container'],
                   mix(c['pri_container'], c['on_pri_container'], 0.16))

        dots = tk.Frame(bar, bg=c['pri_container'])
        dots.pack(side='right', padx=(0, 8))
        for color, cmd in ((c['win_min'], self.win_min), (c['win_max'], self.win_max),
                           (c['win_close'], self.win_close)):
            d = tk.Label(dots, text='●', fg=color, bg=c['pri_container'],
                         font=F(14), cursor='hand2', padx=5, pady=2)
            d.pack(side='left')
            d.bind('<Button-1>', lambda e, f=cmd: f())
            LabelHover(d, c['pri_container'], mix(c['pri_container'], color, 0.30))

        # ---------- 适配器行 ----------
        row = tk.Frame(self.root, bg=c['surface'])
        row.pack(fill='x', padx=20, pady=(12, 4))
        self.label(row, self.t('adapter'), fg=c['on_variant'],
                   font=F(8, 'bold')).pack(side='left')
        self.adbox = RoundedSelect(row, c, outer=c['surface'], field=c['high'],
                                   field_hover=c['highest'], width=260, height=36,
                                   placeholder=self.t('adapter'),
                                   on_change=lambda v: self._on_adapter_change(v))
        self.adbox.pack(side='left', padx=10)
        if self.adapters:
            self.adbox.set_options([{'value': a, 'title': a, 'sub': ''} for a in self.adapters])
            self.adbox.set(self.adapter or self.adapters[0])
        self.status_main_lbl = self.label(row, '', fg=c['success'], font=F(8, 'bold'))
        self.status_main_lbl.pack(side='right', padx=6)

        # ---------- 当前系统状态卡片 ----------
        strip = RoundedCard(self.root, fill=c['container'], outer=c['surface'],
                            radius=16, height=76)
        strip.pack(fill='x', padx=20, pady=(2, 8))
        self.label(strip.body, self.t('current'), fg=c['primary'], bg=c['container'],
                   font=F(8, 'bold')).pack(anchor='w', padx=12, pady=(6, 0))
        self.status_var = tk.StringVar(value='')
        self.label(strip.body, '', fg=c['on_surface'], bg=c['container'],
                   font=('Consolas', 9), textvariable=self.status_var).pack(anchor='w', padx=12, pady=(3, 6))
        self.update_status_text()

        # ---------- 两列 IPv4 / IPv6 卡片 ----------
        grid = tk.Frame(self.root, bg=c['surface'])
        grid.pack(fill='x', padx=20, pady=2)
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)
        self.sw_doh_main, self.sw_doh_back = {}, {}
        self.sw_fb_main, self.sw_fb_back = {}, {}
        # 标签列按当前语言的最长文字取固定像素宽，保证各语言下文字不被截断、下拉框左缘对齐
        row_w = 335
        lbl_w = max(text_width(self.t(k), F(8)) for k in ('main', 'backup', 'doh', 'backupdoh')) + 6
        sw_need = 6 + 40      # 开关与左边距
        sel_dns_w = min(288, row_w - lbl_w - 4)
        sel_doh_w = min(240, row_w - lbl_w - 4 - sw_need)
        for col, fam in enumerate(('v4', 'v6')):
            head_bg = c['pri_container'] if fam == 'v4' else c['ter_container']
            head_fg = c['on_pri_container'] if fam == 'v4' else c['on_ter_container']
            card = RoundedCard(grid, fill=c['low'], outer=c['surface'], radius=18, height=272)
            card.grid(row=0, column=col, sticky='nsew',
                      padx=(0 if col == 0 else 7, 7 if col == 0 else 0))
            header = RoundedHeader(card.body, text=self.t(fam), note='ms ↓',
                                   fill=head_bg, outer=c['low'], fg=head_fg,
                                   action_text=self.t('auto_reset'),
                                   action_bg=c['primary'], action_fg=c['on_primary'],
                                   on_action=lambda f=fam: self.reset_family(f),
                                   radius=14, height=34)
            header.pack(fill='x', padx=8, pady=(8, 5))

            for key in ('main', 'backup', 'doh', 'backupdoh'):
                is_doh = key in ('doh', 'backupdoh')
                r = tk.Frame(card.body, bg=c['low'])
                r.pack(fill='x', padx=8, pady=(0, 4))
                lbl_box = tk.Frame(r, bg=c['low'], width=lbl_w, height=40)
                lbl_box.pack(side='left')
                lbl_box.pack_propagate(False)
                self.label(lbl_box, self.t(key), fg=c['on_variant'], bg=c['low'],
                           anchor='w', font=F(8)).place(x=0, rely=0.5, anchor='w')
                sel = RoundedSelect(r, c, outer=c['low'], field=c['high'],
                                    field_hover=c['highest'],
                                    width=sel_doh_w if is_doh else sel_dns_w, height=40,
                                    placeholder=self.t('unset'))
                sel.pack(side='left', padx=(4, 0))
                setattr(self, fam + '_' + key, sel)
                if is_doh:
                    # 主 / 备 DoH 各有一颗独立开关，紧跟在各自的 DoH 下拉后面
                    is_main = key == 'doh'
                    store = self.sw_doh_main if is_main else self.sw_doh_back
                    kind = 'doh_main' if is_main else 'doh_back'
                    sw = PillSwitch(r, value=self.doh_enabled_at(fam, 0 if is_main else 1),
                                    outer=c['low'],
                                    track_on=c['primary'], track_off=c['outline_variant'],
                                    thumb_on=c['on_primary'], thumb_off=c['surface'],
                                    width=40, height=22,
                                    on_change=lambda v, f=fam, k=kind: self.on_switch(f, k, v))
                    sw.pack(side='left', padx=(6, 0))
                    store[fam] = sw

            sw_row = tk.Frame(card.body, bg=c['low'])
            sw_row.pack(fill='x', padx=10, pady=(2, 4))
            for label_key, kind, store, idx, gap in (
                    ('fb_main', 'fb_main', self.sw_fb_main, 0, 0),
                    ('fb_back', 'fb_back', self.sw_fb_back, 1, 14)):
                if gap:
                    tk.Frame(sw_row, bg=c['low'], width=gap, height=1).pack(side='left')
                self.label(sw_row, self.t(label_key), fg=c['on_surface'], bg=c['low'],
                           font=F(8, 'bold')).pack(side='left')
                sw2 = PillSwitch(sw_row, value=self.doh_fallback_at(fam, idx),
                                 outer=c['low'],
                                 track_on=c['primary'], track_off=c['outline_variant'],
                                 thumb_on=c['on_primary'], thumb_off=c['surface'],
                                 width=40, height=22,
                                 on_change=lambda v, f=fam, k=kind: self.on_switch(f, k, v))
                sw2.pack(side='left', padx=(6, 0))
                store[fam] = sw2

        # ---------- 操作行 ----------
        actions = tk.Frame(self.root, bg=c['surface'])
        actions.pack(fill='x', padx=20, pady=(12, 10))
        self.apply_btn = self.button(actions, self.t('apply'), self.apply, 'pri')
        self.apply_btn.pack(side='left', padx=(0, 8))
        self.button(actions, self.t('speed'), self.start_ping, 'tonal').pack(side='left', padx=6)
        self.button(actions, self.t('flush'), self.flush, 'out').pack(side='left', padx=6)
        gear = self.label(actions, '⚙', fg=c['on_variant'], bg=c['surface'],
                          font=F(17), cursor='hand2', padx=6)
        gear.pack(side='right')
        gear.bind('<Button-1>', lambda e: self.open_settings())
        LabelHover(gear, c['surface'], mix(c['surface'], c['on_surface'], 0.08),
                   fg=c['on_variant'], hover_fg=c['primary'])

        # 重新加载选项（重建后 dropdown 是空的，用系统当前状态填充）
        self.sync_switches()
        self.rebuild_options('v4', prefer_system=True)
        self.rebuild_options('v6', prefer_system=True)
        self._restore_selections(saved)

    def _on_adapter_change(self, alias):
        if alias == self.adapter:
            return
        self.adapter = alias
        self._adapter_switching = True
        self.refresh_current()

    def button(self, parent, text, fn, kind):
        c = self.c
        if kind == 'pri':
            bg, fg, ab, af, w = c['primary'], c['on_primary'], c['on_pri_container'], c['on_primary'], 84
        elif kind == 'tonal':
            bg, fg, ab, af, w = c['sec_container'], c['on_sec_container'], c['pri_container'], c['on_pri_container'], 84
        else:
            bg, fg, ab, af, w = c['high'], c['on_surface'], c['highest'], c['on_surface'], 78
        return PillButton(parent, text, fn, outer=c['surface'], bg=bg, fg=fg,
                          active_bg=ab, active_fg=af, width=w, height=34)

    def save_prefs(self):
        paths.save_json(paths.CONFIG, {'lang': self.lang, 'dark': self.dark})

    def _reload_ui(self, rebuild=True):
        """语言/主题变化后刷新主界面。"""
        self.apply_palette()
        if rebuild:
            self.build()
            self.root.after(40, self.apply_round)
        self.refresh_current()

    def toggle_theme(self):
        self.dark = not self.dark
        self.save_prefs()
        self._reload_ui()
        self.finish_ping({'v4': self.ms4, 'v6': self.ms6})

    def switch_lang(self, lang):
        if lang not in self.langs:
            return
        self.lang = lang
        fonts.set_lang(lang)
        self.save_prefs()
        self.build()
        self.root.after(40, self.apply_round)
        self.refresh_current()
        self.finish_ping({'v4': self.ms4, 'v6': self.ms6})

    # ---------- 设置 ----------
    def open_settings(self):
        sw = getattr(self, 'settings_win', None)
        if sw is not None:
            try:
                sw.lift()
                return
            except Exception:
                self.settings_win = None
        from settings_ui import SettingsWindow
        self.settings_win = SettingsWindow(self)

    def on_library_changed(self):
        """设置窗口增删 DNS/DoH 后回调：刷新主界面的下拉选项。"""
        self.rebuild_options('v4')
        self.rebuild_options('v6')

    def import_language(self, path):
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
        if not isinstance(d, dict) or not d:
            raise ValueError('Expected a JSON object of string keys and values.')
        key = os.path.splitext(os.path.basename(path))[0]
        self.langs[key] = d
        os.makedirs(paths.DATA_LANGS, exist_ok=True)
        with open(os.path.join(paths.DATA_LANGS, key + '.json'), 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        return key

    def run(self):
        self.root.mainloop()
