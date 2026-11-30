import tkinter as tk
from tkinter import ttk
import threading
import base64
import os
import json
import datetime
import sys
import time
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


class LoginGUI:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title(WINDOW_TITLE)
        self.root.geometry("500x420")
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
        self.scheduled_id = None
        self.schedule_enabled = False
        self.last_auto_run_minute = None
        self.auth = None

        # 系统托盘相关状态
        self.tray_icon = None
        self.tray_ready = False
        self.tray_failed = False
        self.tray_thread = None
        self.session_end = False     # 真正退出程序（而非隐藏到托盘）
        self.min_icon = None
        self.icon = None
        self.hwnd = None

        if os.path.exists(icon_path):
            self.icon = tk.PhotoImage(file=icon_path)
            self.root.iconphoto(True, self.icon)
            try:
                self.min_icon = self.icon.subsample(2, 2)
                self.root.iconphoto(True, self.min_icon)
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
        ttk.Label(main_frame, text="上海大学校园网自动登录", font=('微软雅黑', 18, 'bold')).pack(pady=(0, 20))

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

        # 定时运行区域（居中）
        timer_frame = ttk.Frame(main_frame)
        timer_frame.pack(pady=5, fill='x')

        # 内部居中容器
        inner_frame = ttk.Frame(timer_frame)
        inner_frame.pack(anchor='center')

        self.schedule_var = tk.BooleanVar()
        ttk.Checkbutton(inner_frame, text="定时运行", variable=self.schedule_var,
                        command=self.on_schedule_toggle).pack(side='left')

        self.interval_var = tk.StringVar(value="30")
        self.interval_entry = ttk.Entry(inner_frame, width=6, textvariable=self.interval_var, state='normal')
        self.interval_entry.pack(side='left', padx=(10, 5))
        self.interval_entry.bind('<KeyRelease>', self.on_interval_change)
        self.interval_entry.bind('<FocusOut>', self.on_interval_change)
        self.interval_entry.bind('<Return>', self.on_interval_change)

        ttk.Label(inner_frame, text="分钟").pack(side='left')
        self.next_run_label = ttk.Label(inner_frame, text="", foreground='#666666')
        self.next_run_label.pack(side='left', padx=(10, 0))

        # 登录按钮
        self.login_btn = ttk.Button(main_frame, text="登 录", command=self.start_login, width=20)
        self.login_btn.pack(pady=15)
        self.reload_btn = ttk.Button(main_frame, text="重载配置", command=self.reload_config, width=20)
        self.reload_btn.pack(pady=(0, 10))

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
        if not self.is_window_visible():
            # 启动时窗口未正常显示（例如被以最小化参数拉起），直接收起为托盘图标
            self._in_main(self._hide_to_tray_silent)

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
        # 托盘图标不可用时不做隐藏，避免最小化后找不到程序
        if not self.tray_ready:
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
        """隐藏窗口（withdraw 后任务栏按钮一并消失），只在右下角系统托盘保留小图标"""
        if self.session_end:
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
            self.root.lift()
            self.root.attributes('-topmost', True)
            self.root.after(200, lambda: self.root.attributes('-topmost', False))
            self.root.focus_force()
        except tk.TclError:
            pass

    def _get_hwnd(self):
        """获取 tk 主窗口句柄"""
        if self.hwnd:
            return self.hwnd
        try:
            import ctypes
            user32 = ctypes.windll.user32
            user32.GetParent.restype = ctypes.c_void_p
            hwnd = user32.GetParent(self.root.winfo_id())
            if not hwnd:
                hwnd = self.root.winfo_id()
            self.hwnd = hwnd
            return hwnd
        except Exception:
            return None

    def ensure_dirs(self):
        for d in [self.config_dir, self.log_dir]:
            if not os.path.exists(d):
                os.makedirs(d)

    def load_config(self):
        default_config = {
            'username': '',
            'password': '',
            'remember': False,
            'schedule_enabled': False,
            'schedule_interval': 30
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
        self.schedule_var.set(config.get('schedule_enabled', False))
        self.interval_var.set(str(config.get('schedule_interval', 30)))

        if self.schedule_var.get():
            self.enable_schedule()
        else:
            self.disable_schedule()

    def save_config(self):
        config = {
            'username': self.username_entry.get().strip(),
            'password': '',
            'remember': self.remember_var.get(),
            'schedule_enabled': self.schedule_var.get(),
            'schedule_interval': int(self.interval_var.get() or 30)
        }
        if self.remember_var.get() and config['username'] and self.password_entry.get():
            config['password'] = base64.b64encode(self.password_entry.get().encode()).decode()
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
        except:
            pass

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

    def on_schedule_toggle(self):
        if self.schedule_var.get():
            self.enable_schedule()
        else:
            self.disable_schedule()
        self.save_config()

    def on_interval_change(self, event=None):
        try:
            minutes = float(self.interval_var.get())
            if minutes <= 0:
                raise ValueError
        except:
            if self.schedule_enabled:
                self.next_run_label.config(text="下次运行: 间隔无效")
            return

        if self.schedule_enabled:
            self.schedule_login()
        self.save_config()

    def reload_config(self):
        self.load_config()
        self._update_auth_instance()
        self.update_status("已重载配置文件", None)

    def enable_schedule(self):
        self.schedule_enabled = True
        self.interval_entry.config(state='normal')
        self.schedule_login()

    def disable_schedule(self):
        self.schedule_enabled = False
        if self.scheduled_id:
            self.root.after_cancel(self.scheduled_id)
            self.scheduled_id = None
        self.next_run_label.config(text="")

    def schedule_login(self):
        if not self.schedule_enabled:
            return
        try:
            minutes = float(self.interval_var.get())
            if minutes <= 0:
                raise ValueError
            interval_ms = int(minutes * 60 * 1000)
        except:
            interval_ms = 30 * 60 * 1000

        # 先取消旧任务，避免重复排程导致短时间内多次自动触发
        if self.scheduled_id:
            self.root.after_cancel(self.scheduled_id)
            self.scheduled_id = None

        # 目标为“秒可变、毫秒固定”: 触发时间统一落在 *.000
        now_ms = time.time_ns() // 1_000_000
        next_run_ms = now_ms + interval_ms
        if next_run_ms % 1000 != 0:
            next_run_ms = ((next_run_ms // 1000) + 1) * 1000
        delay_ms = max(1, next_run_ms - now_ms)
        next_time = datetime.datetime.fromtimestamp(next_run_ms / 1000)
        self.next_run_label.config(text=f"下次运行: {next_time.strftime('%H:%M:%S')}")
        self.scheduled_id = self.root.after(delay_ms, self.scheduled_login_callback)

    def scheduled_login_callback(self):
        if not self.schedule_enabled:
            return
        self.scheduled_id = None

        # 防止在同一分钟内重复自动启动
        minute_key = datetime.datetime.now().strftime('%Y%m%d%H%M')
        if self.last_auto_run_minute == minute_key:
            self.schedule_login()
            return
        self.last_auto_run_minute = minute_key

        self.start_login()

    def on_closing(self):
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
            self.disable_schedule()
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
        if self.session_end:
            return
        if self.is_logging_in:
            self.update_status("登录任务正在执行中，请稍后重试", False)
            if self.schedule_enabled:
                self.schedule_login()
            return
        if self.schedule_enabled:
            self.schedule_login()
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

    def run(self):
        if IS_WINDOWS and self.tray_failed:
            self.update_status("本次启动时系统托盘不可用，最小化将保留任务栏按钮", False)
        self.do_login()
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

