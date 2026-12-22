"""启动器入口(打包用):后台跑本机 Flask 服务,用原生窗口(WebView2)显示页面,不打开浏览器。

关闭窗口即退出程序。如果 pywebview / WebView2 不可用,退回到旧行为:自动打开默认浏览器。
"""
import os
import sys
import threading
import webbrowser

from werkzeug.serving import make_server

from wpmanager.paths import resource_dir
from wpmanager.web import create_app

OPEN_BROWSER_DELAY = 2.0
LICENSES_NAME = "THIRD_PARTY_LICENSES.md"
WINDOW_TITLE = "壁纸管理器"
WINDOW_SIZE = (1280, 860)
WINDOW_MIN_SIZE = (960, 600)


def attach_console() -> None:
    """窗口程序没有控制台;--licenses 需要输出文字时,接到启动它的命令行上。"""
    if sys.platform != "win32":
        return
    import ctypes

    if ctypes.windll.kernel32.AttachConsole(-1):  # ATTACH_PARENT_PROCESS
        sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace")


def silence_missing_streams() -> None:
    """无控制台打包时 sys.stdout/stderr 为 None,换成空设备,避免日志和 print 出错。"""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


def print_licenses() -> None:
    """打印内置的第三方许可证声明(打包后随 exe 一起提供)。"""
    path = resource_dir() / LICENSES_NAME
    print(path.read_text(encoding="utf-8"))


def start_server(app, host: str, port: int):
    """在后台线程启动 HTTP 服务;配置的端口被占用时改用系统分配的空闲端口。"""
    try:
        server = make_server(host, port, app, threaded=True)
    except OSError:
        server = make_server(host, 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def run_window(url: str) -> bool:
    """打开原生窗口并阻塞到窗口关闭;无法使用 pywebview 时返回 False。"""
    try:
        import webview
    except ImportError:
        return False

    webview.settings["ALLOW_DOWNLOADS"] = True  # 导出 CSV 走浏览器式下载,会弹出另存为对话框
    webview.create_window(
        WINDOW_TITLE,
        url,
        width=WINDOW_SIZE[0],
        height=WINDOW_SIZE[1],
        min_size=WINDOW_MIN_SIZE,
        text_select=True,
    )
    icon = resource_dir() / "assets" / "icon.ico"
    try:
        webview.start(icon=str(icon) if icon.is_file() else None)
    except Exception as exc:  # 例如缺少 WebView2 运行时
        print(f"无法打开窗口,改用浏览器: {exc}")
        return False
    return True


def main() -> None:
    show_licenses = "--licenses" in sys.argv[1:]
    if show_licenses:
        attach_console()
    silence_missing_streams()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    if show_licenses:
        print_licenses()
        return

    app = create_app()
    cfg = app.extensions["wp_config"].snapshot()["server"]
    host = cfg["host"]
    server = start_server(app, host, int(cfg["port"]))
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '') else host}:{server.server_port}"

    if run_window(url):
        server.shutdown()
        return

    timer = threading.Timer(OPEN_BROWSER_DELAY, webbrowser.open, args=(url,))
    timer.daemon = True
    timer.start()
    print(f"壁纸管理器已启动: {url}  (Ctrl+C 退出)")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
