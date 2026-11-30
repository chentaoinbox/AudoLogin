# -*- mode: python ; coding: utf-8 -*-
# PyInstaller 打包配置（文件夹/onedir 形式）：
#   - 无控制台窗口，带 exe 图标（image/logo.ico）与版本信息
#   - 打包 image 资源（logo.ico / logo.png，运行时用于窗口图标和右下角托盘小图标）
#   - 显式打包本环境（conda）中的 Tcl/Tk，避免打包后在非 Anaconda 环境运行时找不到 init.tcl
#
# 构建（在项目根目录执行）：
#   pyinstaller --noconfirm AutoLoginGUI.spec
# 产物：
#   dist/AutoLoginGUI/AutoLoginGUI.exe   （可整个文件夹复制到任意位置运行）

import os
import sys

ROOT = os.path.abspath(SPECPATH)
PREFIX = sys.prefix
ICON = os.path.join(ROOT, 'image', 'logo.ico')


def _first_existing(paths):
    for p in paths:
        if os.path.exists(p):
            return p
    return None


TCL_LIB = _first_existing([
    os.path.join(PREFIX, 'Library', 'lib', 'tcl8.6'),
    os.path.join(PREFIX, 'tcl', 'tcl8.6'),
])
TK_LIB = _first_existing([
    os.path.join(PREFIX, 'Library', 'lib', 'tk8.6'),
    os.path.join(PREFIX, 'tcl', 'tk8.6'),
])
TCL_DLL = _first_existing([
    os.path.join(PREFIX, 'Library', 'bin', 'tcl86t.dll'),
    os.path.join(PREFIX, 'DLLs', 'tcl86t.dll'),
])
TK_DLL = _first_existing([
    os.path.join(PREFIX, 'Library', 'bin', 'tk86t.dll'),
    os.path.join(PREFIX, 'DLLs', 'tk86t.dll'),
])

datas = [
    (os.path.join(ROOT, 'image'), 'image'),
    # 版本信息文件随程序打包，供界面显示内部版本号
    (os.path.join(ROOT, 'version_info.txt'), '.'),
]
binaries = []
if TCL_LIB:
    datas.append((TCL_LIB, '_tcl_data'))
if TK_LIB:
    datas.append((TK_LIB, '_tk_data'))
for dll in (TCL_DLL, TK_DLL):
    if dll:
        binaries.append((dll, '.'))

a = Analysis(
    [os.path.join(ROOT, 'AutoLoginGUI.py')],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=[
        'pystray._win32',
        'PIL.Image',
        'PIL.ImageDraw',
        'PIL.ImageFile',
        'PIL.PngImagePlugin',
        'PIL.IcoImagePlugin',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['numpy', 'matplotlib', 'pandas', 'scipy', 'IPython', 'pytest'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=None,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=None)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='AutoLoginGUI',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON if os.path.exists(ICON) else None,
    version=os.path.join(ROOT, 'version_info.txt')
    if os.path.exists(os.path.join(ROOT, 'version_info.txt')) else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='AutoLoginGUI',
)
