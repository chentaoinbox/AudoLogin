# 上海大学校园网自动登录工具

一个基于 Python 的校园网 Portal 自动认证程序，提供命令行核心与图形界面两种使用方式，适合在网络掉线后自动重连认证。

## 主要功能

- 自动完成 Portal 跳转链路并提取登录参数
- 支持按页面返回的公钥参数进行密码加密提交
- 登录前自动检测在线状态，已在线时不重复认证
- GUI 支持账号输入、状态显示与一键登录
- 支持记住密码、定时认证和本地日志记录
- 针对特定认证错误自动等待 2 秒后重试一次
- Windows 下最小化后不占用任务栏，只显示在右下角系统托盘的小图标，后台继续定时认证
- 单实例运行：重复双击 exe 只会唤醒已运行的窗口，托盘区不会出现多个小图标

## 项目结构

```text
Autologin/
├─ AutoLogin.py            # 认证核心逻辑（请求、参数解析、加密、登录）
├─ AutoLoginGUI.py         # Tkinter 图形界面 + Windows 系统托盘
├─ AutoLoginGUI.spec       # PyInstaller 打包配置（文件夹形式，含图标与 Tcl/Tk）
├─ version_info.txt        # exe 版本信息（文件属性里的描述/版本号）
├─ config/
│  └─ config.json          # 本地配置文件（首次保存配置后生成/更新）
├─ image/
│  ├─ logo.png             # 窗口图标、托盘小图标
│  └─ logo.ico             # exe 文件图标
├─ log/
│  └─ auth.log             # 运行日志（按需生成）
├─ LICENSE
└─ README.md
```

## 环境要求

- Windows（系统托盘功能仅在 Windows 下启用，其他平台自动降级为普通最小化）
- Python 3.8 及以上（推荐 3.10+）

## 安装依赖

```bash
pip install requests chardet pystray pillow pyinstaller
```

说明：tkinter、threading、json 等为标准库，通常无需额外安装；`pystray` + `pillow` 用于右下角托盘小图标，`pyinstaller` 用于打包 exe。

## 快速开始

### 图形界面方式（推荐）

```bash
python AutoLoginGUI.py
```

首次使用建议步骤：

1. 输入用户名和密码
2. 按需勾选记住密码
3. 按需开启定时运行并设置间隔（分钟）
4. 点击登录
5. 点最小化（或关闭按钮）即可收进右下角托盘，后台继续认证

### 系统托盘（Windows）

- **最小化**：窗口收起，任务栏不再显示按钮，只在右下角系统托盘保留小图标
- **左键单击托盘图标** / 菜单“显示主界面”：恢复窗口
- **菜单“立即登录”**：隐藏状态下也能手动触发一次认证
- **菜单“退出”**：真正退出程序（同时停止定时任务并保存配置）
- 托盘图标不可用时（例如被安全软件拦截），会自动降级为普通最小化并在状态栏提示，不会出现“窗口消失找不到程序”的情况

### 命令行方式

直接运行示例脚本：

```bash
python AutoLogin.py
```

在其他脚本中调用：

```python
from AutoLogin import AutoLogin

auth = AutoLogin(
		username="你的学号",
		password="你的密码",
		base_url="http://10.10.9.9",
		log_file="log/auth.log"
)
success, message = auth.login()
print(success, message)
```

## 配置文件说明

路径：config/config.json

字段说明：

- username：用户名
- password：Base64 编码后的密码（仅编码，不是强加密）
- remember：是否记住密码
- schedule_enabled：是否启用定时运行
- schedule_interval：定时间隔（分钟）

示例：

```json
{
	"username": "your_student_id",
	"password": "base64_password_here",
	"remember": false,
	"schedule_enabled": true,
	"schedule_interval": 30
}
```

## 日志与运行行为

- GUI 启动时会自动触发一次认证
- 日志默认写入 log/auth.log
- GUI 状态栏会显示认证中、成功、失败
- 认证核心文件日志记录 DEBUG，控制台默认仅显示 WARNING 及以上
- Windows 下最小化/关闭窗口只是收进托盘，定时任务照常执行；只有托盘菜单“退出”才会结束程序

## 打包为 EXE（文件夹形式）

使用 PyInstaller 打包为**文件夹（onedir）**形式，带程序图标与版本信息：

```bash
pyinstaller --noconfirm AutoLoginGUI.spec
```

产物：

```text
dist/AutoLoginGUI/
├─ AutoLoginGUI.exe        # 双击运行
└─ _internal/              # 运行依赖、image 资源（logo.png / logo.ico）、Tcl/Tk
```

说明：

- 整个 `dist/AutoLoginGUI` 文件夹复制到任意位置即可运行；配置与日志会在 exe 同级目录的 `config/`、`log/` 下生成
- exe 图标取自 `image/logo.ico`，文件属性中的名称/版本来自 `version_info.txt`
- 右下角托盘小图标取自打包进 `_internal/image/logo.png`（缺失时会自动生成一个兜底图标）
- `.spec` 会显式打包当前 Anaconda 环境中的 Tcl/Tk（conda 环境的 Tcl 数据目录在 `Library/lib`，PyInstaller 不会自动识别，否则打包后会报 `Can't find a usable init.tcl`）
- 无控制台窗口；如 exe 启动异常，会在 exe 同级目录写入 `error.log` 方便排查

## 常见问题

1. 登录失败或页面获取异常

- 确认当前网络环境可访问校园网 Portal
- 确认认证网关地址是否正确（默认 base_url 为 http://10.10.9.9）

2. 勾选记住密码后未自动填充

- 确认 config/config.json 写入成功
- 确认程序目录具备写权限

3. 定时运行未触发

- 确认已启用定时运行，且间隔大于 0
- 程序需保持运行：最小化/关闭到托盘后仍在运行，但不要用任务管理器结束进程

4. 最小化后找不到程序

- Windows 下窗口会收进任务栏右下角的托盘区（可能折叠在“^”里），单击托盘图标即可恢复
- 托盘菜单“退出”才会真正结束程序；双击 exe 重复启动只会唤醒已运行的实例

## 安全提示

- 记住密码使用 Base64 编码，不属于安全加密存储
- 共享设备不建议启用记住密码
- 如有安全要求，建议自行接入系统凭据管理或本地加密方案

## 许可证

本项目许可证见 LICENSE。

## 免责声明

本项目仅用于个人学习与合法合规的校园网络认证自动化，请勿用于任何未授权用途。
