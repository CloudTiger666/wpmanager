# -*- mode: python ; coding: utf-8 -*-
# 单文件打包:携带模板、静态资源与默认配置,依赖 Flask、vdf 与 pywebview(原生窗口)。
# vendor/ 下是未经修改的第三方 RePKG.exe(MIT)及其许可证文本,解包功能运行时调用它。
a = Analysis(
    ["launcher.py"],
    pathex=["."],
    binaries=[],
    datas=[
        ("templates", "templates"),
        ("static", "static"),
        ("assets", "assets"),
        ("config.json", "."),
        ("THIRD_PARTY_LICENSES.md", "."),
        ("vendor/RePKG.exe", "vendor"),
        ("vendor/RePKG-LICENSE.txt", "vendor"),
        ("vendor/RePKG-THIRD-PARTY-NOTICES.txt", "vendor"),
    ],
    hiddenimports=["vdf"],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="wpmanager",
    debug=False,
    strip=False,
    upx=False,
    console=False,  # 窗口程序,不显示控制台黑窗
    icon="assets/icon.ico",
)
