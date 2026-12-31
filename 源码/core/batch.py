# -*- coding: utf-8 -*-
"""批量处理：整个书库/文件夹扫描、并发、断点续跑、日志审计。"""

from __future__ import annotations

import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from .parsers import SUPPORTED

STATE_VERSION = 1


@dataclass
class BatchTask:
    """单个批处理任务。"""
    path: str
    rel_path: str = ""
    status: str = "pending"         # pending / running / done / failed
    error: str = ""
    output: str = ""


@dataclass
class BatchState:
    """断点续跑状态。"""
    version: int = STATE_VERSION
    source_dir: str = ""
    tasks: Dict[str, Dict] = field(default_factory=dict)

    def save(self, path: str) -> None:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": self.version, "source_dir": self.source_dir,
                       "tasks": self.tasks}, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)

    @classmethod
    def load(cls, path: str) -> "BatchState":
        if not os.path.exists(path):
            return cls()
        try:
            with open(path, "r", encoding="utf-8") as f:
                d = json.load(f)
            if d.get("version") != STATE_VERSION:
                return cls()
            return cls(version=d["version"], source_dir=d.get("source_dir", ""),
                       tasks=d.get("tasks", {}))
        except Exception:
            return cls()


def scan_folder(root: str, recursive: bool = True,
                exclude: Optional[List[str]] = None) -> List[BatchTask]:
    """扫描文件夹中的可处理文件。"""
    # 默认跳过输出/备份目录，避免把程序自己的产物当成待处理文件
    exclude = list(exclude or []) + ["输出", "净化输出", "原件备份", ".git", "__pycache__", "venv", ".venv"]
    excl_lower = {str(x).lower() for x in exclude if x}
    tasks: List[BatchTask] = []
    if os.path.isfile(root):
        ext = os.path.splitext(root)[1].lower().lstrip(".")
        if ext in SUPPORTED:
            tasks.append(BatchTask(root, os.path.basename(root)))
        return tasks
    for dirpath, dirnames, filenames in os.walk(root):
        if not recursive:
            dirnames[:] = []
        # 按目录名精确排除（原先对 dirpath 做子串匹配，根目录名里含 "venv" 会误杀整棵树）
        dirnames[:] = [d for d in dirnames if d.lower() not in excl_lower]
        for fn in filenames:
            ext = os.path.splitext(fn)[1].lower().lstrip(".")
            if ext not in SUPPORTED:
                continue
            # 跳过已处理产物
            if ".净化版." in fn or ".原始版." in fn or ".差异版." in fn or ".处理报告." in fn:
                continue
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root)
            tasks.append(BatchTask(full, rel))
    tasks.sort(key=lambda t: t.rel_path)
    return tasks


