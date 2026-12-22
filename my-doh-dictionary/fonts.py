# -*- coding: utf-8 -*-
"""界面字体：按当前界面语言挑选系统自带的 UI 字体族。

之前所有文字都写死 'Segoe UI'。它本身没有中日韩字形，Tk 交给 GDI 做字体链接
回退时，选到的字体和字重都不可控，小字号下中文/日文/韩文发虚、笔画粗细不均。
这里按语言直接指定对应的微软雅黑 UI / 正黑体 UI / Yu Gothic UI / Malgun Gothic，
它们都带完整拉丁字形，英文界面仍用 Segoe UI。

用法：`from fonts import ui as F`，把原来的 ('Segoe UI', 10, 'bold') 写成 F(10, 'bold')。
"""
import tkinter.font as tkfont

_UI_FONT = 'Segoe UI'

# 语言 → 候选字体族（按优先级，取系统里第一个装了的）
_FAMILIES = {
    'zh-cn': ('Microsoft YaHei UI', 'Microsoft YaHei'),
    'zh-sg': ('Microsoft YaHei UI', 'Microsoft YaHei'),
    'zh-tw': ('Microsoft JhengHei UI', 'Microsoft JhengHei'),
    'zh-hk': ('Microsoft JhengHei UI', 'Microsoft JhengHei'),
    'zh-mo': ('Microsoft JhengHei UI', 'Microsoft JhengHei'),
    'zh': ('Microsoft YaHei UI', 'Microsoft YaHei'),
    'ja': ('Yu Gothic UI', 'Yu Gothic', 'Meiryo UI'),
    'ko': ('Malgun Gothic',),
}
_CACHE = {}


def _installed():
    fam = _CACHE.get('families')
    if fam is None:
        try:
            fam = set(tkfont.families())
        except Exception:
            fam = set()
        _CACHE['families'] = fam
    return fam


def family_for(lang):
    """返回该界面语言应使用的字体族；英语及其他拉丁语言用 Segoe UI。"""
    key = (lang or '').strip().lower().replace('_', '-')
    cands = _FAMILIES.get(key)
    if cands is None:
        base = key.split('-')[0]
        cands = _FAMILIES.get(base)
    if not cands:
        return 'Segoe UI'
    inst = _installed()
    if not inst:                               # 拿不到字体列表时直接信任首个候选
        return cands[0]
    for name in cands:
        if name in inst:
            return name
    return 'Segoe UI'


def set_lang(lang):
    """切换当前界面字体族（在 Tk 根窗口创建之后、重建 UI 之前调用）。"""
    global _UI_FONT
    _UI_FONT = family_for(lang)
    return _UI_FONT


def current():
    return _UI_FONT


def ui(size, weight=None):
    """生成 Tk 字体元组，例如 F(10, 'bold')。weight 为 None/'normal' 时不带字重。"""
    if weight and weight != 'normal':
        return (_UI_FONT, size, weight)
    return (_UI_FONT, size)
