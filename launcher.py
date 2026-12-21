"""启动器入口(打包用):关闭调试与热重载,约 2 秒后自动打开默认浏览器。"""
import sys
import threading
import webbrowser

from wpmanager.paths import resource_dir
from wpmanager.web import create_app

OPEN_BROWSER_DELAY = 2.0
LICENSES_NAME = "THIRD_PARTY_LICENSES.md"


def print_licenses() -> None:
    """打印内置的第三方许可证声明(打包后随 exe 一起提供)。"""
    path = resource_dir() / LICENSES_NAME
    print(path.read_text(encoding="utf-8"))


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    if "--licenses" in sys.argv[1:]:
        print_licenses()
        return

    app = create_app()
    server = app.extensions["wp_config"].snapshot()["server"]
    host, port = server["host"], int(server["port"])
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '') else host}:{port}"

    timer = threading.Timer(OPEN_BROWSER_DELAY, webbrowser.open, args=(url,))
    timer.daemon = True
    timer.start()

    print(f"壁纸管理器已启动: {url}  (Ctrl+C 退出)")
    app.run(host=host, port=port, debug=False, use_reloader=False, threaded=True)


if __name__ == "__main__":
    main()