class BatchProcessor:
    """批量处理器：并发执行、断点续跑、进度回调。"""

    def __init__(self, processor: Callable[[BatchTask], str],
                 max_workers: int = 4,
                 state_path: Optional[str] = None,
                 log_path: Optional[str] = None,
                 source_dir: Optional[str] = None):
        self.processor = processor
        self.max_workers = max(1, max_workers)
        self.state_path = state_path
        self.log_path = log_path
        self.source_dir = source_dir or ""
        self.state = BatchState.load(state_path) if state_path else BatchState()
        # 切换书库目录时丢弃旧的断点状态，避免把别的书库的完成记录当成本书库
        if self.source_dir and self.state.source_dir and self.state.source_dir != self.source_dir:
            self.state = BatchState(source_dir=self.source_dir)
        elif self.source_dir:
            self.state.source_dir = self.source_dir
        self._lock = threading.Lock()
        self._cancelled = False
        # 暂停/继续：事件置位＝运行，清除＝暂停（工作线程在取任务前等待）
        self._pause_event = threading.Event()
        self._pause_event.set()

    def cancel(self) -> None:
        self._cancelled = True
        self._pause_event.set()   # 取消时唤醒暂停中的线程，避免卡死

    def pause(self) -> None:
        """暂停队列：已在执行的任务会完成，其余任务等待直到 resume()。"""
        self._pause_event.clear()
        self._log("=== 已暂停批量任务 ===")

    def resume(self) -> None:
        """继续暂停的队列。"""
        self._pause_event.set()
        self._log("=== 继续批量任务 ===")

    def is_paused(self) -> bool:
        return not self._pause_event.is_set()

    def _wait_if_paused(self) -> None:
        while not self._pause_event.is_set() and not self._cancelled:
            self._pause_event.wait(0.1)

    def _log(self, msg: str) -> None:
        if not self.log_path:
            return
        with self._lock:
            # 单文件超过 1MB 时轮转为 .old（只留一份旧档），避免无限增长
            try:
                if os.path.exists(self.log_path) and os.path.getsize(self.log_path) >= (1 << 20):
                    old = self.log_path + ".old"
                    if os.path.exists(old):
                        os.remove(old)
                    os.replace(self.log_path, old)
            except OSError:
                pass
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(msg + "\n")

    def _unchanged_done(self, t: BatchTask) -> bool:
        """断点续跑：仅当状态为 done 且文件 mtime/size 未变化时跳过。"""
        rec = self.state.tasks.get(t.path)
        if not rec or rec.get("status") != "done":
            return False
        try:
            st = os.stat(t.path)
        except OSError:
            return False
        return rec.get("mtime") == st.st_mtime and rec.get("size") == st.st_size

    def run(self, tasks: List[BatchTask], resume: bool = False,
            progress: Optional[Callable[[int, int, str], None]] = None) -> Dict[str, BatchTask]:
        """执行批量任务。返回 {路径: 任务}。"""
        self._cancelled = False
        self._pause_event.set()
        pending = list(tasks)
        if resume:
            pending = []
            for t in tasks:
                if self._unchanged_done(t):
                    t.status = "done"
                else:
                    pending.append(t)

        results = {t.path: t for t in tasks}
        total = len(pending)
        done = 0
        self._log(f"=== 批量开始 {total} 个任务 ===")

        executor = ThreadPoolExecutor(max_workers=self.max_workers)
        futures = {executor.submit(self._safe_process, t): t for t in pending}
        try:
            for fut in as_completed(futures):
                if self._cancelled:
                    break
                t = futures[fut]
                try:
                    output, error = fut.result()
                except BaseException as e:
                    # 捕获 BaseException（含 SystemExit/KeyboardInterrupt 子类）：
                    # 单个任务的极端异常不得中断整批；记为 failed 后继续处理其它任务。
                    output, error = "", f"{type(e).__name__}: {e}"
                # 暂停期间被取消：该任务未真正执行，保持 pending 不记为完成
                if error is None and self._cancelled:
                    t.status = "pending"
                    continue
                t.output = output
                t.error = error
                t.status = "failed" if error else "done"
                try:
                    st = os.stat(t.path)
                    mtime, size = st.st_mtime, st.st_size
                except OSError:
                    mtime, size = 0, 0
                with self._lock:
                    self.state.tasks[t.path] = {
                        "status": t.status, "output": output,
                        "error": error, "rel_path": t.rel_path,
                        "mtime": mtime, "size": size,
                    }
                    if self.state_path:
                        self.state.save(self.state_path)
                done += 1
                self._log(f"[{t.status}] {t.rel_path}" + (f" - {error}" if error else ""))
                if progress:
                    progress(done, total, t.rel_path)
        finally:
            if self._cancelled:
                for f in futures:
                    f.cancel()
                # 不再等待正在执行的任务，避免取消后卡住
                executor.shutdown(wait=False, cancel_futures=True)
            else:
                executor.shutdown(wait=True)

        self._log(f"=== 批量结束 成功 {sum(1 for t in results.values() if t.status == 'done')} ===")
        return results

    def _safe_process(self, t: BatchTask):
        # 暂停时阻塞在工作线程内（不占 CPU）；取消时返回哨兵 ("", None)
        self._wait_if_paused()
        if self._cancelled:
            return "", None
        try:
            out = self.processor(t)
            return out, ""
        except Exception as e:
            return "", str(e)
