# -*- coding: utf-8 -*-
"""v1.8.10 专项回归：必须管理员运行 + 错误处理完善。

运行：python verify_admin_v1810.py（仓库根目录）
"""
import atexit
import ctypes
import inspect
import os
import shutil
import sys
import tempfile
import threading
import types

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "源码")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

TMP = tempfile.mkdtemp(prefix="tp_v1810_")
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


print("== 一、必须管理员运行 ==")
spec_src = open(os.path.join(SRC, "TextPurifier.spec"), encoding="utf-8").read()
check("spec 启用 uac_admin=True", "uac_admin=True" in spec_src)
def _ver_tuple(v):
    return tuple(int(x) for x in str(v).split(".")[:3] if x.isdigit())

check("版本号 >= 1.8.10（app 与 diag 一致）",
      app_mod.APP_VERSION == diag.app_version()
      and _ver_tuple(app_mod.APP_VERSION) >= (1, 8, 10),
      (app_mod.APP_VERSION, diag.app_version()))
check("diag.is_admin 当前为管理员", diag.is_admin() is True)

orig_argv, orig_exe = list(sys.argv), sys.executable
has_frozen = hasattr(sys, "frozen")
orig_frozen = getattr(sys, "frozen", None)
try:
    sys.argv = ["app.py", "--selftest"]
    exe, params = diag.elevation_command()
    check("源码提权命令：python + app.py + 原参数",
          os.path.normcase(exe) == os.path.normcase(os.path.abspath(orig_exe))
          and "app.py" in params and "--selftest" in params, (exe, params))
    exe2, params2 = diag.elevation_command(["--x", "a b"])
    check("参数带空格正确加引号", '"a b"' in params2 and "--x" in params2, params2)
    sys.frozen = True
    sys.executable = r"C:\fake\文本净化器.exe"
    exe3, params3 = diag.elevation_command(["a"])
    check("打包版提权命令：exe + 原参数",
          exe3 == r"C:\fake\文本净化器.exe" and params3 == "a", (exe3, params3))
finally:
    sys.argv, sys.executable = orig_argv, orig_exe
    if has_frozen:
        sys.frozen = orig_frozen
    elif hasattr(sys, "frozen"):
        del sys.frozen

shell32 = ctypes.windll.shell32
orig_sew = shell32.ShellExecuteW
try:
    shell32.ShellExecuteW = lambda *a: 5
    ok, err = diag.relaunch_as_admin([])
    check("ShellExecuteW 返回 5 → 用户取消 UAC", ok is False and "取消" in err, (ok, err))
    shell32.ShellExecuteW = lambda *a: 42
    ok, err = diag.relaunch_as_admin([])
    check("ShellExecuteW 返回 >32 → 提权成功", ok is True and err == "", (ok, err))
finally:
    shell32.ShellExecuteW = orig_sew

orig_admin, orig_relaunch, orig_box = diag.is_admin, diag.relaunch_as_admin, app_mod._show_error_box
boxes, relaunches = [], []
try:
    app_mod._show_error_box = lambda text, title="": boxes.append(str(text))
    sys.argv = ["app.py"]
    check("已是管理员 → _ensure_admin 返回 None", app_mod._ensure_admin() is None)

    diag.is_admin = lambda: False
    diag.relaunch_as_admin = lambda args=None: (relaunches.append(list(args or [])),
                                                (True, ""))[1]
    rc = app_mod._ensure_admin()
    check("未提权 → 拉起管理员实例并退出（0）", rc == 0
          and relaunches and relaunches[-1] == [app_mod.ELEVATE_RETRY_ARG],
          (rc, relaunches))

    sys.argv = ["app.py", "--selftest", app_mod.ELEVATE_RETRY_ARG]
    relaunches.clear()
    rc = app_mod._ensure_admin()
    check("二次仍未提权 → 退出码 5 且不再重启",
          rc == 5 and not relaunches and boxes and "管理员" in boxes[-1], (rc, boxes))
    check("防循环标记已从 argv 移除", app_mod.ELEVATE_RETRY_ARG not in sys.argv, sys.argv)

    sys.argv = ["app.py"]
    diag.relaunch_as_admin = lambda args=None: (False, "用户取消了 UAC 提权")
    rc = app_mod._ensure_admin()
    check("提权失败 → 退出码 5、弹窗含原因",
          rc == 5 and boxes and "自动请求管理员权限失败" in boxes[-1]
          and "用户取消了 UAC 提权" in boxes[-1], (rc, boxes[-1:]))
finally:
    diag.is_admin, diag.relaunch_as_admin = orig_admin, orig_relaunch
    app_mod._show_error_box = orig_box
    sys.argv = orig_argv

msrc = inspect.getsource(app_mod.main)
check("main() 最前强制管理员提权",
      "_ensure_admin()" in msrc
      and msrc.find("_ensure_admin()") < msrc.find("diag.install_crash_hook()"), msrc[:300])
check("main() 安装线程/ unraisable 钩子", 'diag.install_thread_hooks("ui")' in msrc)
app_src = open(os.path.join(SRC, "app.py"), encoding="utf-8").read()
tail = app_src[app_src.rfind('if __name__ == "__main__":'):]
check("顶层入口兜底启动异常写 crash + 弹窗并退出 1",
      "write_crash_text" in tail and "_show_error_box" in tail and "sys.exit(1)" in tail,
      tail[:300])

print("== 二、crash.log 与线程钩子 ==")
crash_p = os.path.join(TMP, "crash.log")


def crash_text():
    try:
        with open(crash_p, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


try:
    os.remove(crash_p)
except OSError:
    pass
diag.write_crash_text("TP-HELLO", "boom-text", "ui")
check("write_crash_text 写 crash.log（含标签/组件）",
      "TP-HELLO" in crash_text() and "boom-text" in crash_text() and "ui" in crash_text())

orig_te, orig_uh = threading.excepthook, sys.unraisablehook
try:
    if hasattr(sys, "_diag_thread_hooks"):
        del sys._diag_thread_hooks
    diag.install_thread_hooks("ui")
    check("install_thread_hooks 挂线程与 unraisable 钩子",
          threading.excepthook is not orig_te and sys.unraisablehook is not orig_uh)
    before = len(crash_text())
    try:
        threading.excepthook(types.SimpleNamespace(
            exc_type=ValueError, exc_value=ValueError("tp-thread-boom"), exc_traceback=None,
            thread=types.SimpleNamespace(name="TP-T1")))
    except Exception:
        pass
    txt = crash_text()[before:]
    check("线程异常写 crash.log（含线程名）",
          "后台线程 TP-T1 未捕获异常" in txt and "tp-thread-boom" in txt, txt[-200:])

    before = len(crash_text())
    try:
        sys.unraisablehook(types.SimpleNamespace(
            exc_type=RuntimeError, exc_value=RuntimeError("tp-del-boom"),
            exc_traceback=None, object=object()))
    except Exception:
        pass
    txt = crash_text()[before:]
    check("unraisable 异常写 crash.log",
          "unraisable 异常" in txt and "tp-del-boom" in txt, txt[-200:])
finally:
    threading.excepthook, sys.unraisablehook = orig_te, orig_uh

print("结果：%d 通过 / %d 失败" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
