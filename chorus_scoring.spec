# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec 文件
构建命令：pyinstaller chorus_scoring.spec
生成文件：dist/合唱评分系统/合唱评分系统.exe
"""

import os
from PyInstaller.utils.hooks import collect_data_files

block_cipher = None

# 需要一起打包进 exe 的数据文件（模板、静态资源）
added_files = [
    ('templates',  'templates'),   # Jinja2 模板
    ('static',     'static'),      # CSS / JS / 图片（不含用户上传）
]

a = Analysis(
    ['launcher.py'],
    pathex=['.'],
    binaries=[],
    datas=added_files,
    hiddenimports=[
        'flask',
        'werkzeug',
        'werkzeug.serving',
        'werkzeug.routing',
        'werkzeug.exceptions',
        'jinja2',
        'jinja2.ext',
        'click',
        'PIL',
        'PIL.Image',
        'PIL.ImageOps',
        'sqlite3',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='chorus_scoring',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,          # 不弹出黑色命令窗口
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # icon='static/favicon.ico',  # 如有图标取消注释
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='chorus_scoring',
)
