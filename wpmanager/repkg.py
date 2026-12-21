"""解包:调用随程序分发的 RePKG.exe,把 scene.pkg 解成文件并把 TEX 转成图片。

RePKG 是 NotScuffed 开发的第三方命令行工具(MIT 许可证,https://github.com/notscuffed/RePKG)。
本模块只把它当作外部程序启动,不修改、不链接、不移植它的代码,详见 ATTRIBUTION.md。

一次只运行一个任务;任务在后台线程里按顺序处理其中的壁纸,日志保存在内存里供前端轮询。
"""
from __future__ import annotations

import locale
import logging
import os
import subprocess
import sys
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import paths
from .wallpapers import EXTRACT_DIR_NAME

log = logging.getLogger(__name__)

EXE_NAME = "RePKG.exe"
PKG_NAME = "scene.pkg"
MAX_LOG_LINES = 5000
MAX_JOBS = 5
MAX_IDS = 500
CANCEL_WAIT_SECONDS = 3

# 单个壁纸的状态
PENDING, RUNNING, OK, FAILED, SKIPPED, CANCELLED = "pending", "running", "ok", "failed", "skipped", "cancelled"
# 任务的状态
JOB_RUNNING, JOB_DONE, JOB_CANCELLED = "running", "done", "cancelled"

class RepkgError(Exception):
    """解包请求无法执行。status 是对应的 HTTP 状态码。"""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def find_exe() -> Path | None:
    """打包后的 RePKG.exe 在资源目录的 vendor 下,源码运行时在仓库的 vendor 下。"""
    exe = paths.resource_dir() / "vendor" / EXE_NAME
    return exe if exe.is_file() else None


def output_encoding() -> str:
    """RePKG 在隐藏控制台运行时,按系统 ANSI 代码页写日志。中文 Windows 上是 GBK(cp936)。"""
    return locale.getpreferredencoding(False)


def build_command(exe: Path | str, pkg: Path | str, out_dir: Path | str, opts: dict[str, Any]) -> list[str]:
    """拼出 `RePKG.exe extract` 的参数列表。输入路径放在最后,所有值都以独立参数传递,不经过 shell。"""
    cmd = [os.fspath(exe), "extract"]
    if opts.get("copy_project"):
        cmd.append("-c")
    if opts.get("overwrite"):
        cmd.append("--overwrite")
    if opts.get("no_tex_convert"):
        cmd.append("--no-tex-convert")
    if opts.get("only_exts"):
        cmd += ["-e", opts["only_exts"]]
    if opts.get("ignore_exts"):
        cmd += ["-i", opts["ignore_exts"]]
    cmd += ["-o", os.fspath(out_dir), os.fspath(pkg)]
    return cmd


@dataclass
class ExtractItem:
    wid: str
    title: str | None
    pkg: Path | None  # None 表示壁纸里没有 scene.pkg
    dest: Path  # 壁纸目录下的 extracted,由服务端按 ID 拼出


class _Job:
    def __init__(self, items: list[ExtractItem], opts: dict[str, Any]):
        self.id = uuid.uuid4().hex
        self.items = items
        self.opts = opts
        self.status = JOB_RUNNING
        self.cancel = threading.Event()
        self.proc: Any = None
        self.log: list[str] = []
        self.log_start = 0  # self.log[0] 在完整日志里的序号(日志超出上限后会丢弃最早的行)
        self.states = [
            {"id": it.wid, "title": it.title, "status": PENDING if it.pkg else SKIPPED,
             "message": "" if it.pkg else f"没有找到 {PKG_NAME}", "dir": str(it.dest)}
            for it in items
        ]


