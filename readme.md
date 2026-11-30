# 上海大学校园网自动登录工具

一个基于 Python 的校园网 Portal 自动认证程序，提供命令行核心与图形界面两种使用方式，适合在网络掉线后自动重连认证。

## 主要功能

- 自动完成 Portal 跳转链路并提取登录参数
- 支持按页面返回的公钥参数进行密码加密提交
- 登录前自动检测在线状态，已在线时不重复认证
- GUI 支持账号输入、状态显示与一键登录
- 支持记住密码、本地日志记录
- 针对特定认证错误自动等待 2 秒后重试一次
- ping 驱动自动登录：任一站点不通立即认证，之后每分钟重试，全部通畅则不登录
- 日志按日/周（可配置）自动清理
- 窗口内显示内部版本号
- Windows 下最小化后不占用任务栏，只显示在右下角系统托盘的小图标，后台持续检测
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
│  ├─ logo.png             # 窗口/托盘小图标
│  ├─ logo.ico             # exe 文件图标
│  └─ window.ico           # 窗口与任务栏图标（多尺寸）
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
2. 按需勾选“记住密码”
3. 保持勾选“自动检测”（默认开启），程序会每隔一段时间 ping 外部站点
4. 按需选择“日志清理”周期（每日 / 每周）
5. 点“登 录”可立即手动认证一次
6. 点最小化收进右下角托盘；点 X 直接退出程序

### 自动登录逻辑（ping 检测）

- 默认 ping `www.baidu.com`、`cn.bing.com`、`www.bilibili.com`、`www.apple.com`
- **任一站点 ping 不通** → 立即执行认证；**全部通畅** → 跳过，不登录
- 检测间隔默认 **60 秒**：只要网络不通，就会每隔一个间隔自动再试一次登录，直到网络恢复
- 原来的“按固定间隔定时登录”逻辑已移除，登录完全由网络状态驱动
- 取消勾选“自动检测”后只在手动点“登 录”时认证

#### ping 参数全部可配置

界面上点 **“配置...”** 按钮即可修改，保存后立即生效并写入 `config/config.json`：

| 配置项 | 界面标签 | 默认值 | 范围 | 说明 |
|---|---|---|---|---|
| `ping_hosts` | 监测站点 | 上面四个站点 | — | 每行一个，任意不通即登录 |
| `ping_count` | 每个站点 ping 次数 | 1 | 1–10 | 对应 `ping -n N` |
| `ping_timeout_ms` | 单次 ping 超时（毫秒） | 1000 | 100–10000 | 对应 `ping -w N` |
| `ping_total_timeout` | 单站点总超时（秒） | 5 | 1–60 | 整条 ping 命令的兜底超时 |
| `check_interval` | 检测间隔（秒） | 60 | ≥5 | 每多少秒检测一次 |

- 也可以直接编辑 `config/config.json`（或在“配置...”窗口保存后参考自动生成的 `config/config.example.json`，里面有每项的中文说明），然后点主界面的“重载配置”或重启程序
- 非法值会被自动纠正到允许范围，站点列表支持逗号、分号、空格或换行分隔

### 日志清理（每日 / 每周，可配置）

- 界面“日志清理”下拉框可选 **每日** 或 **每周**，选择后写入配置文件
- 每日：每天 00:00 清理一次；每周：每周一 00:00 清理一次
- 程序启动时会按所选周期检查一次，超过周期则立即清理
- 清理内容：`log/` 目录下的日志文件（当前日志清空后继续写入），不影响认证功能

### 内部版本号

- 程序标题下方显示 `版本 x.y.z`，版本号取自 `version_info.txt`（打包后随程序一起分发）
- 右键 exe → 属性 → 详细信息也可以看到同样的版本号

### 系统托盘（Windows）

- **最小化**：窗口收起，任务栏不再显示按钮，只在右下角系统托盘保留小图标
- **点窗口的 X**：直接退出程序（同时移除托盘图标）
- **左键单击托盘图标** / 菜单“显示主界面”：恢复窗口
- **菜单“立即登录”**：隐藏状态下也能手动触发一次认证
- 托盘图标不可用时，最小化会改为“任务栏最小化 + 闪烁提醒”，不会出现窗口消失又找不到托盘的情况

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
- auto_check：是否启用自动检测（false 则只在手动点击时登录）
- log_clean_cycle：日志清理周期（day 每日 / week 每周）
- log_clean_last：上次清理日志的时间（程序自动维护）
- ping_hosts：监测站点列表（数组）
- ping_count：每个站点 ping 次数（1-10）
- ping_timeout_ms：单次 ping 超时毫秒数（100-10000）
- ping_total_timeout：单个站点整体超时秒数（1-60）
- check_interval：检测间隔秒数（≥5）

示例：

```json
{
	"username": "your_student_id",
	"password": "base64_password_here",
	"remember": false,
	"auto_check": true,
	"log_clean_cycle": "day",
	"log_clean_last": "2026-01-01T00:00:00",
	"ping_hosts": ["www.baidu.com", "cn.bing.com", "www.bilibili.com", "www.apple.com"],
	"ping_count": 1,
	"ping_timeout_ms": 1000,
	"ping_total_timeout": 5,
	"check_interval": 60
}
```

## 日志与运行行为

- GUI 启动后约 0.3 秒执行一次 ping 检测，之后按 `check_interval`（默认 60 秒）循环检测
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

3. 自动检测未生效

- 确认已勾选“自动检测”
- 若外网一直通畅，程序会跳过登录，这是预期行为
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
