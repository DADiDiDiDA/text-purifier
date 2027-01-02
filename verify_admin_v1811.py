# -*- coding: utf-8 -*-
"""v1.8.11 专项回归：单实例锁 + 启动异常记录提示。

- `_instance_mutex_name()` 按程序目录派生；不同目录名不同；
- `acquire_single_instance()`：非 Windows / 检测异常 → 'primary'（不阻塞使用）；
  Windows 命名互斥体首占成功；二次 acquire 落到 FindWindow 分支；
- main() 挂了单实例分流（activated/blocked → 退出，弹出提示）与启动 Toast 提示；
- `diag.crash_recent()`：无文件 / 过期 / 空文件 → 空串；新鲜异常 → 摘要；超长行截断。

运行：python verify_admin_v1811.py（仓库根目录）
"""
import atexit
import ctypes
import inspect
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "源码")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

TMP = tempfile.mkdtemp(prefix="tp_v1811_")
atexit.register(lambda: shutil.rmtree(TMP, ignore_errors=True))

import diag
diag.log_dir = lambda: TMP
import app as app_mod

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
    else:
        FAIL += 1
        print("FAIL: %s %s" % (name, detail))


# ============================================================
print("== 一、互斥体名 ==")
n1 = app_mod._instance_mutex_name()
check("名称带 Local\\ 前缀与 TextPurifier_", n1.startswith("Local\\TextPurifier_"), n1)
check("同一目录 → 同名", app_mod._instance_mutex_name() == n1)
orig_root = app_mod.ROOT
try:
    app_mod.ROOT = orig_root + "_x"
    n2 = app_mod._instance_mutex_name()
    check("不同目录 → 不同名", n2 != n1, "%s vs %s" % (n1, n2))
finally:
    app_mod.ROOT = orig_root

# ============================================================
print("== 二、acquire_single_instance ==")
if os.name != "nt":
    check("非 Windows 返回 primary", app_mod.acquire_single_instance() == "primary")
else:
    st1 = app_mod.acquire_single_instance()
    check("首次 acquire → primary", st1 == "primary", st1)
    check("互斥体句柄已持有", bool(app_mod._single_instance_handle))
    # 已有实例：FindWindow 找不到标题窗口 → 走完 50 次重试返回 blocked；
    # 真机上若恰好开着窗口会返回 activated —— 两种都算「不是 primary」。
    t0 = time.time()
    st2 = app_mod.acquire_single_instance()
    took = time.time() - t0
    check("二次 acquire 判定已有实例", st2 in ("activated", "blocked"), st2)
    check("二次 acquire 等待窗口有上限（≤10s）", took < 10.0, "%.1fs" % took)
    # 清理互斥体句柄，避免影响后续用例
    try:
        import ctypes
        ctypes.windll.kernel32.ReleaseMutex(ctypes.c_void_p(app_mod._single_instance_handle))
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(app_mod._single_instance_handle))
    except Exception:
        pass
    app_mod._single_instance_handle = None

# 检测异常不阻塞使用：坏掉 kernel32 后仍应 primary
orig_win = getattr(ctypes, "WinDLL", None)
try:
    ctypes.WinDLL = lambda *a, **k: (_ for _ in ()).throw(OSError("no dll"))
    check("检测异常 → primary（不阻塞正常使用）",
          app_mod.acquire_single_instance() == "primary")
finally:
    if orig_win is not None:
        ctypes.WinDLL = orig_win

# ============================================================
print("== 三、main() 分流与启动提示 ==")
mainsrc = inspect.getsource(app_mod.main)
check("main 调 acquire_single_instance", "acquire_single_instance" in mainsrc)
check("activated → 静默退出", "activated" in mainsrc and "return 0" in mainsrc)
check("blocked → 弹「已在运行」提示", "已在运行" in mainsrc and "QMessageBox" in mainsrc)
check("main 启动后延迟检测异常记录", "_startup_crash_hint" in mainsrc
      and "crash_recent" in mainsrc)
hint_src = inspect.getsource(app_mod.main)
check("提示走 Toast（warning）", "Toast(" in hint_src and '"warning"' in hint_src)

# ============================================================
print("== 四、diag.crash_recent ==")
cpath = os.path.join(TMP, "crash.log")
check("无 crash.log → 空串", diag.crash_recent() == "")

def write_crash(body):
    with open(cpath, "w", encoding="utf-8") as f:
        f.write(body)

# 过期（25h 前）→ 空串
write_crash("\n===== 2026-12-31 · v1.8.10 · ui =====\nValueError: old\n")
old = time.time() - 25 * 3600
os.utime(cpath, (old, old))
check("过期异常 → 空串", diag.crash_recent() == "")

# 新鲜空文件 → 空串
write_crash("")
check("空 crash.log → 空串", diag.crash_recent() == "")

# 新鲜异常 → 摘要
now = time.time()
write_crash("\n===== 2027-01-02 · v1.8.11 · ui · 启动或运行失败 =====\nRuntimeError: tp-boom-ZZ\n")
os.utime(cpath, (now, now))
s = diag.crash_recent()
check("新鲜异常 → 非空且含最后错误", bool(s) and "tp-boom-ZZ" in s, s)
check("摘要含路径", "crash.log" in s, s)

# 超长行截断（… 在中部，尾部仍是路径）
write_crash("\n===== t =====\n" + "Y" * 500 + "\n")
os.utime(cpath, (now, now))
s2 = diag.crash_recent()
check("超长行截断", len(s2) < 400 and "…" in s2, str(len(s2)))

# ============================================================
print("")
print("PASS=%d FAIL=%d" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
