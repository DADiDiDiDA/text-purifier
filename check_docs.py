# -*- coding: utf-8 -*-
"""文档一致性校验：源码版本号 ↔ 文档/README / update / PROJECT / 进度（v1.8.8）。

只校验版本号的值，不校验行号（行号会随代码变动漂移）。
用法：``py check_docs.py``；返回 0 表示一致，1 表示有不一致项。
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "源码")
DOCS = os.path.join(ROOT, "文档")
if SRC not in sys.path:
    sys.path.insert(0, SRC)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def source_version() -> str:
    m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"',
                  _read(os.path.join(SRC, "app.py")), re.M)
    return m.group(1) if m else ""


def collect_issues() -> list[str]:
    issues: list[str] = []
    ver = source_version()
    if not re.fullmatch(r"\d+\.\d+\.\d+", ver):
        issues.append("源码/app.py APP_VERSION 不是 x.y.z 格式：%r" % ver)
        return issues

    # 源码/diag.py 的版本号副本
    try:
        m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"',
                      _read(os.path.join(SRC, "diag.py")), re.M)
        if not m:
            issues.append("源码/diag.py 找不到 APP_VERSION")
        elif m.group(1) != ver:
            issues.append("源码/diag.py APP_VERSION=%s ≠ %s" % (m.group(1), ver))
        import diag
        if diag.app_version() != ver:
            issues.append("diag.app_version()=%s ≠ %s" % (diag.app_version(), ver))
    except Exception as e:
        issues.append("源码/diag.py 导入或校验失败：%s" % e)

    # 文档/README.md：| 版本 | vX | 与 update.md 范围标注
    try:
        readme = _read(os.path.join(DOCS, "README.md"))
        m = re.search(r"\|\s*版本\s*\|\s*v([0-9][0-9A-Za-z.\-]*)\s*\|", readme)
        if not m:
            issues.append("文档/README.md 找不到「| 版本 | vX |」行")
        elif m.group(1) != ver:
            issues.append("文档/README.md 版本=%s ≠ %s" % (m.group(1), ver))
        m2 = re.search(r"全部版本更新记录（v[0-9.]+ → v([0-9.]+)）", readme)
        if not m2:
            issues.append("文档/README.md 找不到「全部版本更新记录（v… → v…）」范围标注")
        elif m2.group(1) != ver:
            issues.append("文档/README.md update 范围终点=v%s ≠ %s" % (m2.group(1), ver))
    except OSError as e:
        issues.append("读不到 文档/README.md：%s" % e)

    # 文档/update.md
    try:
        upd = _read(os.path.join(DOCS, "update.md"))
        m = re.search(r"当前版本：\*\*v([0-9][0-9A-Za-z.\-]*)\*\*", upd)
        if not m:
            issues.append("文档/update.md 找不到「当前版本：**vX**」")
        elif m.group(1) != ver:
            issues.append("文档/update.md 当前版本=%s ≠ %s" % (m.group(1), ver))
        h = re.search(r"^##\s+v([0-9][^\s（(]*)", upd, re.M)
        if not h:
            issues.append("文档/update.md 找不到「## vX」条目")
        elif h.group(1) != ver:
            issues.append("文档/update.md 最新条目=v%s ≠ %s" % (h.group(1), ver))
    except OSError as e:
        issues.append("读不到 文档/update.md：%s" % e)

    # 文档/PROJECT.md 核对基线
    try:
        proj = _read(os.path.join(DOCS, "PROJECT.md"))
        m = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', proj)
        if m and m.group(1) != ver:
            issues.append("文档/PROJECT.md 核对基线版本=%s ≠ %s" % (m.group(1), ver))
    except OSError:
        pass

    # 文档/进度.md 顶部「更新时间」行
    try:
        prog = _read(os.path.join(DOCS, "进度.md"))
        m = re.search(r"^更新时间：.*$", prog, re.M)
        if not m:
            issues.append("文档/进度.md 找不到「更新时间：」行")
        elif ("v%s" % ver) not in m.group(0):
            issues.append("文档/进度.md 「更新时间」行未标注 v%s" % ver)
    except OSError:
        pass
    return issues


def main() -> int:
    issues = collect_issues()
    if issues:
        for x in issues:
            print("[FAIL] %s" % x)
        print("文档一致性：%d 项不一致" % len(issues))
        return 1
    print("文档一致性：OK（v%s）" % source_version())
    return 0


if __name__ == "__main__":
    sys.exit(main())
