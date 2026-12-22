# -*- coding: utf-8 -*-
"""My Doh Dictionary — 入口。

启动策略：
  · 打包时用 PyInstaller `--uac-admin` 给 exe 内嵌 requireAdministrator 清单，
    双击由 Windows 在进程创建时直接提权（一次 UAC），进程内从一开始就是管理员；
    不再走"先普通启动再 ShellExecute runas 重启自己"的老路（那条路曾导致弹完 UAC 没窗口）。
  · 从源码直接运行 `python main.py` 时没有清单提权，写入 DNS 仍会通过 UI 的
    "管理员重启"入口按需提权（elevate() 作为兜底保留）。
  · 所有可写数据（日志/偏好/自定义语言）落在 exe 同目录 data/，不写 C 盘临时目录。
"""
import ctypes
import os
import sys
import traceback

import paths

APP = paths.APP
TRACE_LOG = paths.TRACE_LOG
CRASH_LOG = paths.CRASH_LOG
ELEVATED_FLAG = '--mdd-elevated'


def _bootstrap_tcl():
    """打包后把 tcl/tk 数据目录指到 PyInstaller 的解压目录。"""
    base = getattr(sys, '_MEIPASS', None) or APP
    for sub in ('tcl/tcl8.6', 'tcl/tk8.6', 'library/tcl8.6', 'library/tk8.6'):
        p = os.path.join(base, sub)
        if os.path.isdir(p):
            if sub.endswith('tcl8.6') and not os.environ.get('TCL_LIBRARY'):
                os.environ['TCL_LIBRARY'] = p
            elif sub.endswith('tk8.6') and not os.environ.get('TK_LIBRARY'):
                os.environ['TK_LIBRARY'] = p


paths.ensure_data()
_bootstrap_tcl()


def trace(msg):
    try:
        import datetime
        with open(TRACE_LOG, 'a', encoding='utf-8') as f:
            f.write('%s  %s\n' % (datetime.datetime.now().strftime('%H:%M:%S'), msg))
    except Exception:
        pass


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def write_crash(exc_text):
    try:
        with open(CRASH_LOG, 'w', encoding='utf-8') as f:
            f.write('My Doh Dictionary 启动失败\n\n' + exc_text)
        return CRASH_LOG
    except Exception:
        return None


def message_box(text, title='My Doh Dictionary', icon=0x10):
    try:
        return ctypes.windll.user32.MessageBoxW(0, text, title, icon)
    except Exception:
        return None


def elevate():
    """请求 UAC 并重启 exe 自身（管理员）。供 UI 在写入 DNS 时按需调用。"""
    exe = getattr(sys, 'frozen', False) and sys.executable or os.path.join(APP, 'MyDohDictionary.exe')
    if not os.path.exists(exe):
        exe = sys.executable
    rc = ctypes.windll.shell32.ShellExecuteW(
        None, 'runas', exe, ELEVATED_FLAG, APP, 1)
    return int(rc) > 32


_MUTEX = None


def is_first_instance():
    """单实例：已有实例在运行时把它的窗口带到前台，返回 False。"""
    global _MUTEX
    try:
        k32 = ctypes.windll.kernel32
        _MUTEX = k32.CreateMutexW(None, False, 'Local\\MyDohDictionary_SingleInstance')
        if k32.GetLastError() != 183:      # ERROR_ALREADY_EXISTS
            return True
        # 已有实例：尝试把它的窗口拉到前台并退出新进程
        u = ctypes.windll.user32
        hwnd = u.FindWindowW(None, 'My Doh Dictionary')
        if hwnd:
            u.ShowWindow(hwnd, 9)          # SW_RESTORE
            u.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)  # HWND_TOPMOST
            u.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0001 | 0x0002)  # HWND_NOTOPMOST
            u.SetForegroundWindow(hwnd)
        return False
    except Exception:
        return True


def main():
    trace('main(): importing ui')
    from ui import App
    trace('main(): App() constructing')
    app = App()
    trace('main(): entering mainloop')
    app.run()


if __name__ == '__main__':
    if sys.platform != 'win32':
        raise SystemExit('Windows only')
    trace('=== 启动 admin=%s elevated=%s 数据目录=%s ===' % (
        is_admin(), ELEVATED_FLAG in sys.argv, paths.DATA))
    # 提权实例不做单实例检查（重启接管时旧实例可能还没退出）
    if ELEVATED_FLAG not in sys.argv and not is_first_instance():
        trace('已有实例在运行，已尝试唤起旧窗口并退出')
        raise SystemExit
    try:
        main()
    except BaseException:
        text = traceback.format_exc()
        trace('启动异常:\n' + text)
        log = write_crash(text)
        message_box('启动失败，详情已写入：\n%s\n\n%s' % (log or 'data/crash.log', text[-800:]))
        raise