class ExtractManager:
    def __init__(
        self,
        exe: Path | str | None = None,
        popen: Callable[..., Any] = subprocess.Popen,
    ):
        self._exe = Path(exe) if exe is not None else None
        self._popen = popen
        self._lock = threading.RLock()
        self._jobs: dict[str, _Job] = {}
        self._latest: str | None = None

    def exe_path(self) -> Path | None:
        return self._exe if self._exe is not None else find_exe()

    # ------------------------------------------------------------ 对外
    def start(self, items: list[ExtractItem], opts: dict[str, Any]) -> dict[str, Any]:
        exe = self.exe_path()
        if exe is None or not Path(exe).is_file():
            raise RepkgError(f"找不到 {EXE_NAME}(应位于 vendor 目录),无法解包", 500)
        if not items:
            raise RepkgError("没有要解包的壁纸")
        with self._lock:
            running = self._running_job()
            if running is not None:
                raise RepkgError("已有解包任务正在运行,请等待完成或先取消", 409)
            job = _Job(items, opts)
            self._jobs[job.id] = job
            self._latest = job.id
            while len(self._jobs) > MAX_JOBS:  # 丢弃最旧的已结束任务
                oldest = next(k for k in self._jobs if k != job.id)
                del self._jobs[oldest]
        threading.Thread(target=self._run, args=(job, Path(exe)), name="repkg-extract", daemon=True).start()
        return self.snapshot(job.id)

    def snapshot(self, job_id: str, since: int = 0) -> dict[str, Any]:
        """任务状态。job_id 为 "current" 时取最近一个任务。since 是已读到的日志序号。"""
        job = self._find(job_id)
        with self._lock:
            since = max(int(since), job.log_start)
            lines = job.log[since - job.log_start :]
            counts = {}
            for s in job.states:
                counts[s["status"]] = counts.get(s["status"], 0) + 1
            return {
                "id": job.id,
                "status": job.status,
                "output_dir": str(job.items[0].dest) if len(job.items) == 1 else "",
                "items": [dict(s) for s in job.states],
                "counts": counts,
                "log": lines,
                "next": since + len(lines),
            }

    def cancel(self, job_id: str) -> dict[str, Any]:
        job = self._find(job_id)
        with self._lock:
            if job.status == JOB_RUNNING:
                job.cancel.set()
                proc = job.proc
            else:
                proc = None
        if proc is not None:
            self._stop(proc)
        return self.snapshot(job.id)

    def item_dir(self, job_id: str) -> Path:
        """任务只有一个壁纸时返回它的 extracted 目录。多张壁纸各有各的目录,没有一个总目录可打开。"""
        job = self._find(job_id)
        if len(job.items) != 1:
            raise RepkgError("多张壁纸分别保存在各自目录下的 extracted 文件夹里")
        return job.items[0].dest

    # ------------------------------------------------------------ 内部
    def _find(self, job_id: str) -> _Job:
        with self._lock:
            key = self._latest if job_id == "current" else job_id
            job = self._jobs.get(key) if key else None
        if job is None:
            raise RepkgError("任务不存在", 404)
        return job

    def _running_job(self) -> _Job | None:
        return next((j for j in self._jobs.values() if j.status == JOB_RUNNING), None)

    def _append(self, job: _Job, line: str) -> None:
        with self._lock:
            job.log.append(line)
            extra = len(job.log) - MAX_LOG_LINES
            if extra > 0:
                del job.log[:extra]
                job.log_start += extra

    def _set(self, job: _Job, idx: int, status: str, message: str = "") -> None:
        with self._lock:
            job.states[idx]["status"] = status
            job.states[idx]["message"] = message

    @staticmethod
    def _stop(proc: Any) -> None:
        try:
            proc.terminate()
            try:
                proc.wait(timeout=CANCEL_WAIT_SECONDS)
            except subprocess.TimeoutExpired:
                proc.kill()
        except OSError:
            pass

    def _run(self, job: _Job, exe: Path) -> None:
        try:
            total = len(job.items)
            for idx, item in enumerate(job.items):
                if job.cancel.is_set():
                    break
                head = f"=== [{idx + 1}/{total}] {item.wid} {item.title or ''}".rstrip() + " ==="
                self._append(job, head)
                if item.pkg is None:
                    self._append(job, f"跳过:没有找到 {PKG_NAME}")
                    continue
                self._run_one(job, exe, idx, item)
            if job.cancel.is_set():
                for idx, s in enumerate(job.states):
                    if s["status"] in (PENDING, RUNNING):
                        self._set(job, idx, CANCELLED)
            if any(s["status"] == CANCELLED for s in job.states):
                self._append(job, "任务已取消(已写出的文件不会被删除)")
            else:
                c = {k: sum(1 for s in job.states if s["status"] == k) for k in (OK, FAILED, SKIPPED)}
                self._append(job, f"完成:成功 {c[OK]},失败 {c[FAILED]},跳过 {c[SKIPPED]}")
        except Exception:  # 后台线程里的异常不能丢,否则任务会一直显示运行中
            log.exception("解包任务异常")
            self._append(job, "内部错误,详见服务端日志")
            for idx, s in enumerate(job.states):
                if s["status"] in (PENDING, RUNNING):
                    self._set(job, idx, FAILED, "内部错误")
        finally:
            with self._lock:
                cancelled = any(s["status"] == CANCELLED for s in job.states)
                job.status = JOB_CANCELLED if cancelled else JOB_DONE
                job.proc = None

    def _run_one(self, job: _Job, exe: Path, idx: int, item: ExtractItem) -> None:
        out_dir = item.dest
        self._set(job, idx, RUNNING)
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
            kwargs: dict[str, Any] = {}
            if sys.platform == "win32":
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
            proc = self._popen(
                build_command(exe, item.pkg, out_dir, job.opts),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding=output_encoding(),
                errors="replace",
                **kwargs,
            )
        except OSError as exc:
            self._append(job, f"无法启动 {EXE_NAME}: {exc}")
            self._set(job, idx, FAILED, f"无法启动: {exc}")
            return
        with self._lock:
            job.proc = proc
        if job.cancel.is_set():  # 取消发生在进程创建之前
            self._stop(proc)
        done = False
        for line in proc.stdout:
            line = line.rstrip("\r\n")
            if line:
                self._append(job, line)
            if line.strip() == "Done":
                done = True
        code = proc.wait()
        with self._lock:
            job.proc = None
        if code == 0 and done:
            self._set(job, idx, OK, "")
        elif job.cancel.is_set():
            self._set(job, idx, CANCELLED)
        else:
            # RePKG 在输入文件不存在等情况下也返回 0,所以还要看它是否打印了 Done
            msg = f"RePKG 退出码 {code}" if code != 0 else "RePKG 没有报告完成,请查看日志"
            self._set(job, idx, FAILED, msg)
