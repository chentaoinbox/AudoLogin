import tkinter as tk
from tkinter import ttk
import threading
import base64
import os
import json
import datetime
import sys
import time
import re
import subprocess
import logging
import AutoLogin
from AutoLogin import AutoLogin  # 请确保 AutoLogin 类在 AutoLogin.py 中

# 系统托盘只在 Windows 下启用，其他平台自动降级为普通最小化
IS_WINDOWS = sys.platform == 'win32'

try:
    import pystray
    from PIL import Image, ImageDraw
    TRAY_AVAILABLE = True
except Exception:
    pystray = None
    Image = None
    ImageDraw = None
    TRAY_AVAILABLE = False

MUTEX_NAME = r"Local\AutoLoginGUI_SingleInstance_Mutex"
WINDOW_TITLE = "上海大学校园网自动登录"
SW_RESTORE = 9

# 内部版本号（显示在程序标题下方）
APP_VERSION = "1.3.1"
VERSION_INFO_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'version_info.txt')

# 网络检测默认参数（可在界面“配置…”或 config/config.json 中覆盖）
PING_HOSTS = ['www.baidu.com', 'cn.bing.com', 'www.bilibili.com', 'www.apple.com']
PING_COUNT = 1              # 每个站点 ping 次数
PING_TIMEOUT_MS = 1000      # 单次 ping 等待毫秒数
PING_TOTAL_TIMEOUT = 5      # 单个站点整体超时（秒）
CHECK_INTERVAL_SECONDS = 60  # 检测轮询间隔（秒）
PING_CREATION_FLAGS = 0x08000000 if sys.platform == 'win32' else 0   # CREATE_NO_WINDOW
RE_PING_REPLY = re.compile(r'TTL[=:]', re.IGNORECASE)   # ping 收到回复的标志

# config.json 中的网络检测字段
NET_KEYS = ('ping_hosts', 'ping_count', 'ping_timeout_ms', 'ping_total_timeout', 'check_interval')
EXAMPLE_CONFIG_NAME = 'config.example.json'

# 日志清理周期：可配置 day / week
LOG_CLEAN_LAST_KEY = 'log_clean_last'
LOG_CLEAN_CYCLE_KEY = 'log_clean_cycle'


def _read_version_info():
    """读取 version_info.txt 中的版本号（打包后文件在 exe 同级目录，源码运行时在脚本目录）"""
    if getattr(sys, 'frozen', False):
        candidates = [os.path.join(os.path.dirname(sys.executable), 'version_info.txt')]
    else:
        candidates = [VERSION_INFO_FILE]
    for path in candidates:
        try:
            if not os.path.exists(path):
                continue
            text = open(path, encoding='utf-8', errors='replace').read()
            m = re.search(r"StringStruct\('ProductVersion',\s*'([^']+)'\)", text)
            if m:
                return m.group(1)
        except Exception:
            continue
    return APP_VERSION


