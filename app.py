"""开发入口:按配置的 server 设置运行(默认 127.0.0.1:6789,debug 开启)。"""
from wpmanager.web import create_app

__all__ = ["create_app", "main"]


def main() -> None:
    app = create_app()
    server = app.extensions["wp_config"].snapshot()["server"]
    app.run(host=server["host"], port=int(server["port"]), debug=bool(server["debug"]))


if __name__ == "__main__":
    main()
