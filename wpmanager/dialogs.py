"""调用系统“选择文件夹”对话框(服务只监听本机,对话框显示在运行服务的这台电脑上)。"""
from __future__ import annotations

import os
import subprocess
import sys

DIALOG_TIMEOUT_SECONDS = 300

_PS_SCRIPT = r"""
Add-Type -AssemblyName System.Windows.Forms
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$owner = New-Object System.Windows.Forms.Form -Property @{ TopMost = $true }
$dlg = New-Object System.Windows.Forms.FolderBrowserDialog
$dlg.Description = $env:WP_DIALOG_TITLE
$dlg.ShowNewFolderButton = $false
if ($env:WP_DIALOG_INITIAL -and (Test-Path -LiteralPath $env:WP_DIALOG_INITIAL)) { $dlg.SelectedPath = $env:WP_DIALOG_INITIAL }
if ($dlg.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $dlg.SelectedPath }
"""


class DialogUnavailable(RuntimeError):
    """当前平台或环境无法弹出目录选择对话框。"""


def pick_directory(initial: str = "", title: str = "选择目录") -> str | None:
    """弹出目录选择框,返回所选路径;用户取消返回 None。"""
    if sys.platform != "win32":
        raise DialogUnavailable("当前系统不支持目录选择对话框,请手动输入路径")
    env = dict(os.environ, WP_DIALOG_TITLE=title, WP_DIALOG_INITIAL=initial or "")
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-NonInteractive", "-Command", _PS_SCRIPT],
            env=env,
            capture_output=True,
            timeout=DIALOG_TIMEOUT_SECONDS,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise DialogUnavailable(f"无法打开目录选择对话框: {exc}") from exc
    if proc.returncode != 0:
        raise DialogUnavailable("无法打开目录选择对话框")
    chosen = proc.stdout.decode("utf-8", errors="replace").strip()
    return chosen or None