class LoginGUI:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title(WINDOW_TITLE)
        self.root.geometry("500x430")
        self.root.configure(bg='white')
        self.root.resizable(False, False)

        # 确定程序所在路径（支持 PyInstaller 打包）
        if getattr(sys, 'frozen', False):
            self.base_path = os.path.dirname(sys.executable)          # exe 所在目录
            self.resource_path = sys._MEIPASS                         # 资源解压目录（_internal）
        else:
            self.base_path = os.path.dirname(__file__)                # 脚本所在目录
            self.resource_path = self.base_path                       # 未打包时资源就在脚本目录

        # 配置文件夹和配置文件
        self.config_dir = os.path.join(self.base_path, 'config')
        self.config_file = os.path.join(self.config_dir, 'config.json')
        self.log_dir = os.path.join(self.base_path, 'log')
        self.log_file = os.path.join(self.log_dir, 'auth.log')
        icon_path = os.path.join(self.resource_path,"image", 'logo.png')
        self.ensure_dirs()
        self.is_logging_in = False
        self.auth = None
        # 网络检测（ping）驱动的自动登录
        self.check_id = None
        self.check_running = False
        self.auto_check_enabled = True
        self._auto_thread = None
        # 网络检测参数（load_config 时会从配置覆盖）
        self.net = {
            'ping_hosts': list(PING_HOSTS),
            'ping_count': PING_COUNT,
            'ping_timeout_ms': PING_TIMEOUT_MS,
            'ping_total_timeout': PING_TOTAL_TIMEOUT,
            'check_interval': CHECK_INTERVAL_SECONDS,
        }
        self.config_window = None
        # 日志定期清理
        self.log_clean_id = None
        self.version = _read_version_info()

        # 系统托盘相关状态
        self.tray_icon = None
        self.tray_ready = False
        self.tray_failed = False
        self.tray_thread = None
        self.session_end = False     # 真正退出程序（而非隐藏到托盘）
        self.min_icon = None
        self.icon = None
        self.hwnd = None
        self._window_icon_set = False
        self._wndproc_ref = None
        self._old_wndproc = None

        self.set_default_icon(self.root)
        if os.path.exists(icon_path):
            self.icon = tk.PhotoImage(file=icon_path)
            try:
                self.min_icon = self.icon.subsample(2, 2)
            except Exception:
                self.min_icon = None

        # 样式：白色背景，深色文字
        self.style = ttk.Style()
        self.style.theme_use('clam')
        self.style.configure('TLabel', background='white', foreground='#333333', font=('微软雅黑', 10))
        self.style.configure('TEntry', fieldbackground='white', foreground='#333333', font=('微软雅黑', 10))
        self.style.configure('TButton', background='white', foreground='#333333', font=('微软雅黑', 10))
        self.style.configure('TCheckbutton', background='white', foreground='#333333', font=('微软雅黑', 10))
        self.style.map('TButton', background=[('active', '#f0f0f0')])
        self.style.configure('TFrame', background='white')
        # 主容器
        main_frame = ttk.Frame(self.root,style='TFrame')
        main_frame.pack(expand=True, fill='both', padx=20, pady=20)

        # 标题
        ttk.Label(main_frame, text="上海大学校园网自动登录", font=('微软雅黑', 18, 'bold')).pack()
        # 内部版本号
        self.version_label = ttk.Label(main_frame, text=f"版本 {self.version}",
                                       foreground='#888888', font=('微软雅黑', 9))
        self.version_label.pack(pady=(2, 14))

        # 用户名
        user_frame = ttk.Frame(main_frame)
        user_frame.pack(fill='x', pady=5)
        ttk.Label(user_frame, text="用户名:", width=8, anchor='e').pack(side='left', padx=(0, 10))
        self.username_entry = ttk.Entry(user_frame, width=30)
        self.username_entry.pack(side='left', fill='x', expand=True)

        # 密码
        pwd_frame = ttk.Frame(main_frame)
        pwd_frame.pack(fill='x', pady=5)
        ttk.Label(pwd_frame, text="密码:", width=8, anchor='e').pack(side='left', padx=(0, 10))
        self.password_entry = ttk.Entry(pwd_frame, width=30, show="*")
        self.password_entry.pack(side='left', fill='x', expand=True)

        # 记住密码
        self.remember_var = tk.BooleanVar()
        ttk.Checkbutton(main_frame, text="记住密码", variable=self.remember_var,
                        command=self.on_remember_toggle).pack(pady=5, anchor='center')

        # 自动检测区域（居中）
        timer_frame = ttk.Frame(main_frame)
        timer_frame.pack(pady=5, fill='x')

        inner_frame = ttk.Frame(timer_frame)
        inner_frame.pack(anchor='center')

        self.auto_check_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(inner_frame, text="自动检测（ping 不通每分钟自动登录）", variable=self.auto_check_var,
                        command=self.on_auto_check_toggle).pack(side='left')

        self.next_run_label = ttk.Label(inner_frame, text="", foreground='#666666')
        self.next_run_label.pack(side='left', padx=(10, 0))

        # 日志清理周期（可配置：每日 / 每周）
        log_frame = ttk.Frame(main_frame)
        log_frame.pack(pady=(2, 5), fill='x')
        log_inner = ttk.Frame(log_frame)
        log_inner.pack(anchor='center')
        ttk.Label(log_inner, text="日志清理:").pack(side='left', padx=(0, 6))
        self.log_cycle_var = tk.StringVar(value='每日')
        self.log_cycle_box = ttk.Combobox(log_inner, textvariable=self.log_cycle_var, width=6,
                                          values=('每日', '每周'), state='readonly')
        self.log_cycle_box.pack(side='left')
        self.log_cycle_box.bind('<<ComboboxSelected>>', self.on_log_cycle_change)

        # 登录按钮
        self.login_btn = ttk.Button(main_frame, text="登 录", command=self.start_login, width=20)
        self.login_btn.pack(pady=15)
        btn_row = ttk.Frame(main_frame)
        btn_row.pack(pady=(0, 10))
        self.config_btn = ttk.Button(btn_row, text="配置...", command=self.open_config_window, width=9)
        self.config_btn.pack(side='left', padx=(0, 6))
        self.reload_btn = ttk.Button(btn_row, text="重载配置", command=self.reload_config, width=9)
        self.reload_btn.pack(side='left')

        # 状态栏
        self.status_var = tk.StringVar()
        self.status_label = ttk.Label(main_frame, textvariable=self.status_var, foreground='blue')
        self.status_label.pack(pady=5)

        # 加载配置
        self.load_config()
        self._update_auth_instance()

        # 窗口关闭事件：Windows 下隐藏到托盘，其他平台直接退出
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

        # 创建系统托盘图标（仅 Windows 且 pystray 可用时）
        if IS_WINDOWS and TRAY_AVAILABLE:
            self.setup_tray()
        self._bind_window_events()

    # ---------------- 系统托盘 ----------------

    def _outer_rect(self, win):
        """返回窗口外框（含标题栏/边框）的 (left, top, width, height)；失败时返回 None"""
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.WinDLL('user32', use_last_error=True)
            user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            user32.GetAncestor.restype = ctypes.c_void_p
            hwnd = user32.GetAncestor(ctypes.c_void_p(int(win.winfo_id())), 2)  # GA_ROOT
            if not hwnd:
                return None
            rect = wintypes.RECT()
            if not user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(rect)):
                return None
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            if w <= 0 or h <= 0:
                return None
            return rect.left, rect.top, w, h
        except Exception:
            return None

    def center_on_screen(self, win=None, width=None, height=None):
        """把窗口按屏幕尺寸的相对位置居中：偏移 = (屏幕尺寸 - 窗口外框尺寸) / 2

        先用 Win32 的 GetWindowRect 量出整窗（含标题栏/边框）尺寸与客户区差值，
        再调用 `wm geometry` 把窗口摆到 (屏幕 - 整窗) / 2 的位置。
        """
        win = win or self.root
        try:
            win.update_idletasks()
            sw = win.winfo_screenwidth()
            sh = win.winfo_screenheight()
            cw = min(int(width or win.winfo_width() or win.winfo_reqwidth()), sw)
            ch = min(int(height or win.winfo_height() or win.winfo_reqheight()), sh)
            rect = self._outer_rect(win)
            if rect:
                left, top, ow, oh = rect
                # wm geometry 的 +x+y 直接作用于整窗左上角，无需额外加边框偏移
                x = max(0, (sw - ow) // 2)
                y = max(0, (sh - oh) // 2)
                win.geometry(f"{cw}x{ch}+{x}+{y}")
                return x, y
            # 取不到外框（非 Windows 等）：按客户区居中
            x = max(0, (sw - cw) // 2)
            y = max(0, (sh - ch) // 2)
            win.geometry(f"{cw}x{ch}+{x}+{y}")
            return x, y
        except tk.TclError:
            return None

    def center_window(self, win=None):
        """窗口居中：先按请求尺寸居中，等布局稳定后再校正一次（避免尺寸变化后偏位）"""
        win = win or self.root
        self.center_on_screen(win)
        try:
            win.after(50, lambda: self.center_on_screen(win))
        except tk.TclError:
            pass

    def _tray_image(self):
        """加载托盘小图标：优先使用 image/logo.png，缺失时用 Pillow 生成一个简单图标"""
        candidates = [
            os.path.join(self.resource_path, "image", "logo.png"),
            os.path.join(self.resource_path, "image", "logo.ico"),
        ]
        for path in candidates:
            if os.path.exists(path):
                try:
                    return Image.open(path).convert("RGBA")
                except Exception:
                    continue
        # 兜底：蓝底白色向上箭头（表示“上线”）
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle((2, 2, 61, 61), radius=14, fill=(43, 87, 154, 255))
        draw.polygon([(32, 12), (52, 36), (12, 36)], fill=(255, 255, 255, 255))
        draw.rectangle((24, 36, 40, 52), fill=(255, 255, 255, 255))
        return img

    def _in_main(self, func, *args):
        """托盘线程调用：把界面操作转交主线程执行"""
        try:
            self.root.after(0, lambda: func(*args))
        except Exception:
            pass

    def _ui_update(self, func, *args, **kwargs):
        """线程安全的界面更新：主线程直接执行，工作线程交给主线程调度"""
        if threading.current_thread() is threading.main_thread():
            try:
                func(*args, **kwargs)
            except tk.TclError:
                pass
            return
        try:
            self.root.after(0, lambda: func(*args, **kwargs))
        except Exception:
            pass

    def setup_tray(self):
        try:
            menu = pystray.Menu(
                pystray.MenuItem("显示主界面", self._tray_show, default=True),
                pystray.MenuItem("立即登录", self._tray_login),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("退出", self._tray_exit),
            )
            self.tray_icon = pystray.Icon(
                "AutoLogin",
                self._tray_image(),
                WINDOW_TITLE,
                menu,
            )
        except Exception as e:
            self.tray_icon = None
            self.tray_failed = True
            self.update_status(f"系统托盘初始化失败，最小化将保留任务栏按钮: {e}", False)
            return
        self._start_tray_thread()

    def _start_tray_thread(self):
        self.tray_thread = threading.Thread(target=self._run_tray, name="tray", daemon=True)
        self.tray_thread.start()

    def _run_tray(self):
        try:
            self.tray_icon.run(setup=self._on_tray_ready)
        except Exception as e:
            # 托盘启动失败不影响主程序，降级为普通最小化（保留任务栏按钮）
            self.tray_ready = False
            self.tray_failed = True
            self._ui_update(self.update_status, f"托盘图标启动失败，最小化将保留任务栏按钮: {e}", False)

    def _on_tray_ready(self, icon):
        self.tray_ready = True
        self.tray_failed = False
        try:
            icon.visible = True
        except Exception:
            pass

    def _tray_show(self, icon=None, item=None):
        self._in_main(self.restore_window)

    def _tray_login(self, icon=None, item=None):
        self._in_main(self.start_login)

    def _tray_exit(self, icon=None, item=None):
        self._in_main(self.quit_app)

    def is_window_visible(self):
        try:
            return self.root.winfo_ismapped() == 1 and self.root.state() != 'withdrawn'
        except Exception:
            return False

    def _bind_window_events(self):
        """监听最小化事件（点最小化按钮、Alt+Tab 或右键“最小化”都会触发）"""
        if not (IS_WINDOWS and TRAY_AVAILABLE):
            return
        self.root.bind('<Unmap>', self._on_unmap)

    def _on_unmap(self, event=None):
        if event is not None and event.widget is not self.root:
            return
        self.root.after(120, self._check_minimized)

    def _check_minimized(self):
        if self.session_end:
            return
        # 托盘图标不可用时不做隐藏，改为任务栏最小化 + 闪烁提醒，避免“找不到程序”
        if not self.tray_ready:
            self._flash_taskbar()
            return
        try:
            state = self.root.state()
        except tk.TclError:
            return
        if state == 'iconic':
            self.hide_to_tray()

    def _flash_taskbar(self):
        if not IS_WINDOWS:
            return
        try:
            import ctypes
            hwnd = self._get_hwnd()
            if hwnd:
                ctypes.windll.user32.FlashWindow(ctypes.c_void_p(hwnd), True)
        except Exception:
            pass

    def hide_to_tray(self):
        """隐藏窗口（withdraw 后任务栏按钮一并消失），只在右下角系统托盘保留小图标。

        托盘不可用时退化为“任务栏最小化 + 闪烁提醒”，避免窗口消失又找不到托盘图标。
        """
        if self.session_end:
            return
        if not self.tray_ready:
            try:
                self.root.iconify()
                self._flash_taskbar()
            except tk.TclError:
                pass
            return
        try:
            self.root.withdraw()
        except tk.TclError:
            pass

    def _hide_to_tray_silent(self):
        self.hide_to_tray()

    def restore_window(self):
        """从托盘恢复主窗口"""
        if self.session_end:
            return
        try:
            self.root.deiconify()
            self.root.state('normal')
            self.center_window(self.root)
            self.root.lift()
            self.root.attributes('-topmost', True)
            self.root.after(200, lambda: self.root.attributes('-topmost', False))
            self.root.focus_force()
        except tk.TclError:
            pass

    def _get_hwnd(self):
        """获取 tk 主窗口句柄

        Tk 窗口的 wrapper（实际顶层窗口）才带标题栏/任务栏按钮；
        winfo_id() 是内部子窗口，窗口过程子类化必须用 wrapper。
        """
        if self.hwnd:
            return self.hwnd
        try:
            import ctypes
            user32 = ctypes.WinDLL('user32', use_last_error=True)
            GA_ROOT = 2
            user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            user32.GetAncestor.restype = ctypes.c_void_p
            ident = int(self.root.winfo_id())
            root_hwnd = user32.GetAncestor(ctypes.c_void_p(ident), GA_ROOT)
            self.hwnd = root_hwnd or ident
            return self.hwnd
        except Exception:
            return None

    def set_default_icon(self, window):
        """给窗口设置图标：优先 image/window.ico，其次 logo.png（不覆盖 Tk 默认图标）"""
        base = getattr(self, 'resource_path', None) or os.path.dirname(os.path.abspath(__file__))
        ico_path = os.path.join(base, 'image', 'window.ico')
        png_path = os.path.join(base, 'image', 'logo.png')
        if os.path.exists(ico_path):
            try:
                window.iconbitmap(ico_path.replace('\\', '/'))
                self._window_icon_set = True
                return
            except Exception:
                pass
        if os.path.exists(png_path):
            try:
                image = tk.PhotoImage(file=png_path)
                factor = max(1, image.width() // 32)
                if factor > 1:
                    image = image.subsample(factor, factor)
                window.iconphoto(True, image)
                window._window_icon_image = image
                self._window_icon_set = True
            except Exception:
                pass

    def ensure_dirs(self):
        for d in [self.config_dir, self.log_dir]:
            if not os.path.exists(d):
                os.makedirs(d)

    def load_config(self):
        default_config = {
            'username': '',
            'password': '',
            'remember': False,
            'auto_check': True,
            'log_clean_cycle': 'day',
        }
        config = default_config.copy()
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    loaded = json.load(f)
                    config.update(loaded)
            except:
                pass

        self.username_entry.delete(0, tk.END)
        self.password_entry.delete(0, tk.END)
        if config['username']:
            self.username_entry.insert(0, config['username'])
        if config['password']:
            try:
                pwd = base64.b64decode(config['password']).decode()
                self.password_entry.insert(0, pwd)
            except:
                pass
        self.remember_var.set(config['remember'])
        self.auto_check_var.set(bool(config.get('auto_check', True)))
        self.log_cycle_var.set('每周' if config.get('log_clean_cycle') == 'week' else '每日')
        self.auto_check_enabled = self.auto_check_var.get()
        # 网络检测参数（缺省时用内置默认值）
        self.net = {
            'ping_hosts': self._parse_hosts(config.get('ping_hosts')) or list(PING_HOSTS),
            'ping_count': self._parse_int(config.get('ping_count'), PING_COUNT, 1, 10),
            'ping_timeout_ms': self._parse_int(config.get('ping_timeout_ms'), PING_TIMEOUT_MS, 100, 10000),
            'ping_total_timeout': self._parse_int(config.get('ping_total_timeout'), PING_TOTAL_TIMEOUT, 1, 60),
            'check_interval': self._parse_int(config.get('check_interval'), CHECK_INTERVAL_SECONDS, 5, 86400),
        }

    def save_config(self):
        config = self._load_config_dict()
        config.update({
            'username': self.username_entry.get().strip(),
            'password': '',
            'remember': self.remember_var.get(),
            'auto_check': self.auto_check_var.get(),
            'log_clean_cycle': 'week' if self.log_cycle_var.get() == '每周' else 'day',
        })
        config.update(self.net)
        if self.remember_var.get() and config['username'] and self.password_entry.get():
            config['password'] = base64.b64encode(self.password_entry.get().encode()).decode()
        else:
            config['password'] = ''
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
        except:
            pass

    @staticmethod
    def _parse_hosts(value):
        """把配置里的站点列表（列表或逗号/换行分隔的字符串）解析成主机名列表"""
        if value is None:
            return []
        if isinstance(value, str):
            parts = re.split(r'[,，;；\s]+', value)
        elif isinstance(value, (list, tuple)):
            parts = [str(v) for v in value]
        else:
            return []
        hosts = []
        for item in parts:
            item = item.strip().strip('/')
            if not item:
                continue
            # 去掉 http(s):// 前缀
            if '://' in item:
                item = item.split('://', 1)[1]
            item = item.split('/', 1)[0]
            if item and item not in hosts:
                hosts.append(item)
        return hosts

    @staticmethod
    def _parse_int(value, default, low, high):
        try:
            n = int(float(value))
        except Exception:
            return default
        return max(low, min(high, n))

    def _default_config(self):
        return {
            'username': '',
            'password': '',
            'remember': False,
            'auto_check': True,
            'log_clean_cycle': 'day',
            'ping_hosts': list(PING_HOSTS),
            'ping_count': PING_COUNT,
            'ping_timeout_ms': PING_TIMEOUT_MS,
            'ping_total_timeout': PING_TOTAL_TIMEOUT,
            'check_interval': CHECK_INTERVAL_SECONDS,
        }

    def write_example_config(self):
        """在 config 目录写一份带注释说明的示例配置，方便手工编辑"""
        try:
            self.ensure_dirs()
            path = os.path.join(self.config_dir, EXAMPLE_CONFIG_NAME)
            example = self._default_config()
            example.update({
                '_说明': '网络检测相关配置说明',
                '_ping_hosts': '监测站点列表，任一站点 ping 不通就执行登录（可增删）',
                '_ping_count': '每个站点 ping 的次数（1-10）',
                '_ping_timeout_ms': '单次 ping 等待毫秒数（100-10000）',
                '_ping_total_timeout': '单个站点整体超时秒数（1-60）',
                '_check_interval': '检测间隔秒数（>=5），默认 60 即每分钟检测一次',
                '_log_clean_cycle': '日志清理周期：day 每日 / week 每周',
                '_auto_check': '是否启用自动检测（false 则只在手动点击时登录）',
            })
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(example, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def open_config_window(self):
        """弹窗编辑网络检测参数，保存后立即生效"""
        if self.config_window is not None:
            try:
                self.config_window.lift()
                return
            except tk.TclError:
                self.config_window = None
        win = tk.Toplevel(self.root)
        self.config_window = win
        win.title("网络检测配置")
        win.configure(bg='white')
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()
        self.center_window(win)

        frame = ttk.Frame(win, style='TFrame')
        frame.pack(padx=18, pady=14, fill='both')

        ttk.Label(frame, text="监测站点（每行一个，任一不通则登录）:").grid(row=0, column=0, sticky='w')
        hosts_text = tk.Text(frame, width=40, height=5, font=('Consolas', 9))
        hosts_text.grid(row=1, column=0, sticky='we', pady=(2, 10))
        hosts_text.insert('1.0', '\n'.join(self.net.get('ping_hosts') or PING_HOSTS))

        vars_map = {}

        def add_row(row, label, key, hint):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky='w', pady=2)
            v = tk.StringVar(value=str(self.net.get(key)))
            e = ttk.Entry(frame, textvariable=v, width=10)
            e.grid(row=row, column=0, sticky='e', pady=2)
            ttk.Label(frame, text=hint, foreground='#888888').grid(row=row, column=1, sticky='w', padx=(8, 0))
            vars_map[key] = v

        add_row(2, "每个站点 ping 次数：", 'ping_count', '1-10')
        add_row(3, "单次 ping 超时（毫秒）：", 'ping_timeout_ms', '100-10000')
        add_row(4, "单站点总超时（秒）：", 'ping_total_timeout', '1-60')
        add_row(5, "检测间隔（秒）：", 'check_interval', '≥5，默认 60')

        result = {'saved': False}

        def do_save():
            hosts = self._parse_hosts(hosts_text.get('1.0', 'end'))
            if not hosts:
                self.update_status("监测站点不能为空", False)
                return
            self.net = {
                'ping_hosts': hosts,
                'ping_count': self._parse_int(vars_map['ping_count'].get(), PING_COUNT, 1, 10),
                'ping_timeout_ms': self._parse_int(vars_map['ping_timeout_ms'].get(), PING_TIMEOUT_MS, 100, 10000),
                'ping_total_timeout': self._parse_int(vars_map['ping_total_timeout'].get(), PING_TOTAL_TIMEOUT, 1, 60),
                'check_interval': self._parse_int(vars_map['check_interval'].get(), CHECK_INTERVAL_SECONDS, 5, 86400),
            }
            self.save_config()
            self.write_example_config()
            result['saved'] = True
            win.destroy()
            if self.auto_check_enabled:
                self.schedule_check(delay_ms=500)
            self.update_status(
                f"配置已保存：{len(hosts)} 个站点，每 {self.net['check_interval']} 秒检测一次", True)

        def do_cancel():
            win.destroy()

        btns = ttk.Frame(frame)
        btns.grid(row=6, column=0, columnspan=2, pady=(12, 0))
        ttk.Button(btns, text="保存", command=do_save, width=10).pack(side='left', padx=6)
        ttk.Button(btns, text="取消", command=do_cancel, width=10).pack(side='left', padx=6)

        win.protocol("WM_DELETE_WINDOW", do_cancel)

    def _load_config_dict(self):
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        return data
            except Exception:
                pass
        return {}

    def _update_auth_instance(self):
        username = self.username_entry.get().strip()
        password = self.password_entry.get().strip()
        if username and password:
            try:
                self.auth = AutoLogin(username, password, log_file=self.log_file)
            except Exception as e:
                self.auth = None
                self.update_status(f"创建认证实例失败: {str(e)}", False)
        else:
            self.auth = None

    def on_remember_toggle(self):
        self.save_config()
        self._update_auth_instance()

    def on_auto_check_toggle(self):
        self.auto_check_enabled = self.auto_check_var.get()
        self.save_config()
        if self.auto_check_enabled:
            self.schedule_check(delay_ms=1000)
        else:
            self.cancel_schedule()
            self.next_run_label.config(text="自动检测已关闭")
            self.update_status("自动检测已关闭，仅在手动点击时登录", None)

    def reload_config(self):
        self.load_config()
        self._update_auth_instance()
        if self.auto_check_enabled:
            self.schedule_check(delay_ms=1000)
        self.update_status("已重载配置文件", None)

    # ---------------- 网络检测（ping）驱动的自动登录 ----------------

    def schedule_check(self, delay_ms=None):
        """安排下一次网络检测：默认为配置的检测间隔（秒）"""
        if self.session_end:
            return
        self.cancel_schedule()
        if delay_ms is None:
            delay_ms = int(self.net.get('check_interval', CHECK_INTERVAL_SECONDS)) * 1000
        next_time = datetime.datetime.now() + datetime.timedelta(milliseconds=delay_ms)
        self.next_run_label.config(text=f"下次检测: {next_time.strftime('%H:%M:%S')}")
        self.check_id = self.root.after(delay_ms, self._check_callback)

    def cancel_schedule(self):
        if self.check_id:
            try:
                self.root.after_cancel(self.check_id)
            except Exception:
                pass
            self.check_id = None

    def _check_callback(self):
        self.check_id = None
        self.next_run_label.config(text="")
        if self.session_end or not self.auto_check_enabled:
            return
        self.start_auto_check()

    def start_auto_check(self):
        """后台线程做 ping 检测：任一站不通则认证，全部通畅则跳过"""
        if self.session_end or self.check_running:
            return
        self.check_running = True
        threading.Thread(target=self._auto_check_worker, name="netcheck", daemon=True).start()

    def _auto_check_worker(self):
        try:
            try:
                network_ok, failed_hosts, _detail = self.check_network()
            except Exception as e:
                network_ok, failed_hosts = False, []
                self.update_status(f"网络检测异常：{e}", False)
            if network_ok:
                self.update_status("网络连通正常，跳过登录", True)
            else:
                names = '、'.join(failed_hosts) or '检测异常'
                self.update_status(f"网络异常（{names} 不通），开始认证...", False)
                self.login_now()
        finally:
            self.check_running = False
            self._ui_update(self._schedule_next_check)

    def _schedule_next_check(self):
        if not self.session_end and self.auto_check_enabled:
            self.schedule_check()

    def check_network(self):
        """逐个 ping 监测站点，返回 (全部连通?, 未连通站点列表, 详情文本)"""
        failed = []
        details = []
        for host in (self.net.get('ping_hosts') or PING_HOSTS):
            ok, text = self.ping_host(host)
            details.append(text)
            if not ok:
                failed.append(host)
        return (len(failed) == 0), failed, "；".join(details)

    def ping_host(self, host):
        """用系统 ping 命令检测单个站点（参数取自 self.net），返回 (是否连通, 说明文本)"""
        count = int(self.net.get('ping_count', PING_COUNT))
        wait_ms = int(self.net.get('ping_timeout_ms', PING_TIMEOUT_MS))
        total = int(self.net.get('ping_total_timeout', PING_TOTAL_TIMEOUT))
        if IS_WINDOWS:
            cmd = ['ping', '-n', str(count), '-w', str(wait_ms), host]
        else:
            cmd = ['ping', '-c', str(count), '-W', str(max(1, wait_ms // 1000)), host]
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=total,
                creationflags=PING_CREATION_FLAGS,
            )
            raw = proc.stdout or b''
            output = raw.decode('gbk', errors='replace') if IS_WINDOWS else raw.decode('utf-8', errors='replace')
            # 以“是否收到回复”为准，而不是只看返回码（不同系统返回码不一致）
            ok = bool(RE_PING_REPLY.search(output))
        except subprocess.TimeoutExpired:
            return False, f"{host}: 超时"
        except Exception as e:
            return False, f"{host}: ping 执行失败({e})"
        return ok, f"{host}: {'通' if ok else '不通'}"

    # ---------------- 日志定期清理（每日 / 每周，可配置） ----------------

    def log_cycle_mode(self):
        return 'week' if self.log_cycle_var.get() == '每周' else 'day'

    def on_log_cycle_change(self, event=None):
        self.save_config()
        # 立刻按新周期判断是否需要清理
        self.startup_log_cleanup()
        self.schedule_log_cleanup()
        self.update_status(f"日志清理周期：{self.log_cycle_var.get()}", None)

    def startup_log_cleanup(self):
        """启动/切换周期时检查：按配置周期判断是否需要清理"""
        try:
            if self._log_clean_due():
                self.clear_logs()
                self._mark_log_cleaned()
        except Exception:
            pass

    def _log_clean_due(self):
        last = self._load_config_dict().get(LOG_CLEAN_LAST_KEY)
        now = datetime.datetime.now()
        if not last:
            return True
        try:
            last_dt = datetime.datetime.fromisoformat(last)
        except Exception:
            return True
        if self.log_cycle_mode() == 'week':
            return (now.date() - last_dt.date()).days >= 7
        return last_dt.date() != now.date()

    def clear_logs(self):
        """删除 log 目录下的旧日志文件（保留当前正在写的那份），并关闭多余的文件句柄"""
        removed = 0
        keep = os.path.abspath(self.log_file)
        current = os.path.abspath(self.log_file)
        if os.path.isdir(self.log_dir):
            for name in os.listdir(self.log_dir):
                path = os.path.join(self.log_dir, name)
                if not os.path.isfile(path):
                    continue
                if os.path.abspath(path) == keep:
                    # 当前日志：清空内容，继续写
                    try:
                        open(path, 'w', encoding='utf-8').close()
                        removed += 1
                    except Exception:
                        pass
                    continue
                try:
                    os.remove(path)
                    removed += 1
                except Exception:
                    try:
                        open(path, 'w', encoding='utf-8').close()
                        removed += 1
                    except Exception:
                        pass
        return removed

    def _mark_log_cleaned(self):
        config = self._load_config_dict()
        config[LOG_CLEAN_LAST_KEY] = datetime.datetime.now().isoformat(timespec='seconds')
        config[LOG_CLEAN_CYCLE_KEY] = self.log_cycle_mode()
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def schedule_log_cleanup(self):
        """计算下一次清理时间：每日 -> 次日 00:00；每周 -> 下周一 00:00"""
        self.cancel_log_cleanup()
        now = datetime.datetime.now()
        target = (now + datetime.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        if self.log_cycle_mode() == 'week':
            # 距离下周一 00:00
            target = (now + datetime.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
            while target.weekday() != 0:
                target += datetime.timedelta(days=1)
        delay_ms = max(1, int((target - now).total_seconds() * 1000))
        self.log_clean_id = self.root.after(delay_ms, self._log_cleanup_callback)

    def cancel_log_cleanup(self):
        if self.log_clean_id:
            try:
                self.root.after_cancel(self.log_clean_id)
            except Exception:
                pass
            self.log_clean_id = None

    def _log_cleanup_callback(self):
        self.log_clean_id = None
        if self.session_end:
            return
        try:
            if self._log_clean_due():
                self.clear_logs()
                self._mark_log_cleaned()
                self.update_status("已按计划清理日志", None)
        except Exception:
            pass
        finally:
            self.schedule_log_cleanup()

    def on_closing(self):
        """点窗口的 X：直接退出程序（同时清理托盘图标）"""
        self.destroy_app()

    def quit_app(self):
        """真正退出：保存配置、停止托盘图标并销毁窗口"""
        if self.session_end:
            return
        self.destroy_app()

    def destroy_app(self):
        """退出程序（点击关闭按钮、托盘菜单“退出”或单实例转发都走这里）"""
        if self.session_end:
            return
        self.session_end = True
        try:
            self.cancel_schedule()
            self.cancel_log_cleanup()
            self.save_config()
        except Exception:
            pass
        self.stop_tray()
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def stop_tray(self):
        icon = self.tray_icon
        self.tray_ready = False
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass

    def start_login(self):
        """手动点“登录”：立即认证（不影响自动检测节奏）"""
        if self.session_end:
            return
        self.login_now()

    def login_now(self):
        if self.session_end:
            return
        if self.is_logging_in:
            self.update_status("登录任务正在执行中，请稍后重试", False)
            return
        if not self.auth:
            self._update_auth_instance()
            if not self.auth:
                self.update_status("请检查用户名和密码是否正确", False)
                return
        self.login_btn.config(state=tk.DISABLED)
        self.update_status("正在认证，请稍候...", None)
        self.is_logging_in = True
        threading.Thread(target=self.do_login, daemon=True).start()

    def do_login(self):
        try:
            success, message = self.auth.login()
            if success:
                self.update_status(f"认证成功：{message}", True)
                self.save_config()
                self._update_auth_instance()
                self._ui_update(self.login_btn.config, state=tk.NORMAL)
            else:
                # 检查是否为指定的错误信息
                if "WEB认证设备未注册" in message and "请确认SAM+/portal/设备上的参数配置是否一致" in message:
                    self.update_status(f"第一次认证失败：{message}，2秒后重试...", False)
                    time.sleep(2)
                    self.update_status("正在重试...", None)
                    try:
                        retry_success, retry_message = self.auth.login()
                        if retry_success:
                            self.update_status(f"重试认证成功：{retry_message}", True)
                            self.save_config()
                            self._update_auth_instance()
                        else:
                            self.update_status(f"重试认证失败：{retry_message}", False)
                    except Exception as e:
                        self.update_status(f"重试时发生异常：{str(e)}", False)
                    finally:
                        self._ui_update(self.login_btn.config, state=tk.NORMAL)
                else:
                    # 其他错误不重试
                    self.update_status(f"认证失败：{message}", False)
                    self._ui_update(self.login_btn.config, state=tk.NORMAL)
        except Exception as e:
            self.update_status(f"发生异常：{str(e)}", False)
            self._ui_update(self.login_btn.config, state=tk.NORMAL)
        finally:
            self.is_logging_in = False

    def set_version_label(self, text):
        try:
            self.version_label.configure(text=text)
        except Exception:
            pass

    def update_status(self, message, success):
        def _update():
            self.status_var.set(message)
            if success is True:
                self.status_label.configure(foreground='green')
            elif success is False:
                self.status_label.configure(foreground='red')
            else:
                self.status_label.configure(foreground='blue')
        self._ui_update(_update)

    def _install_win_close_hook(self):
        """让窗口的 X 直接退出程序（不拦截为隐藏），并保证托盘图标一起清理"""
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.WinDLL('user32', use_last_error=True)
            pythonapi = ctypes.pythonapi
            pythonapi.PyGILState_Ensure.restype = ctypes.c_int
            pythonapi.PyGILState_Ensure.argtypes = []
            pythonapi.PyGILState_Release.argtypes = [ctypes.c_int]
            WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                                         wintypes.WPARAM, wintypes.LPARAM)
            user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
            user32.SetWindowLongPtrW.restype = ctypes.c_void_p
            user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
            user32.GetWindowLongPtrW.restype = ctypes.c_void_p
            user32.CallWindowProcW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT,
                                               wintypes.WPARAM, wintypes.LPARAM]
            user32.CallWindowProcW.restype = ctypes.c_ssize_t
            user32.DefWindowProcW.argtypes = [ctypes.c_void_p, wintypes.UINT,
                                              wintypes.WPARAM, wintypes.LPARAM]
            user32.DefWindowProcW.restype = ctypes.c_ssize_t

            hwnd = self._get_hwnd()
            if not hwnd:
                return
            GWLP_WNDPROC = -4
            WM_SYSCOMMAND = 0x0112
            SC_MINIMIZE = 0xF020
            if getattr(self, '_wndproc_hwnd', None):
                return  # 已安装
            self._wndproc_hwnd = hwnd
            prev = user32.GetWindowLongPtrW(ctypes.c_void_p(hwnd), GWLP_WNDPROC)

            def _wndproc(h, msg, wparam, lparam):
                gil = pythonapi.PyGILState_Ensure()
                try:
                    if not self.session_end and msg == WM_SYSCOMMAND and (wparam & 0xFFF0) == SC_MINIMIZE:
                        if self.tray_ready:
                            self.hide_to_tray()
                            return 0
                except Exception:
                    pass
                finally:
                    pythonapi.PyGILState_Release(gil)
                if prev:
                    return user32.CallWindowProcW(ctypes.c_void_p(prev), ctypes.c_void_p(h),
                                                  msg, wparam, lparam)
                return user32.DefWindowProcW(ctypes.c_void_p(h), msg, wparam, lparam)

            self._wndproc_ref = WNDPROC(_wndproc)
            result = user32.SetWindowLongPtrW(
                ctypes.c_void_p(hwnd), GWLP_WNDPROC, ctypes.cast(self._wndproc_ref, ctypes.c_void_p))
            if result:
                self._old_wndproc = result
            else:
                self._wndproc_ref = None
        except Exception:
            self._wndproc_ref = None

    def run(self):
        # 首次运行时生成示例配置，方便手工编辑
        self.write_example_config()
        # 主窗口按屏幕相对位置居中显示
        self.center_window(self.root)
        # 启动时先按配置周期清理一次日志，再开始周期任务
        self.startup_log_cleanup()
        self.schedule_log_cleanup()
        if self.auto_check_enabled:
            self.schedule_check(delay_ms=300)
        else:
            self.next_run_label.config(text="自动检测已关闭")
        # X 关闭 = 直接退出；最小化 = 收进托盘（托盘可用时）
        self._install_win_close_hook()
        if IS_WINDOWS:
            self.root.after(500, self._install_win_close_hook)
        if self.tray_failed:
            self.update_status("本次启动时系统托盘不可用，最小化将保留任务栏按钮", False)
        self.root.mainloop()


# ---------------- Windows 专属：右下角小图标 / 后台常驻 / 单实例 ----------------

class SingleInstanceGuard:
    """Windows 命名互斥量：保证只运行一个实例，托盘区不会出现重复小图标

    已有实例在运行时，先唤醒该实例的主窗口，再让本次启动直接退出。
    """

    def __init__(self, name=MUTEX_NAME):
        self.name = name
        self.handle = None

    def acquire(self):
        if not IS_WINDOWS:
            return True
        try:
            import ctypes
            from ctypes import wintypes
            kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
            kernel32.CreateMutexW.restype = wintypes.HANDLE
            kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            kernel32.WaitForSingleObject.restype = wintypes.DWORD
            kernel32.ReleaseMutex.argtypes = [wintypes.HANDLE]
            handle = kernel32.CreateMutexW(None, False, self.name)
            if not handle:
                return True
            wait_result = kernel32.WaitForSingleObject(handle, 0)
            if wait_result == 0x00000102:  # WAIT_TIMEOUT：已有实例持有互斥量
                self._activate_existing_instance()
                try:
                    kernel32.CloseHandle(handle)
                except Exception:
                    pass
                return False
            self.handle = handle
            return True
        except Exception:
            return True

    def release(self):
        if self.handle is None:
            return
        try:
            import ctypes
            kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel32.ReleaseMutex(self.handle)
            kernel32.CloseHandle(self.handle)
        except Exception:
            pass
        self.handle = None

    @staticmethod
    def _activate_existing_instance():
        """找到已运行实例的窗口并还原到前台"""
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.WinDLL('user32', use_last_error=True)
            EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            targets = []

            def _enum(hwnd, _lparam):
                try:
                    buf = ctypes.create_unicode_buffer(256)
                    user32.GetWindowTextW(hwnd, buf, 256)
                    if buf.value == WINDOW_TITLE:
                        targets.append(hwnd)
                except Exception:
                    pass
                return True

            user32.EnumWindows(EnumWindowsProc(_enum), 0)
            for hwnd in targets:
                user32.ShowWindow(hwnd, SW_RESTORE)
                user32.SetForegroundWindow(hwnd)
        except Exception:
            pass


def _log_frozen_error(text):
    """打包为无控制台 exe 后出错时，把堆栈写到程序目录下的 error.log 方便排查"""
    try:
        log_path = os.path.join(os.path.dirname(sys.executable), 'error.log')
        with open(log_path, 'a', encoding='utf-8') as f:
            f.write(f"\n[{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}]\n{text}\n")
    except Exception:
        pass


def main():
    guard = SingleInstanceGuard()
    if not guard.acquire():
        # 已有实例在运行：唤醒它后直接退出，托盘区不会出现第二个小图标
        return
    # 让 exe 拥有独立的 AppUserModelID，任务栏/开始菜单的图标与固定项不与其他程序混淆
    if IS_WINDOWS:
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AutoLogin.SHUCampusGUI")
        except Exception:
            pass
    try:
        app = LoginGUI()
        app.run()
    finally:
        guard.release()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except BaseException:
        import traceback
        err = traceback.format_exc()
        if getattr(sys, 'frozen', False):
            _log_frozen_error(err)
        raise

