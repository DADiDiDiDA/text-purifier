# -*- coding: utf-8 -*-
"""一键回归冒烟（v1.8.8）：ruff + 文档一致性 + 关键纯逻辑 / 诊断包断言。

用法：``py -3.15 verify_smoke.py [--no-lint] [--no-docs]``
不启动界面、不读写真实配置（诊断包导出到临时目录）。
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "源码")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if SRC not in sys.path:
    sys.path.insert(0, SRC)

ERRORS: list[str] = []


def check(name, fn):
    try:
        fn()
    except Exception as e:
        msg = "%s: %s: %s" % (name, type(e).__name__, e)
        ERRORS.append(msg)
        print("[FAIL] %s — %s" % (name, e))
    else:
        print("[ok] %s" % name)


def run_lint():
    r = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "源码", "verify_smoke.py", "check_docs.py",
         "--select", "F,B,E9", "--output-format", "concise"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if "No module named ruff" in (r.stderr or ""):
        print("[skip] ruff 未安装，跳过静态检查")
        return
    if r.returncode != 0:
        raise AssertionError((r.stdout or r.stderr).strip()[:2000])


def run_docs():
    import check_docs
    issues = check_docs.collect_issues()
    if issues:
        raise AssertionError("; ".join(issues))


def smoke_version():
    import check_docs
    ver = check_docs.source_version()
    if not re.fullmatch(r"\d+\.\d+\.\d+", ver):
        raise AssertionError("APP_VERSION 格式异常：%r" % ver)
    import diag
    if diag.app_version() != ver:
        raise AssertionError("diag.APP_VERSION=%s ≠ app.APP_VERSION=%s"
                             % (diag.app_version(), ver))


def smoke_encoding():
    from core.encoding import detect_encoding
    if detect_encoding("中文测试".encode("gbk")) != ("gbk", "中文测试"):
        raise AssertionError("GBK 识别/解码异常")
    if detect_encoding("中文测试".encode("utf-8-sig")) != ("utf-8-sig", "中文测试"):
        raise AssertionError("UTF-8 BOM 识别/解码异常")


def smoke_cleaner():
    from core.cleaner import clean_text_string
    text, hits = clean_text_string("正文内容 https://ad.example.com 结束")
    if "ad.example.com" in text or not hits:
        raise AssertionError("URL 噪声规则未生效：%r hits=%d" % (text, len(hits)))


def smoke_stats():
    from core.batch import aggregate_stats, format_stats_text
    agg = aggregate_stats([])
    if agg.get("files") != 0 or agg.get("hits") != 0:
        raise AssertionError("aggregate_stats([]) 结果异常：%r" % agg)
    if "净化统计" not in format_stats_text(agg):
        raise AssertionError("format_stats_text 标题异常")


def smoke_diag_redact():
    import diag
    if "secret" in diag.redact("https://oapi.dingtalk.com/robot/send?access_token=secret"):
        raise AssertionError("redact 未遮蔽 access_token")
    masked = diag._mask_obj({"token": "t", "webhook": "https://x", "keep": 1})
    if masked["token"] != "***" or masked["webhook"] != "***" or masked["keep"] != 1:
        raise AssertionError("_mask_obj 脱敏异常")
    if not diag.default_export_path().endswith(".zip"):
        raise AssertionError("default_export_path 应以 .zip 结尾")


def smoke_diag_collect():
    import diag
    tmp = tempfile.mkdtemp(prefix="tp_diag_")
    try:
        out = diag.collect(os.path.join(tmp, "diag.zip"))
        with zipfile.ZipFile(out) as z:
            names = z.namelist()
            if "info.txt" not in names or "config_summary.json" not in names:
                raise AssertionError("诊断包缺少 info.txt / config_summary.json")
            info = z.read("info.txt").decode("utf-8")
            if diag.APP_NAME not in info or diag.app_version() not in info:
                raise AssertionError("info.txt 缺少应用名或版本号")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    args = set(sys.argv[1:])
    print("== 文本净化器 一键回归冒烟 ==")
    if "--no-docs" not in args:
        check("文档一致性", run_docs)
    if "--no-lint" not in args:
        check("ruff (F,B,E9)", run_lint)
    check("版本号", smoke_version)
    check("编码识别", smoke_encoding)
    check("文本净化", smoke_cleaner)
    check("批量统计", smoke_stats)
    check("诊断脱敏", smoke_diag_redact)
    check("诊断包导出", smoke_diag_collect)
    if ERRORS:
        print("\n结果：%d 项失败" % len(ERRORS))
        return 1
    print("\n结果：全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
