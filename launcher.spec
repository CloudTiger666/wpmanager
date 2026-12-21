# -*- mode: python ; coding: utf-8 -*-
# 单文件打包:携带模板、静态资源与默认配置,依赖 Flask 与 vdf。
a = Analysis(
    ["launcher.py"],
    pathex=["."],
    binaries=[],
    datas=[("templates", "templates"), ("static", "static"), ("config.json", "."), ("THIRD_PARTY_LICENSES.md", ".")],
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
    console=True,  # 保留控制台窗口
)
