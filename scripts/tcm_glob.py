# -*- coding: utf-8 -*-
"""统一的 GLOB 检索口径（简繁与异体字）

内部工具与项目脚本共用同一份实现，保证两边报数可以对照。

数据：data/tcm_glob_forms.json（含 S2T 简→繁手工表、MULTI 多义字、hans 繁→简整表）
可用环境变量 TCM_GLOB_FORMS 指定路径。
"""
import json
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
_DATA = os.environ.get("TCM_GLOB_FORMS") or os.path.join(_HERE, "data", "tcm_glob_forms.json")
GLOB_META = frozenset("*?[]")

_forms_cache = {}
_rev_cache = {}


def _load():
    with open(_DATA, encoding="utf-8") as f:
        d = json.load(f)
    s2t = d.get("s2t") or {}
    multi = {k: tuple(v) for k, v in (d.get("multi") or {}).items()}
    hans = d.get("hans") or {}
    t2s = {}
    for s, t in s2t.items():
        t2s.setdefault(t, s)
    return s2t, t2s, multi, hans


_S2T, _T2S, _MULTI, _HANS = _load()


def _reverse():
    if not _rev_cache:
        rev = {}
        for t, s in _HANS.items():
            if t != s:
                rev.setdefault(s, set()).add(t)
        _rev_cache.update(rev)
    return _rev_cache


def char_forms(ch):
    """单字的等价写法集（简、繁、多义、异体）。"""
    hit = _forms_cache.get(ch)
    if hit is not None:
        return hit
    forms = {ch}
    if ch in _S2T:
        forms.add(_S2T[ch])
    if ch in _T2S:
        forms.add(_T2S[ch])
    forms.update(_MULTI.get(ch, ()))
    hans = _HANS.get(ch, ch)
    forms.add(hans)
    rev = _reverse()
    forms.update(rev.get(ch, ()))
    forms.update(rev.get(hans, ()))
    hit = tuple(sorted(forms))
    _forms_cache[ch] = hit
    return hit


def glob_pattern(term):
    """子串匹配的 GLOB 模式：每字展开成字符类。

    `桂枝汤` → `*桂枝[汤湯]*`，一条扫描覆盖简繁与异体组合。
    term 为空或含 GLOB 元字符时返回 None（调用方回退到变体 LIKE/FTS）。
    """
    if not term or any(c in GLOB_META for c in term):
        return None
    parts = []
    for ch in term:
        forms = char_forms(ch)
        parts.append(ch if len(forms) == 1 else "[" + "".join(forms) + "]")
    return "*" + "".join(parts) + "*"


def variants(term):
    """枚举式变体（供 FTS 使用）：原始、逐字繁体、常见多义。"""
    out = {term}
    out.add("".join(_S2T.get(ch, ch) for ch in term))
    for ch, forms in _MULTI.items():
        if ch in term:
            for f in forms:
                out.add(term.replace(ch, f))
    return {v for v in out if v}
