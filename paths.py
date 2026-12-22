# -*- coding: utf-8 -*-
"""统一路径管理。

原则：程序自带资源（内置语言包等）只读、随包分发；
所有"可写数据"一律落在 exe 同目录下的 data/，不往 C 盘临时目录写任何东西。
"""
import os
import sys


def app_dir():
    """exe 所在目录（打包后）/ 脚本所在目录（源码运行）。"""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


APP = app_dir()                              # exe 所在目录
DATA = os.path.join(APP, 'data')             # 所有可写数据根
DATA_LANGS = os.path.join(DATA, 'langs')     # 用户导入的语言包
CRASH_LOG = os.path.join(DATA, 'crash.log')
TRACE_LOG = os.path.join(DATA, 'launch.log')
CONFIG = os.path.join(DATA, 'config.json')   # 语言/主题等偏好
LIBRARY = os.path.join(DATA, 'library.json') # 自定义/隐藏的 DNS、DoH 条目

APP_NAME = 'My Doh Dictionary'
VERSION = '0.3.2'
CREATED = '2026-12-23'
GITHUB_URL = 'https://github.com/Sacred-Evil/My-Doh-Dictionary'
ICON_ICO = 'icon.ico'
ICON_PNG = 'icon.png'


def ensure_data():
    """启动时确保 data 目录存在（失败也不影响主程序）。"""
    for d in (DATA, DATA_LANGS):
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            pass


def bundled(rel):
    """只读资源：打包后位于 _MEIPASS，源码运行时位于脚本目录。"""
    base = getattr(sys, '_MEIPASS', None) or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, rel)


def load_json(path, default):
    try:
        import json
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, obj):
    try:
        import json
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


def elevate():
    """请求 UAC 并重启 exe 自身（管理员）。返回是否成功发起。"""
    import ctypes
    try:
        if getattr(sys, 'frozen', False):
            exe, params = sys.executable, '--mdd-elevated'
        else:
            exe = sys.executable
            params = '"%s" --mdd-elevated' % os.path.join(APP, 'main.py')
        rc = ctypes.windll.shell32.ShellExecuteW(None, 'runas', exe, params, APP, 1)
        return int(rc) > 32
    except Exception:
        return False
