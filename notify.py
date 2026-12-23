# -*- coding: utf-8 -*-
"""Windows 通知栏提示：优先 WinRT Toast（无窗口 PowerShell），失败回退经典气泡。

不依赖第三方库；所有调用都在后台线程，绝不阻塞界面。
"""
import base64
import ctypes
import subprocess
import threading
import time


def _xml_escape(text):
    """极简 XML 转义，避免引入 xml.sax / urllib 等被打包排除的标准库。"""
    return (str(text).replace('&', '&amp;').replace('<', '&lt;')
            .replace('>', '&gt;').replace('"', '&quot;').replace("'", '&apos;'))

_CREATE_NO_WINDOW = 0x08000000
_SHELL32 = ctypes.windll.shell32
_USER32 = ctypes.windll.user32
_LAST_SENT = 0.0

# Windows PowerShell 的 AUMID：免注册 Win32 程序发 Toast 的通用做法
_APP_ID = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'

_PS = r'''
$ErrorActionPreference = 'Stop'
try {
  [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime] | Out-Null
  [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType=WindowsRuntime] | Out-Null
  $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
  $xml.LoadXml(__XML__)
  $toast = New-Object Windows.UI.Notifications.ToastNotification($xml)
  $appid = '__APPID__'
  [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appid).Show($toast)
} catch {
  exit 2
}
'''


def _ps_quote(text):
    return "'" + str(text).replace("'", "''") + "'"


def _toast(title, message):
    """用 WinRT Toast 发一条现代通知；成功返回 True。"""
    xml = ('<toast duration="short"><visual><binding template="ToastText02">'
           '<text id="1">%s</text><text id="2">%s</text>'
           '</binding></visual></toast>'
           % (_xml_escape(title), _xml_escape(message)))
    ps = _PS.replace('__XML__', _ps_quote(xml)).replace('__APPID__', _APP_ID)
    encoded = base64.b64encode(ps.encode('utf-16-le')).decode('ascii')
    cmd = ['powershell.exe', '-NoProfile', '-NonInteractive',
           '-ExecutionPolicy', 'Bypass', '-EncodedCommand', encoded]
    try:
        p = subprocess.Popen(cmd, creationflags=_CREATE_NO_WINDOW,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        try:
            return p.wait(timeout=8) == 0
        except subprocess.TimeoutExpired:
            p.kill()
            return False
    except Exception:
        return False


class _NotifyIconData(ctypes.Structure):
    _fields_ = [
        ('cbSize', ctypes.c_uint32),
        ('hWnd', ctypes.c_void_p),
        ('uID', ctypes.c_uint32),
        ('uFlags', ctypes.c_uint32),
        ('uCallbackMessage', ctypes.c_uint32),
        ('hIcon', ctypes.c_void_p),
        ('szTip', ctypes.c_wchar * 128),
        ('dwState', ctypes.c_uint32),
        ('dwStateMask', ctypes.c_uint32),
        ('szInfo', ctypes.c_wchar * 256),
        ('uTimeout', ctypes.c_uint32),
        ('szInfoTitle', ctypes.c_wchar * 64),
        ('dwInfoFlags', ctypes.c_uint32),
        ('guidItem', ctypes.c_byte * 16),
        ('hBalloonIcon', ctypes.c_void_p),
    ]


def _balloon(title, message, hwnd=None):
    """经典 Shell_NotifyIcon 气泡回退；显示数秒后自动移除临时图标。"""
    try:
        h = hwnd or _USER32.GetDesktopWindow()
        data = _NotifyIconData()
        data.cbSize = ctypes.sizeof(_NotifyIconData)
        data.hWnd = h
        data.uID = 0x4D44
        data.uFlags = 0x01 | 0x10 | 0x20     # NIF_ICON | NIF_INFO | NIF_TIP
        data.szTip = 'My Doh Dictionary'
        data.szInfoTitle = str(title)[:63]
        data.szInfo = str(message)[:255]
        data.uTimeout = 5000
        data.dwInfoFlags = 0x01              # NIIF_INFO
        if not _SHELL32.Shell_NotifyIcon(0x00, ctypes.byref(data)):  # NIM_ADD
            return False
        time.sleep(0.2)
        data.uFlags = 0x10                   # NIF_INFO
        _SHELL32.Shell_NotifyIcon(0x01, ctypes.byref(data))          # NIM_MODIFY
        time.sleep(5.2)
        data.uFlags = 0
        _SHELL32.Shell_NotifyIcon(0x02, ctypes.byref(data))          # NIM_DELETE
        return True
    except Exception:
        return False


def _send(title, message, hwnd):
    if not _toast(title, message):
        _balloon(title, message, hwnd)


def notify(title, message, hwnd=None):
    """异步弹出 Windows 通知栏提示（1 秒内重复通知自动合并）。"""
    global _LAST_SENT
    now = time.time()
    if now - _LAST_SENT < 1.0:
        return
    _LAST_SENT = now
    threading.Thread(target=_send, args=(title, message, hwnd), daemon=True).start()
