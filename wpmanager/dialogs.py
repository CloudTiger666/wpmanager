"""调用系统“选择文件夹”对话框(服务只监听本机,对话框显示在运行服务的这台电脑上)。"""
from __future__ import annotations

import os
import subprocess
import sys

DIALOG_TIMEOUT_SECONDS = 300

# 新式文件夹选择框(IFileOpenDialog + FOS_PICKFOLDERS),可直接粘贴路径。
# 服务进程不是前台进程,无法抢焦点;所以用一个透明的置顶窗口做父窗口,让对话框显示在浏览器之上。
_PS_SCRIPT = r"""
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class WpFolderPicker {
  [ComImport, Guid("DC1C5A9C-E88A-4dde-A5A1-60F82A20AEF7")] class FileOpenDialogRCW {}
  [ComImport, Guid("42f85136-db7e-439c-85f1-e4075d135fc8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IFileDialog {
    [PreserveSig] int Show(IntPtr parent);
    void SetFileTypes(uint count, IntPtr specs);
    void SetFileTypeIndex(uint index);
    void GetFileTypeIndex(out uint index);
    void Advise(IntPtr events, out uint cookie);
    void Unadvise(uint cookie);
    void SetOptions(uint options);
    void GetOptions(out uint options);
    void SetDefaultFolder(IShellItem item);
    void SetFolder(IShellItem item);
    void GetFolder(out IShellItem item);
    void GetCurrentSelection(out IShellItem item);
    void SetFileName([MarshalAs(UnmanagedType.LPWStr)] string name);
    void GetFileName([MarshalAs(UnmanagedType.LPWStr)] out string name);
    void SetTitle([MarshalAs(UnmanagedType.LPWStr)] string title);
    void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)] string text);
    void SetFileNameLabel([MarshalAs(UnmanagedType.LPWStr)] string label);
    void GetResult(out IShellItem item);
  }
  [ComImport, Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  interface IShellItem {
    void BindToHandler(IntPtr pbc, ref Guid bhid, ref Guid riid, out IntPtr ppv);
    void GetParent(out IShellItem parent);
    void GetDisplayName(uint sigdn, [MarshalAs(UnmanagedType.LPWStr)] out string name);
  }
  [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
  static extern void SHCreateItemFromParsingName(string path, IntPtr pbc, ref Guid riid, out IShellItem item);

  public static string Pick(IntPtr owner, string title, string initial) {
    IFileDialog dlg = (IFileDialog)new FileOpenDialogRCW();
    uint options;
    dlg.GetOptions(out options);
    dlg.SetOptions(options | 0x20u | 0x40u);  // FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM
    if (!String.IsNullOrEmpty(title)) dlg.SetTitle(title);
    if (!String.IsNullOrEmpty(initial) && System.IO.Directory.Exists(initial)) {
      try {
        Guid iid = typeof(IShellItem).GUID;
        IShellItem folder;
        SHCreateItemFromParsingName(initial, IntPtr.Zero, ref iid, out folder);
        dlg.SetFolder(folder);
      } catch (Exception) { }
    }
    if (dlg.Show(owner) != 0) return null;  // 取消或失败
    IShellItem result;
    dlg.GetResult(out result);
    string path;
    result.GetDisplayName(0x80058000u, out path);  // SIGDN_FILESYSPATH
    return path;
  }
}
'@
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$area = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
$owner = New-Object System.Windows.Forms.Form -Property @{
  TopMost = $true; ShowInTaskbar = $false; FormBorderStyle = 'None'; Opacity = 0
  StartPosition = 'Manual'; Size = New-Object System.Drawing.Size(1, 1)
  Location = New-Object System.Drawing.Point(($area.Left + $area.Width / 2), ($area.Top + $area.Height / 3))
}
$owner.Show()
$owner.Activate()
$path = [WpFolderPicker]::Pick($owner.Handle, $env:WP_DIALOG_TITLE, $env:WP_DIALOG_INITIAL)
$owner.Close()
if ($path) { Write-Output $path }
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
    except subprocess.TimeoutExpired:
        return None
    except (OSError, subprocess.SubprocessError) as exc:
        raise DialogUnavailable(f"无法打开目录选择对话框: {exc}") from exc
    if proc.returncode != 0:
        raise DialogUnavailable("无法打开目录选择对话框")
    chosen = proc.stdout.decode("utf-8", errors="replace").strip()
    return chosen or None
