#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SkyOS 1.0.3.0 — SkyTechnology. Рабочий стол, SkyLauncher и StasyaVPN для Debian."""

import codecs
import queue
import signal
import shlex

import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox, simpledialog, filedialog, colorchooser, Tk
import os
import sys
import json
import shutil
import subprocess
import multiprocessing
import tempfile
import zipfile
import traceback
import urllib.request
import urllib.parse
import ctypes
import threading
import time
import hashlib
import random
import re
import mimetypes
import platform
try:
    import psutil
except ImportError:
    psutil = None
from pathlib import Path
from datetime import datetime, timedelta

def _patch_messagebox_topmost():
    for _fn_name in ("showinfo", "showwarning", "showerror", "askyesno", "askokcancel", "askyesnocancel"):
        _orig = getattr(messagebox, _fn_name)
        def _make_wrapper(fn):
            def _wrapped(title=None, message=None, **options):
                if "parent" not in options and tk._default_root is not None:
                    _top = tk.Toplevel(tk._default_root)
                    _top.withdraw()
                    _top.attributes("-topmost", True)
                    options["parent"] = _top
                    try:
                        return fn(title, message, **options)
                    finally:
                        _top.destroy()
                return fn(title, message, **options)
            return _wrapped
        setattr(messagebox, _fn_name, _make_wrapper(_orig))
_patch_messagebox_topmost()

if __name__ == "__main__":
    log_dir = Path.home() / "SkyOS_User"
    log_dir.mkdir(parents=True, exist_ok=True)
    sys.stdout = open(log_dir / "skyos_debug.log", "a", encoding="utf-8", buffering=1)
    sys.stderr = sys.stdout
    print("=== SkyOS запущен ===")



# ==================== АВТОМАТИЧЕСКАЯ УСТАНОВКА PYTHON-БИБЛИОТЕК ====================
# Список необходимых пакетов в формате (имя_для_import, имя_пакета_pip)
REQUIRED_PACKAGES = [
    ('PIL', 'Pillow'),
    ('cv2', 'opencv-python'),
    ('pyaudio', 'pyaudio'),
    ('psutil', 'psutil'),
    ('requests', 'requests'),
    ('vlc', 'python-vlc'),
    ('keyboard', 'keyboard'),
    ('pycaw', 'pycaw'),
    ('comtypes', 'comtypes'),
]

import socket

MIRROR_HOST = "skyos-pypi-mirror.onrender.com"
MIRROR_URL = "https://skyos-pypi-mirror.onrender.com/simple/"

def has_internet_connection(hosts=None, timeout=5):
    """Проверяет доступ к интернету. Приоритет — зеркало SkyOS (РФ)."""
    if hosts is None:
        hosts = ((MIRROR_HOST, 443), ("8.8.8.8", 53), ("1.1.1.1", 53))
    elif isinstance(hosts, str):
        hosts = ((hosts, 53),)
    for host, port in hosts:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                sock.settimeout(timeout)
                sock.connect((host, port))
            return True
        except OSError:
            continue
    return False


def check_and_install_packages(parent_window):
    """Проверяет наличие Python-библиотек и устанавливает недостающие."""
    try:
        _home = os.path.expanduser("~")
        _skyos_dir = os.path.join(_home, "SkyOS_User")
        os.makedirs(_skyos_dir, exist_ok=True)
        INSTALL_LOG_FILE = os.path.join(_skyos_dir, "install.log")
    except Exception:
        INSTALL_LOG_FILE = None

    def _flog(msg):
        try:
            if INSTALL_LOG_FILE:
                with open(INSTALL_LOG_FILE, "a", encoding="utf-8") as f:
                    f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
        except Exception:
            pass
        try:
            print(msg, flush=True)
        except Exception:
            pass

    # Соответствие import-имени -> имени флага в globals
    FLAG_MAP = {
        "pyaudio": "PYAUDIO_AVAILABLE",
        "cv2":     "CV2_AVAILABLE",
        "PIL":     "PIL_AVAILABLE",
        "vlc":     "VLC_AVAILABLE",
    }

    def _refresh_optional():
        """Перечитывает флаги доступности в globals и обновляет skyos instance."""
        import importlib
        importlib.invalidate_caches()
        updated = []
        failed_import = []
        for import_name, _pip_name in REQUIRED_PACKAGES:
            flag = FLAG_MAP.get(import_name)
            try:
                if import_name in sys.modules:
                    importlib.reload(sys.modules[import_name])
                __import__(import_name)
                if flag:
                    globals()[flag] = True
                updated.append(import_name)
            except Exception as e:
                if flag:
                    globals()[flag] = False
                failed_import.append((import_name, str(e)))
        # Обновляем живой SkyOS instance
        skyos = getattr(parent_window, "_skyos_instance", None)
        if skyos is not None:
            for import_name in updated:
                flag = FLAG_MAP.get(import_name)
                if flag and hasattr(skyos, flag):
                    try:
                        setattr(skyos, flag, True)
                    except Exception:
                        pass
        return updated, failed_import

    _flog("=" * 60)
    _flog(f"start | os={os.name} | py={sys.version.split()[0]} | exe={sys.executable}")
    _flog(f"mirror={MIRROR_URL}")

    missing = []
    for import_name, pip_name in REQUIRED_PACKAGES:
        if os.name != "nt" and pip_name in ("pycaw", "comtypes", "keyboard"):
            _flog(f"SKIP {pip_name} (Windows-only)")
            continue
        try:
            __import__(import_name)
            _flog(f"OK   {pip_name} already installed")
        except ImportError:
            missing.append((import_name, pip_name))
            _flog(f"MISS {pip_name}")

    _flog(f"Missing: {[p for _, p in missing]}")

    if not missing:
        _flog("Nothing to install.")
        return True

    while not has_internet_connection():
        retry = messagebox.askretrycancel(
            "Нет подключения к интернету",
            "Для установки недостающих компонентов системы требуется интернет.\n\n"
            f"Не удаётся подключиться к зеркалу {MIRROR_HOST}.\n"
            "Подключитесь к сети и нажмите «Повтор».",
            parent=parent_window
        )
        if not retry:
            _flog("User cancelled (no network)")
            return False

    install_window = tk.Toplevel(parent_window)
    install_window.title("🔄 Установка зависимостей")
    install_window.geometry("580x500")
    install_window.configure(bg='#f0f0f0')
    install_window.transient(parent_window)
    install_window.grab_set()
    install_window.protocol("WM_DELETE_WINDOW", install_window.destroy)
    install_window.update_idletasks()
    x = parent_window.winfo_rootx() + (parent_window.winfo_width() // 2) - 290
    y = parent_window.winfo_rooty() + (parent_window.winfo_height() // 2) - 250
    install_window.geometry(f"+{x}+{y}")

    status_var = tk.StringVar(value=f"Зеркало: {MIRROR_HOST}")
    progress_var = tk.DoubleVar(value=0)
    ttk.Label(install_window, text="Установка Python-библиотек",
              font=("Arial", 14, "bold")).pack(pady=8)
    ttk.Label(install_window, textvariable=status_var).pack(pady=4)
    progress = ttk.Progressbar(install_window, variable=progress_var, maximum=100)
    progress.pack(fill=tk.X, padx=20, pady=8)
    log_text = scrolledtext.ScrolledText(install_window, height=16, width=70)
    log_text.pack(padx=20, pady=8, fill=tk.BOTH, expand=True)

    def log(msg):
        _flog(msg)
        def _log():
            log_text.insert(tk.END, msg + "\n")
            log_text.see(tk.END)
        install_window.after_idle(_log)

    btn_frame = ttk.Frame(install_window)
    btn_frame.pack(pady=8)
    install_btn = ttk.Button(btn_frame, text="🚀 Начать установку")
    install_btn.pack()

    log(f"📋 Недостающие библиотеки ({len(missing)}):")
    for _, pip_name in missing:
        log(f"   • {pip_name}")
    log(f"🐍 Python: {sys.executable}")
    if INSTALL_LOG_FILE:
        log(f"📁 Лог-файл: {INSTALL_LOG_FILE}")
    log("")

    def install():
        install_btn.config(state=tk.DISABLED)
        status_var.set("Установка...")
        def install_thread():
            total = len(missing)
            failed = []
            installed = []
            for i, (_import_name, pip_name) in enumerate(missing):
                install_window.after_idle(
                    lambda p=pip_name, i=i, t=total:
                    status_var.set(f"[{i+1}/{t}] Установка {p}..."))
                install_window.after_idle(lambda p=i, t=total: progress_var.set((p / t) * 100))
                log(f"📦 [{i+1}/{total}] {pip_name}")
                success = False

                # ── Linux pyaudio: apt для libs + python3-pyaudio, потом pip ──
                if pip_name == "pyaudio" and os.name != "nt":
                    apt_bin = shutil.which("apt-get")
                    sudo_bin = shutil.which("sudo")
                    if apt_bin and sudo_bin:
                        log("   🔧 apt: python3-pyaudio portaudio19-dev python3-dev")
                        try:
                            chk = subprocess.run([sudo_bin, "-n", "true"],
                                                 capture_output=True, timeout=5)
                            if chk.returncode == 0:
                                r = subprocess.run(
                                    [sudo_bin, apt_bin, "install", "-y",
                                     "python3-pyaudio", "portaudio19-dev", "python3-dev"],
                                    capture_output=True, text=True, timeout=600)
                                if r.returncode == 0:
                                    log("   ✅ apt: пакеты установлены")
                                else:
                                    log(f"   ⚠️ apt: {(r.stderr or '')[-200:]}")
                            else:
                                log("   ⚠️ нет sudo без пароля")
                        except Exception as e:
                            log(f"   ⚠️ apt error: {e}")

                    # Проверяем, виден ли pyaudio после apt
                    try:
                        import importlib
                        importlib.invalidate_caches()
                        if 'pyaudio' in sys.modules:
                            importlib.reload(sys.modules['pyaudio'])
                        __import__('pyaudio')
                        log("   ✅ pyaudio доступен после apt")
                        success = True
                    except ImportError:
                        log("   ⚠️ pyaudio не виден текущему Python — пробуем pip")

                # pip install (текущий интерпретатор)
                if not success:
                    pip_cmd = [
                        sys.executable, "-m", "pip", "install", "--no-input",
                        "-i", MIRROR_URL,
                        "--trusted-host", MIRROR_HOST,
                        "--timeout", "120",
                    ]
                    if os.name != "nt":
                        pip_cmd.append("--break-system-packages")
                    pip_cmd.append(pip_name)
                    log(f"   pip install {pip_name} (mirror: {MIRROR_HOST})")
                    try:
                        r = subprocess.run(pip_cmd, capture_output=True,
                                           text=True, timeout=900)
                        if r.returncode == 0:
                            log("   ✅ pip install успешен")
                            success = True
                        else:
                            err = (r.stderr or r.stdout or "")[-500:].strip()
                            log(f"   ❌ pip error: {err}")
                    except subprocess.TimeoutExpired:
                        log("   ⏱️ Таймаут pip (900 с)")
                    except Exception as e:
                        log(f"   ❌ pip exception: {e}")

                # Windows pyaudio fallback — pipwin
                if not success and pip_name == "pyaudio" and os.name == "nt":
                    log("   🔧 Windows fallback: pipwin")
                    try:
                        subprocess.run([sys.executable, "-m", "pip", "install",
                                        "--no-input", "pipwin"],
                                       capture_output=True, timeout=180)
                        r = subprocess.run([sys.executable, "-m", "pipwin", "install",
                                            "pyaudio"],
                                           capture_output=True, text=True, timeout=300)
                        if r.returncode == 0:
                            log("   ✅ pipwin install pyaudio")
                            success = True
                    except Exception as e:
                        log(f"   ⚠️ pipwin: {e}")

                if success:
                    installed.append(pip_name)
                else:
                    failed.append(pip_name)

            # ── Обновляем флаги после установки ──
            log("")
            log("🔄 Перечитываем флаги доступности...")
            updated, failed_imp = _refresh_optional()
            if updated:
                log(f"   ✅ Импортируются: {', '.join(updated)}")
            for imp_name, err in failed_imp:
                if imp_name == "pyaudio":
                    log(f"   ⚠️ pyaudio НЕ импортируется: {err}")
                    log(f"      Текущий Python: {sys.executable}")
                    log(f"      Проверьте: {sys.executable} -c 'import pyaudio'")
                    log(f"      sys.path[:3]: {sys.path[:3]}")

            install_window.after_idle(lambda: progress_var.set(100))
            if failed:
                status_var.set(f"Ошибки: {', '.join(failed)}")
                log("")
                log(f"⚠️ Не удалось установить: {', '.join(failed)}")
                if "pyaudio" in failed:
                    log("")
                    log("💡 Ручная установка pyaudio:")
                    log("   Linux:   sudo apt install python3-pyaudio portaudio19-dev python3-dev")
                    log(f"            {sys.executable} -m pip install --break-system-packages pyaudio")
                    log("   Windows: pip install pipwin && pipwin install pyaudio")
            else:
                status_var.set("✅ Все библиотеки установлены")
                log("")
                log("✅ Готово. Диктофон должен работать.")
            if INSTALL_LOG_FILE:
                log(f"📁 Полный лог: {INSTALL_LOG_FILE}")
            install_window.after_idle(lambda: install_btn.config(
                state=tk.NORMAL, text="Закрыть", command=install_window.destroy))
            install_window.after_idle(lambda: install_window.protocol(
                "WM_DELETE_WINDOW", install_window.destroy))
        threading.Thread(target=install_thread, daemon=True).start()

    install_btn.config(command=install)
    install_window.wait_window()
    return True

# ==================== АВТОМАТИЧЕСКАЯ ЗАГРУЗКА VLC ====================
# ==================== АВТОМАТИЧЕСКАЯ ЗАГРУЗКА VLC ====================
# ==================== АВТОМАТИЧЕСКАЯ ЗАГРУЗКА VLC ====================
# ==================== АВТОМАТИЧЕСКАЯ ЗАГРУЗКА VLC ====================
# Глобальная переменная с путём к VLC
VLC_PATH = None  # Добавьте эту строку, если её нет
# Ссылка на ваш ZIP-архив с VLC (app.zip)
VLC_ZIP_URL = "https://drive.google.com/uc?export=download&id=1mPPewBzCDfHD5qX7UUUwmIJ4rtqPl0Bj"

def is_admin():
    """Проверяет, запущена ли программа от имени администратора."""
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except:
        return False

def get_vlc_path():
    """Возвращает путь к VLC, если он установлен."""
    if os.name != "nt":
        for p in ["/usr/lib/x86_64-linux-gnu", "/usr/lib", "/usr/local/lib"]:
            if os.path.exists(os.path.join(p, "libvlc.so")) or os.path.exists(os.path.join(p, "libvlc.so.5")):
                return p
        return "/usr/lib" if shutil.which("vlc") else None
    # Приоритет: сначала папка SkyOS_User, потом Program Files
    possible_paths = [
        os.path.join(os.environ.get('USERPROFILE', ''), "SkyOS_User", "VLC", "app"),
        os.path.join(os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.getcwd(), "VLC", "app"),
        os.path.join(os.environ.get('LOCALAPPDATA', ''), "Programs", "VLC"),
        "C:\\Program Files\\VideoLAN\\VLC",
        "C:\\Program Files (x86)\\VideoLAN\\VLC",
    ]
    
    for path in possible_paths:
        dll_path = os.path.join(path, "libvlc.dll")
        if os.path.exists(dll_path):
            print(f"✅ VLC найден в: {path}")
            return path
    return None

def download_with_progress(url, destination):
    """Скачивает файл с отображением прогресса в консоли."""
    def report_progress(block_num, block_size, total_size):
        if total_size > 0:
            downloaded = block_num * block_size / (1024 * 1024)
            total = total_size / (1024 * 1024)
            percent = min(100, int(downloaded * 100 / total))
            print(f"\r📥 Скачивание: {percent}% ({downloaded:.1f} МБ из {total:.1f} МБ)", end='')
    
    print("🌐 Начинаем скачивание VLC...")
    urllib.request.urlretrieve(url, destination, report_progress)
    print("\n✅ Скачивание завершено!")

def extract_zip(zip_path, extract_to):
    """Распаковывает ZIP-архив."""
    print(f"📦 Распаковка в {extract_to}...")
    with zipfile.ZipFile(zip_path, 'r') as zip_ref:
        file_list = zip_ref.namelist()
        total_files = len(file_list)
        for i, file in enumerate(file_list):
            zip_ref.extract(file, extract_to)
            if i % 10 == 0:
                print(f"\r📦 Распаковка: {i+1}/{total_files} файлов", end='')
    print("\n✅ Распаковка завершена!")

def fix_zip_structure(extract_dir):
    """Исправляет структуру, если архив содержит лишние вложенные папки."""
    vlc_app_dir = os.path.join(extract_dir, "app")
    
    # Проверяем, правильная ли структура
    if os.path.exists(os.path.join(vlc_app_dir, "libvlc.dll")):
        return vlc_app_dir
    
    # Может быть, архив содержит папку app внутри папки app?
    nested_app = os.path.join(extract_dir, "app", "app")
    if os.path.exists(os.path.join(nested_app, "libvlc.dll")):
        print("🔧 Обнаружена вложенная структура, исправляем...")
        # Переносим всё из внутренней папки app в основную
        for item in os.listdir(nested_app):
            src = os.path.join(nested_app, item)
            dst = os.path.join(vlc_app_dir, item)
            if os.path.exists(dst):
                if os.path.isdir(dst):
                    shutil.rmtree(dst)
                else:
                    os.remove(dst)
            shutil.move(src, dst)
        os.rmdir(nested_app)
        return vlc_app_dir
    
    # Ищем libvlc.dll где-то ещё
    for root, _dirs, files in os.walk(extract_dir):
        if "libvlc.dll" in files:
            return root
    
    return None

def install_vlc(parent_window):
    """Неблокирующая установка VLC."""
    install_window = tk.Toplevel(parent_window)
    install_window.title("🔄 Установка VLC")
    install_window.geometry("500x450")
    install_window.configure(bg='#f0f0f0')
    install_window.transient(parent_window)
    install_window.grab_set()
    install_window.protocol("WM_DELETE_WINDOW", install_window.destroy)

    # центрирование
    install_window.update_idletasks()
    x = parent_window.winfo_rootx() + (parent_window.winfo_width() // 2) - (500 // 2)
    y = parent_window.winfo_rooty() + (parent_window.winfo_height() // 2) - (450 // 2)
    install_window.geometry(f"+{x}+{y}")

    status_var = tk.StringVar(value="Подготовка...")
    progress_var = tk.DoubleVar(value=0)

    ttk.Label(install_window, text="Установка VLC", font=("Arial", 14, "bold")).pack(pady=10)
    ttk.Label(install_window, textvariable=status_var).pack(pady=5)
    progress = ttk.Progressbar(install_window, variable=progress_var, maximum=100)
    progress.pack(fill=tk.X, padx=20, pady=10)
    log_text = scrolledtext.ScrolledText(install_window, height=8, width=60)
    log_text.pack(padx=20, pady=10)

    def log(msg):
        def _log():
            log_text.insert(tk.END, msg + "\n")
            log_text.see(tk.END)
        install_window.after_idle(_log)

    target_dir = os.path.join(os.environ.get('USERPROFILE', ''), "SkyOS_User", "VLC")
    os.makedirs(target_dir, exist_ok=True)

    def start_installation():
        download_btn.config(state=tk.DISABLED)
        status_var.set("Установка...")
        threading.Thread(target=install_thread, daemon=True).start()

    def install_thread():
        temp_zip = os.path.join(tempfile.gettempdir(), "vlc_install.zip")
        try:
            # Скачивание (с прогрессом)
            log("🌐 Начинаем скачивание VLC...")
            def report_progress(block_num, block_size, total_size):
                if total_size > 0:
                    percent = min(100, int(block_num * block_size * 100 / total_size))
                    install_window.after_idle(lambda p=percent: progress_var.set(p))
                    install_window.after_idle(lambda p=percent: status_var.set(f"Скачивание: {p}%"))
            urllib.request.urlretrieve(VLC_ZIP_URL, temp_zip, report_progress)
            log("✅ Скачивание завершено!")

            # Распаковка
            log("📦 Распаковка...")
            status_var.set("Распаковка...")
            with zipfile.ZipFile(temp_zip, 'r') as zip_ref:
                files = zip_ref.namelist()
                total = len(files)
                for i, file in enumerate(files):
                    zip_ref.extract(file, target_dir)
                    if i % 10 == 0:
                        percent = int(i * 100 / total)
                        install_window.after_idle(lambda p=percent: progress_var.set(p))
            log("✅ Распаковка завершена!")

            # Исправление структуры
            vlc_final = fix_zip_structure(target_dir)
            if vlc_final and os.path.exists(os.path.join(vlc_final, "libvlc.dll")):
                os.environ['PATH'] = vlc_final + os.pathsep + os.environ.get('PATH', '')
                plugins = os.path.join(vlc_final, "plugins")
                if os.path.exists(plugins):
                    os.environ['VLC_PLUGIN_PATH'] = plugins
                global VLC_PATH
                VLC_PATH = vlc_final
                log(f"✅ VLC установлен в: {vlc_final}")
                install_window.after_idle(lambda: status_var.set("Установка завершена!"))
                install_window.after_idle(lambda: messagebox.showinfo("Успех", "VLC установлен. Медиаплеер готов."))
                install_window.after(1500, install_window.destroy)
            else:
                log("❌ Ошибка: libvlc.dll не найден после распаковки")
                status_var.set("Ошибка установки")
        except Exception as e:
            log(f"❌ Ошибка: {str(e)}")
            status_var.set("Ошибка")
        finally:
            try:
                os.remove(temp_zip)
            except:
                pass
            install_window.after_idle(lambda: download_btn.config(state=tk.NORMAL))

    btn_frame = ttk.Frame(install_window)
    btn_frame.pack(pady=10)
    download_btn = ttk.Button(btn_frame, text="🚀 Установить VLC", command=start_installation)
    download_btn.pack()

    cancel_btn = ttk.Button(btn_frame, text="Отмена", command=install_window.destroy)
    cancel_btn.pack(side=tk.LEFT, padx=5)
    install_window.wait_window()
    return globals().get('VLC_PATH', None)

def check_and_install_vlc(parent_window):
    """Проверяет наличие VLC и запускает установку."""
    vlc_path = get_vlc_path()
    if vlc_path:
        return vlc_path
    return install_vlc(parent_window)

# ВАЖНО: Эта функция вызывается при старте ОС
def setup_vlc_on_startup(parent=None):
    """Вызывается при запуске SkyOS."""
    global VLC_PATH
    vlc_path = check_and_install_vlc(parent)
    if vlc_path:
        VLC_PATH = vlc_path
        print(f"✅ VLC готов к работе: {VLC_PATH}")
    else:
        print("⚠️ VLC не установлен. Медиаплеер будет недоступен.")
    return VLC_PATH

# Глобальная переменная с путём к VLC

# ==================== Звуки ====================
def play_sound(sound_type):
    if os.name == 'nt':
        import winsound
        if sound_type == "startup":
            winsound.MessageBeep(winsound.MB_OK)
        elif sound_type == "error":
            winsound.MessageBeep(winsound.MB_ICONHAND)
        elif sound_type == "success":
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        elif sound_type == "shutdown":
            winsound.MessageBeep(winsound.MB_ICONQUESTION)
    else:
        snd_map = {
            "startup": "/usr/share/sounds/freedesktop/stereo/service-login.oga",
            "success": "/usr/share/sounds/freedesktop/stereo/complete.oga",
            "error": "/usr/share/sounds/freedesktop/stereo/dialog-error.oga",
            "shutdown": "/usr/share/sounds/freedesktop/stereo/service-logout.oga",
        }
        f = snd_map.get(sound_type)
        if f and os.path.exists(f):
            os.system(f"paplay '{f}' >/dev/null 2>&1 &")

# ==================== Хэш пароля ====================
def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

# ==================== Опциональные библиотеки ====================
try:
    from PIL import Image, ImageTk, ImageDraw, ImageGrab, ImageOps
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

try:
    import cv2
    CV2_AVAILABLE = True
except ImportError:
    CV2_AVAILABLE = False

try:
    import pyaudio
    import wave
    PYAUDIO_AVAILABLE = True
except ImportError:
    PYAUDIO_AVAILABLE = False


# ==================== SkyLauncher ====================
SKYLAUNCHER_VERSION = "0.1.1"
SKYLAUNCHER_PACKAGE = f"skylauncher_{SKYLAUNCHER_VERSION}_amd64.deb"
SKYLAUNCHER_URL = (
    "https://github.com/vorobjewsen30-max/SkyLauncher/releases/download/"
    f"v{SKYLAUNCHER_VERSION}/{SKYLAUNCHER_PACKAGE}"
)
SKYLAUNCHER_SHA256 = "a44a744317806ab437b628e166a88e8185b2ab4f0af4fe58f829a095a1e936e6"


def install_skylauncher(apps_dir, package=None):
    """Проверяет пакет до распаковки. Готовая версия доступна и без сети."""
    base = Path(apps_dir) / "SkyLauncher"
    target = base / SKYLAUNCHER_VERSION
    ui = Path("usr/lib/skylauncher/ui.py")
    required = (ui, ui.with_name("skylauncher.py"), ui.with_name("panel.png"))
    if all((target / name).is_file() for name in required):
        return target / ui
    if not shutil.which("dpkg-deb"):
        raise RuntimeError("Для распаковки SkyLauncher нужен dpkg-deb из пакета dpkg.")
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".install-", dir=base) as tmp:
        stage = Path(tmp)
        deb = stage / SKYLAUNCHER_PACKAGE
        source = Path(package) if package else Path(__file__).resolve().with_name(SKYLAUNCHER_PACKAGE)
        if source.is_file():
            data = source.read_bytes()
        else:
            request = urllib.request.Request(SKYLAUNCHER_URL, headers={"User-Agent": "SkyOS"})
            with urllib.request.urlopen(request, timeout=15) as response:
                data = response.read(1024 * 1024 + 1)
        if hashlib.sha256(data).hexdigest() != SKYLAUNCHER_SHA256:
            raise ValueError("Контрольная сумма SkyLauncher не совпала. Проверьте файл или повторите загрузку.")
        deb.write_bytes(data)
        extracted = stage / "app"
        result = subprocess.run(["dpkg-deb", "-x", str(deb), str(extracted)],
                                capture_output=True, text=True, timeout=20)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "Ошибка распаковки пакета SkyLauncher.")
        if not all((extracted / name).is_file() for name in required):
            raise ValueError("В пакете не хватает файлов SkyLauncher.")
        if target.exists():
            target.rename(base / f"incomplete-{time.time_ns()}")
        extracted.rename(target)
    return target / ui


# ==================== Главный класс ОС ====================
class SkyOS:
    def __init__(self):
        # Основные атрибуты (без создания окна)
        self.root = None
        self.APP_NAME = "SkyOS"
        self.DEVELOPER = "SkyTechnology"
        self.VERSION = "1.0.3.0"
        self.assets = Path(__file__).resolve().parent / "skyos-assets"
        self.icon_cache = {}
        self.animations_enabled = True
        self.show_stats = True
        self.HOME_DIR = str(Path.home())
        self.SKYOS_ROOT = os.path.join(self.HOME_DIR, "SkyOS_User")

        # Общие папки (не зависящие от пользователя)
        self.SETTINGS_FILE = os.path.join(self.SKYOS_ROOT, "settings.json")
        self.USERS_FILE = os.path.join(self.SKYOS_ROOT, "users.json")
        self.EXCLUSIONS_FILE = os.path.join(self.SKYOS_ROOT, "antivirus_exclusions.json")
        self.WALLPAPER_DIR = os.path.join(self.SKYOS_ROOT, "Wallpapers")
        self.APPS_DIR = os.path.join(self.SKYOS_ROOT, "Applications")
        self.SANDBOX_DIR = os.path.join(self.SKYOS_ROOT, "Sandbox")
        self.VPN_DIR = os.path.join(self.SKYOS_ROOT, "VPN_Configs")
        self.shortcut_manager = ShortcutManager(self)
        self.download_manager_signal = os.path.join(self.SKYOS_ROOT, ".download_manager_signal")

        # Пользовательские папки будут определены после входа
        self.USER_ROOT = None
        self.DOCUMENTS_DIR = None
        self.DOWNLOADS_DIR = None
        self.MUSIC_DIR = None
        self.PICTURES_DIR = None
        self.VIDEOS_DIR = None
        self.DESKTOP_DIR = None
        self.TRASH_DIR = None

        # Список общих папок для инициализации
        self.COMMON_DIRS = [
            self.WALLPAPER_DIR,
            self.APPS_DIR,
            self.SANDBOX_DIR,
            self.VPN_DIR,
            os.path.join(self.VPN_DIR, "OpenVPN")
        ]

        # Темы
        self.DARK_THEME = {
            "bg": "#111d2b",
            "fg": "#edf4ff",
            "button_bg": "#1b2c40",
            "button_fg": "#edf4ff",
            "taskbar_bg": "#0d1724",
            "taskbar_fg": "#edf4ff",
            "desktop_bg": "#0c2036",
            "select_bg": "#304963",
            "select_fg": "#ffffff",
            "entry_bg": "#1a2a3e",
            "entry_fg": "#ffffff",
            "tree_bg": "#111d2b",
            "tree_fg": "#e1e9f4"
        }
        self.LIGHT_THEME = {
            "bg": "#f0f0f0",
            "fg": "#000000",
            "button_bg": "#e0e0e0",
            "button_fg": "#000000",
            "taskbar_bg": "#d0d0d0",
            "taskbar_fg": "#000000",
            "desktop_bg": "#c0c0c0",
            "select_bg": "#b0b0b0",
            "select_fg": "#000000",
            "entry_bg": "#ffffff",
            "entry_fg": "#000000",
            "tree_bg": "#f0f0f0",
            "tree_fg": "#000000"
        }
        self.COLORS = self.DARK_THEME.copy()
        self.CURRENT_THEME = "dark"

        # Состояния
        self.logged_in = False
        self.current_user = None
        self.computer_name = "SkyOS-PC"
        self.start_menu_visible = False
        self.open_windows = []
        self.desktop_icons = []
        self.clipboard = None
        self.wallpaper_image = None
        self.wallpaper_label = None
        self.drag_data = {"x": 0, "y": 0, "item": None}
        self.resize_timer = None
        self.desktop_icon_positions = {}
        self.autostart_apps = []
        self.DEFAULT_WALLPAPER = None
        self.browser_instance = None
        self._setting_wallpaper = False
        self.memory_reserve = 512
        self.child_processes = []
        self.exe_processes = {}
        self.callbacks = queue.SimpleQueue()
        self.skylauncher_busy = False
        self.skylauncher_process = None

        # Флаги доступности библиотек
        self.PIL_AVAILABLE = PIL_AVAILABLE
        self.CV2_AVAILABLE = CV2_AVAILABLE
        self.PYAUDIO_AVAILABLE = PYAUDIO_AVAILABLE
        self.VLC_PATH = get_vlc_path()

        # Загрузка исключений антивируса
        self.load_exclusions()

        # Инициализация файловой системы (только общие папки)
        self.init_filesystem()
        # Миграция старых папок больше не нужна, так как новая структура
        # self.migrate_old_folders()   # можно удалить или закомментировать
        self.load_settings()
        self.load_users()

        # Менеджеры
        self.file_association_manager = FileAssociationManager(self)
        self.window_manager = WindowManager(self)

        if not self.users:
            self.create_first_user()
        else:
            self.show_login_screen()

    # ----- Методы для работы с пользователями и входом -----
    def load_exclusions(self):
        if os.path.exists(self.EXCLUSIONS_FILE):
            try:
                with open(self.EXCLUSIONS_FILE, "r", encoding="utf-8") as f:
                    self.exclusions = set(json.load(f))
            except:
                self.exclusions = set()
        else:
            self.exclusions = set()

    def save_exclusions(self):
        with open(self.EXCLUSIONS_FILE, "w", encoding="utf-8") as f:
            json.dump(list(self.exclusions), f, indent=4)

    def init_filesystem(self):
        if os.path.islink(self.SKYOS_ROOT) and not os.path.exists(self.SKYOS_ROOT):
            messagebox.showerror("SkyOS", "Подключите диск с пользовательскими данными и запустите SkyOS снова.")
            raise SystemExit(1)
        for d in self.COMMON_DIRS:
            os.makedirs(d, exist_ok=True)

        readme = os.path.join(self.SKYOS_ROOT, "README.txt")
        if not os.path.exists(readme):
            with open(readme, "w", encoding="utf-8") as f:
                f.write("Добро пожаловать в SkyOS!\nЭто ваша виртуальная файловая система.\n")

        example_txt = os.path.join(self.SKYOS_ROOT, "example.txt")
        if not os.path.exists(example_txt):
            with open(example_txt, "w", encoding="utf-8") as f:
                f.write("This is an example text file.")


    def _check_download_manager_signal(self):
        if os.path.exists(self.download_manager_signal):
            try:
                os.remove(self.download_manager_signal)
                self.open_download_manager()
            except Exception as e:
                print(f"Ошибка при обработке сигнала: {e}")
        self.root.after(1000, self._check_download_manager_signal)

    def load_settings(self):
        if os.path.exists(self.SETTINGS_FILE):
            try:
                with open(self.SETTINGS_FILE, "r", encoding="utf-8") as f:
                    s = json.load(f)
                self.CURRENT_THEME = s.get("theme", "dark")
                if self.CURRENT_THEME == "light":
                    self.COLORS.update(self.LIGHT_THEME)
                else:
                    self.COLORS.update(self.DARK_THEME)
                saved = s.get("colors", {})
                if saved.get("bg") != "#2d2d2d":
                    self.COLORS.update(saved)
                self.animations_enabled = s.get("animations", True)
                self.show_stats = s.get("show_stats", True)
                self.DEFAULT_WALLPAPER = s.get("wallpaper")
                self.computer_name = s.get("computer_name", "SkyOS-PC")
                self.desktop_icon_positions = s.get("desktop_icons", {})
                self.autostart_apps = s.get("autostart", [])
            except:
                pass

    def save_settings(self):
        settings = {
            "theme": self.CURRENT_THEME,
            "colors": self.COLORS,
            "wallpaper": self.DEFAULT_WALLPAPER,
            "computer_name": self.computer_name,
            "desktop_icons": self.desktop_icon_positions,
            "animations": self.animations_enabled,
            "show_stats": self.show_stats,
            "autostart": self.autostart_apps
        }
        with open(self.SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=4)

    def load_users(self):
        if os.path.exists(self.USERS_FILE):
            try:
                with open(self.USERS_FILE, "r", encoding="utf-8") as f:
                    self.users = json.load(f)
            except:
                self.users = {}
        else:
            self.users = {}

    def setup_user_dirs(self):
        """Настраивает пользовательские папки после входа."""
        self.USER_ROOT = os.path.join(self.SKYOS_ROOT, "Users", self.current_user)
        self.DOCUMENTS_DIR = os.path.join(self.USER_ROOT, "Documents")
        self.DOWNLOADS_DIR = os.path.join(self.USER_ROOT, "Downloads")
        self.MUSIC_DIR = os.path.join(self.USER_ROOT, "Music")
        self.PICTURES_DIR = os.path.join(self.USER_ROOT, "Pictures")
        self.VIDEOS_DIR = os.path.join(self.USER_ROOT, "Videos")
        self.DESKTOP_DIR = os.path.join(self.USER_ROOT, "Desktop")
        self.TRASH_DIR = os.path.join(self.USER_ROOT, "Trash")
        
        # Создаём папки пользователя
        for d in [self.DOCUMENTS_DIR, self.DOWNLOADS_DIR, self.MUSIC_DIR,
                self.PICTURES_DIR, self.VIDEOS_DIR, self.DESKTOP_DIR, self.TRASH_DIR]:
            os.makedirs(d, exist_ok=True)
        
        print(f"✅ Папки пользователя {self.current_user} созданы/проверены")

    def save_users(self):
        with open(self.USERS_FILE, "w", encoding="utf-8") as f:
            json.dump(self.users, f, indent=4)

    def create_first_user(self):
        """Создаёт первого пользователя при первом запуске."""
        play_sound("startup")
        dialog = tk.Tk()
        dialog.title("Первый запуск")
        dialog.geometry("300x220")
        dialog.resizable(False, False)
        dialog.configure(bg=self.COLORS["bg"])
        dialog.lift()
        dialog.attributes("-topmost", True)

        tk.Label(dialog, text="Создание первого пользователя", bg=self.COLORS["bg"], fg=self.COLORS["fg"]).pack(pady=10)
        tk.Label(dialog, text="Имя пользователя:", bg=self.COLORS["bg"], fg=self.COLORS["fg"]).pack()
        entry_username = tk.Entry(dialog, bg=self.COLORS["entry_bg"], fg=self.COLORS["fg"])
        entry_username.pack(pady=5)
        tk.Label(dialog, text="Пароль:", bg=self.COLORS["bg"], fg=self.COLORS["fg"]).pack()
        entry_password = tk.Entry(dialog, show="*", bg=self.COLORS["entry_bg"], fg=self.COLORS["fg"])
        entry_password.pack(pady=5)

        def create():
            username = entry_username.get().strip()
            password = entry_password.get().strip()
            if not username or Path(username).name != username or username in (".", ".."):
                play_sound("error")
                messagebox.showerror("Ошибка", "Недопустимое имя пользователя", parent=dialog)
                return
            if username in self.users:
                play_sound("error")
                messagebox.showerror("Ошибка", "Пользователь уже существует", parent=dialog)
                return
            self.users[username] = hash_password(password)
            self.save_users()
            self.current_user = username
            self.logged_in = True
            self.setup_user_dirs()
            dialog.destroy()
            self.start_desktop()

        tk.Button(dialog, text="Создать", command=create, bg=self.COLORS["button_bg"], fg=self.COLORS["button_fg"]).pack(pady=10)
        dialog.protocol("WM_DELETE_WINDOW", sys.exit)
        dialog.mainloop()

    def show_login_screen(self):
        play_sound("startup")
        self.root = tk.Tk()
        self.root.title(f"{self.APP_NAME} {self.VERSION} - Вход")
        self.root.geometry("400x300")
        self.root.configure(bg=self.COLORS["bg"])
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.protocol("WM_DELETE_WINDOW", sys.exit)
        tk.Label(self.root, text=f"{self.APP_NAME} {self.VERSION}", font=("Arial", 16), bg=self.COLORS["bg"], fg=self.COLORS["fg"]).pack(pady=20)
        tk.Label(self.root, text="Имя пользователя:", bg=self.COLORS["bg"], fg=self.COLORS["fg"]).pack()
        self.login_username = tk.Entry(self.root, bg=self.COLORS["entry_bg"], fg=self.COLORS["fg"])
        self.login_username.pack(pady=5)
        tk.Label(self.root, text="Пароль:", bg=self.COLORS["bg"], fg=self.COLORS["fg"]).pack()
        self.login_password = tk.Entry(self.root, show="*", bg=self.COLORS["entry_bg"], fg=self.COLORS["fg"])
        self.login_password.pack(pady=5)
        self.login_password.bind("<Return>", lambda e: self.do_login())
        frm = tk.Frame(self.root, bg=self.COLORS["bg"])
        frm.pack(pady=20)
        tk.Button(frm, text="Войти", command=self.do_login, bg=self.COLORS["button_bg"], fg=self.COLORS["button_fg"]).pack(side=tk.LEFT, padx=5)
        tk.Button(frm, text="Создать нового", command=self.create_new_user_from_login, bg=self.COLORS["button_bg"], fg=self.COLORS["button_fg"]).pack(side=tk.LEFT, padx=5)
        self.root.mainloop()

    def do_login(self):
        u = self.login_username.get().strip()
        p = self.login_password.get().strip()
        if u in self.users and self.users[u] == hash_password(p):
            self.current_user = u
            self.logged_in = True
            self.setup_user_dirs()
            self.root.destroy()
            self.root = None  # <-- добавить
            self.start_desktop()
        else:
            play_sound("error")
            messagebox.showerror("Ошибка", "Неверное имя пользователя или пароль")

    def create_new_user_from_login(self):
        """Вызывается при нажатии 'Создать нового' на экране входа."""
        self.root.destroy()
        self.root = None
        self.show_create_user_dialog()

    def show_create_user_dialog(self):
        """Открывает диалог создания нового пользователя (не первого)."""
        dialog = tk.Tk()
        dialog.title("Создание нового пользователя")
        dialog.geometry("300x220")
        dialog.resizable(False, False)
        dialog.configure(bg=self.COLORS["bg"])
        dialog.lift()
        dialog.attributes("-topmost", True)

        tk.Label(dialog, text="Имя пользователя:", bg=self.COLORS["bg"], fg=self.COLORS["fg"]).pack(pady=5)
        entry_username = tk.Entry(dialog, bg=self.COLORS["entry_bg"], fg=self.COLORS["fg"])
        entry_username.pack(pady=5)

        tk.Label(dialog, text="Пароль:", bg=self.COLORS["bg"], fg=self.COLORS["fg"]).pack(pady=5)
        entry_password = tk.Entry(dialog, show="*", bg=self.COLORS["entry_bg"], fg=self.COLORS["fg"])
        entry_password.pack(pady=5)

        def create():
            username = entry_username.get().strip()
            password = entry_password.get().strip()
            if not username or Path(username).name != username or username in (".", ".."):
                play_sound("error")
                messagebox.showerror("Ошибка", "Недопустимое имя пользователя", parent=dialog)
                return
            if username in self.users:
                play_sound("error")
                messagebox.showerror("Ошибка", "Пользователь с таким именем уже существует", parent=dialog)
                return
            self.users[username] = hash_password(password)
            self.save_users()
            play_sound("success")
            messagebox.showinfo("Успех", f"Пользователь {username} создан", parent=dialog)
            dialog.destroy()
            # После создания возвращаемся на экран входа
            self.show_login_screen()

        tk.Button(dialog, text="Создать", command=create, bg=self.COLORS["button_bg"], fg=self.COLORS["button_fg"]).pack(pady=10)
        tk.Button(dialog, text="Отмена", command=lambda: [dialog.destroy(), self.show_login_screen()], bg=self.COLORS["button_bg"], fg=self.COLORS["button_fg"]).pack()
        dialog.protocol("WM_DELETE_WINDOW", lambda: [dialog.destroy(), self.show_login_screen()])
        dialog.mainloop()

    def start_desktop(self):
        play_sound("success")
        self.root = tk.Tk()
        self.root._skyos_instance = self
        self.root.title(f"{self.APP_NAME} {self.VERSION} - {self.computer_name} - Пользователь: {self.current_user}")
        if os.environ.get("SKYOS_ISO") == "1":
            self.root.update_idletasks()
            try:
                self.root.attributes("-zoomed", True)
            except tk.TclError:
                self.root.attributes("-fullscreen", True)
        else:
            self.root.geometry("1024x768")
        self.root.configure(bg=self.COLORS["desktop_bg"])
        self.root.protocol("WM_DELETE_WINDOW", self.shutdown)
        self.root.bind("<Configure>", self.on_root_resize)
        
        self.root.after(1000, self._check_download_manager_signal)
        self.root.after(50, self._dispatch_callbacks)
        
        # Создаём рабочий стол и панель задач
        self.create_desktop()
        self.create_taskbar()
        self.update_clock()
        
        self.root.update_idletasks()
        if self.resize_timer:
            self.root.after_cancel(self.resize_timer)
        self.delayed_resize()
        self.set_wallpaper(self.DEFAULT_WALLPAPER)

        # Установка пакетов в главном потоке и запуск автозагрузки
        if os.name == "nt":
            self.root.after(500, lambda: check_and_install_packages(self.root))
        self.root.after(1500, self.run_autostart_apps)
        self.create_hud_widget()
        self.load_sticky_notes()
        
        # ========== Горячие клавиши ==========
        # Ctrl+...
        self.root.bind_all("<Control-c>", self.hotkey_copy)
        self.root.bind_all("<Control-x>", self.hotkey_cut)
        self.root.bind_all("<Control-v>", self.hotkey_paste)
        self.root.bind_all("<Control-a>", self.hotkey_select_all)
        self.root.bind_all("<Control-z>", self.hotkey_undo)
        self.root.bind_all("<Control-y>", self.hotkey_redo)
        self.root.bind_all("<Control-s>", self.hotkey_save)
        self.root.bind_all("<Control-o>", self.hotkey_open)
        self.root.bind_all("<Control-n>", self.hotkey_new)
        self.root.bind_all("<Control-p>", self.hotkey_print)
        self.root.bind_all("<Control-f>", self.hotkey_find)
        self.root.bind_all("<Control-h>", self.hotkey_replace)
        self.root.bind_all("<Control-g>", self.hotkey_goto_line)
        
        # Ctrl+Shift+...
        self.root.bind_all("<Control-Shift-N>", self.hotkey_new_folder)
        self.root.bind_all("<Control-Shift-F>", self.hotkey_new_file)
        
        # Alt+...
        self.root.bind_all("<Alt-F4>", self.hotkey_close_window)
        self.root.bind_all("<Control-w>", self.hotkey_close_tab)
        self.root.bind_all("<Alt-Tab>", self.hotkey_switch_window)
        self.root.bind_all("<Control-Alt-Delete>", self.hotkey_open_task_manager)
        
        # Alt+стрелки
        self.root.bind_all("<Alt-Left>", self.hotkey_go_back)
        self.root.bind_all("<Alt-Right>", self.hotkey_go_forward)
        self.root.bind_all("<Alt-Up>", self.hotkey_go_up)
        self.root.bind_all("<Alt-Home>", self.hotkey_go_home)
        
        # Функциональные клавиши (только необходимые)
        self.root.bind_all("<F11>", self.window_manager.toggle_fullscreen)
        self.root.bind_all("<Control-space>", lambda e: self.open_spotlight())  # Полноэкранный режим
        
        # Win-комбинации УДАЛЕНЫ – они вызывали проблемы
        
        # Откладываем проверку VLC

        self.root.mainloop()

    # ==================== Горячие клавиши ====================

    def hotkey_copy(self, event=None):
        """Копирует выделенный элемент в буфер обмена (Ctrl+C)."""
        focused = self.root.focus_get()
        if isinstance(focused, (tk.Entry, ttk.Entry, tk.Text)):
            focused.event_generate("<<Copy>>")
            return "break"
        self.hotkey_copy_selected_files()

    def hotkey_cut(self, event=None):
        """Вырезает выделенный элемент (Ctrl+X)."""
        focused = self.root.focus_get()
        if isinstance(focused, (tk.Entry, ttk.Entry, tk.Text)):
            focused.event_generate("<<Cut>>")
            return "break"
        self.hotkey_cut_selected_files()

    def hotkey_paste(self, event=None):
        """Вставляет элемент из буфера обмена (Ctrl+V)."""
        focused = self.root.focus_get()
        if isinstance(focused, (tk.Entry, ttk.Entry, tk.Text)):
            focused.event_generate("<<Paste>>")
            return "break"
        if isinstance(focused, ttk.Treeview) and hasattr(focused.winfo_toplevel(), "skyos_app"):
            app = focused.winfo_toplevel().skyos_app
            if isinstance(app, FileManagerApp):
                app.paste_files()
                return "break"
        self.hotkey_paste_files()

    def hotkey_select_all(self, event=None):
        """Выделяет всё (Ctrl+A)."""
        focused = self.root.focus_get()
        if isinstance(focused, (tk.Entry, ttk.Entry)):
            focused.selection_range(0, tk.END)
            return "break"
        if isinstance(focused, tk.Text):
            focused.tag_add(tk.SEL, "1.0", "end-1c")
            return "break"

        elif isinstance(focused, tk.Listbox):
            focused.selection_set(0, tk.END)
        elif isinstance(focused, ttk.Treeview):
            for item in focused.get_children():
                focused.selection_add(item)

    def hotkey_undo(self, event=None):
        """Отменяет последнее действие (Ctrl+Z)."""
        focused = self.root.focus_get()
        if isinstance(focused, tk.Text):
            try:
                focused.edit_undo()
            except:
                pass

    def hotkey_redo(self, event=None):
        """Повторяет отменённое действие (Ctrl+Y)."""
        focused = self.root.focus_get()
        if isinstance(focused, tk.Text):
            try:
                focused.edit_redo()
            except:
                pass

    def hotkey_save(self, event=None):
        """Сохраняет текущий файл (Ctrl+S)."""
        focused = self.root.focus_get()
        if focused:
            app = getattr(focused.winfo_toplevel(), "skyos_app", None)
            if hasattr(app, "save_file"):
                app.save_file()
                return "break"

    def hotkey_open(self, event=None):
        """Открывает файл (Ctrl+O)."""
        self.open_file_manager()

    def hotkey_new(self, event=None):
        """Создаёт новый файл (Ctrl+N)."""
        self.create_file_on_desktop()

    def hotkey_print(self, event=None):
        """Печатает текущий документ (Ctrl+P)."""
        messagebox.showinfo("Печать", "Функция печати будет доступна в следующей версии")

    def hotkey_find(self, event=None):
        """Открывает поиск (Ctrl+F)."""
        focused = self.root.focus_get()
        if isinstance(focused, tk.Text) and focused.winfo_toplevel() != self.root:
            term = simpledialog.askstring("Поиск", "Найти:", parent=focused.winfo_toplevel())
            if term:
                start = focused.search(term, "insert", stopindex="end") or focused.search(term, "1.0", stopindex="end")
                if start:
                    end = f"{start}+{len(term)}c"
                    focused.tag_remove("sel", "1.0", "end")
                    focused.tag_add("sel", start, end)
                    focused.mark_set("insert", end)
                    focused.see(start)
        else:
            self.open_file_search()

    def hotkey_replace(self, event=None):
        """Открывает замену текста (Ctrl+H)."""
        messagebox.showinfo("Замена", "Функция замены будет доступна в следующей версии")

    def hotkey_goto_line(self, event=None):
        """Переходит к указанной строке (Ctrl+G)."""
        messagebox.showinfo("Переход", "Функция перехода к строке будет доступна в следующей версии")

    def hotkey_new_folder(self, event=None):
        """Создаёт новую папку на рабочем столе (Ctrl+Shift+N)."""
        self.create_folder_on_desktop()

    def hotkey_new_file(self, event=None):
        """Создаёт новый файл на рабочем столе (Ctrl+Shift+F)."""
        self.create_file_on_desktop()

    def hotkey_close_window(self, event=None):
        """Закрывает активное окно (Alt+F4)."""
        focused = self.root.focus_get()
        while focused:
            if isinstance(focused, tk.Toplevel):
                app = getattr(focused, "skyos_app", None)
                (app.close if app else focused.destroy)()
                return "break"

            focused = getattr(focused, "master", None)
        self.shutdown()

    def hotkey_close_tab(self, event=None):
        """Закрывает текущую вкладку (Ctrl+W)."""
        focused = self.root.focus_get()
        if focused:
            app = getattr(focused.winfo_toplevel(), "skyos_app", None)
            if app:
                app.close()
                return "break"

    def hotkey_switch_window(self, event=None):
        """Переключается между окнами (Alt+Tab)."""
        if not self.open_windows:
            return
        self._window_switch_index = (getattr(self, "_window_switch_index", -1) + 1) % len(self.open_windows)
        win, _ = self.open_windows[self._window_switch_index]
        self.raise_window(win)

    def hotkey_open_task_manager(self, event=None):
        """Открывает диспетчер задач (Ctrl+Alt+Del)."""
        self.open_task_manager()

    def hotkey_open_help(self, event=None):
        """Открывает справку (F1)."""
        messagebox.showinfo("Справка", 
            "SkyOS Help\n\n"
            "Горячие клавиши:\n"
            "Ctrl+C - Копировать\n"
            "Ctrl+X - Вырезать\n"
            "Ctrl+V - Вставить\n"
            "Ctrl+A - Выделить всё\n"
            "Ctrl+Z - Отменить\n"
            "Ctrl+Y - Повторить\n"
            "Ctrl+S - Сохранить\n"
            "Ctrl+O - Открыть\n"
            "Ctrl+N - Создать\n"
            "Ctrl+F - Поиск\n"
            "F1 - Эта справка\n"
            "F2 - Переименовать\n"
            "F3 - Поиск файлов\n"
            "F5 - Обновить\n"
            "F11 - Полный экран\n"
            "Alt+F4 - Закрыть окно\n"
            "Win+E - Файловый менеджер\n"
            "Win+D - Показать рабочий стол\n"
            "Win+R - Выполнить\n"
            "Win+L - Блокировка\n"
            "Win+PrtSc - Скриншот всего экрана\n"
            "Alt+PrtSc - Скриншот активного окна"
        )

    def hotkey_rename(self, event=None):
        """Переименовывает выделенный элемент (F2)."""
        for icon in self.desktop_icons:
            if icon.selected:
                self.rename_desktop_item(icon)
                return
        focused = self.root.focus_get()
        if isinstance(focused, ttk.Treeview):
            selected = focused.selection()
            if selected and hasattr(focused.winfo_toplevel().skyos_app, 'rename_file'):
                focused.winfo_toplevel().skyos_app.rename_file()

    def hotkey_search(self, event=None):
        """Открывает поиск файлов (F3)."""
        self.open_file_search()

    def hotkey_refresh(self, event=None):
        """Обновляет текущее представление (F5)."""
        focused = self.root.focus_get()
        if isinstance(focused, ttk.Treeview) and hasattr(focused.winfo_toplevel().skyos_app, 'refresh_list'):
            focused.winfo_toplevel().skyos_app.refresh_list()
        else:
            self.refresh_desktop_icons()

    def hotkey_go_back(self, event=None):
        """Переходит назад (Alt+←)."""
        focused = self.root.focus_get()
        if isinstance(focused, ttk.Treeview) and hasattr(focused.winfo_toplevel().skyos_app, 'go_back'):
            focused.winfo_toplevel().skyos_app.go_back()

    def hotkey_go_forward(self, event=None):
        """Переходит вперёд (Alt+→)."""
        focused = self.root.focus_get()
        if isinstance(focused, ttk.Treeview) and hasattr(focused.winfo_toplevel().skyos_app, 'go_forward'):
            focused.winfo_toplevel().skyos_app.go_forward()

    def hotkey_go_up(self, event=None):
        """Переходит на уровень выше (Alt+↑)."""
        focused = self.root.focus_get()
        if isinstance(focused, ttk.Treeview) and hasattr(focused.winfo_toplevel().skyos_app, 'go_up'):
            focused.winfo_toplevel().skyos_app.go_up()

    def hotkey_go_home(self, event=None):
        """Переходит в домашнюю директорию (Alt+Home)."""
        focused = self.root.focus_get()
        if isinstance(focused, ttk.Treeview) and hasattr(focused.winfo_toplevel().skyos_app, 'go_home'):
            focused.winfo_toplevel().skyos_app.go_home()

    def hotkey_copy_selected_files(self):
        """Копирует выделенные файлы."""
        for icon in self.desktop_icons:
            if icon.selected and not icon.is_system:
                self.clipboard = (icon.full_path, "copy")
                messagebox.showinfo("Копирование", f"Файл скопирован: {os.path.basename(icon.full_path)}")
                return
        focused = self.root.focus_get()
        if isinstance(focused, ttk.Treeview) and hasattr(focused.winfo_toplevel().skyos_app, 'copy_files'):
            focused.winfo_toplevel().skyos_app.copy_files()

    def hotkey_cut_selected_files(self):
        """Вырезает выделенные файлы."""
        for icon in self.desktop_icons:
            if icon.selected and not icon.is_system:
                self.clipboard = (icon.full_path, "cut")
                messagebox.showinfo("Вырезание", f"Файл вырезан: {os.path.basename(icon.full_path)}")
                return
        focused = self.root.focus_get()
        if isinstance(focused, ttk.Treeview) and hasattr(focused.winfo_toplevel().skyos_app, 'cut_files'):
            focused.winfo_toplevel().skyos_app.cut_files()

    def hotkey_paste_files(self):
        """Вставляет файлы из буфера обмена."""
        if self.clipboard:
            self.paste_files()

    def hotkey_save_as_dialog(self):
        self.open_editor()

    def show_desktop(self, event=None):
        """Показывает рабочий стол (Win+D)."""
        for win, _ in self.open_windows:
            if isinstance(win, tk.Toplevel):
                win.skyos_app.minimize()


    def open_run_dialog(self, event=None):
        """Открывает диалог 'Выполнить' (Win+R)."""
        cmd = simpledialog.askstring("Выполнить", "Введите команду:")
        if cmd:
            if cmd.strip().lower() in ("firefox", "stasya", "downloads"):
                {"firefox": self.open_browser, "stasya": self.open_stasya,
                 "downloads": lambda: self.open_file_manager(self.DOWNLOADS_DIR)}[cmd.strip().lower()]()
                return
            if cmd.strip().lower() == "skylauncher":
                self.open_skylauncher()
                return
            try:
                subprocess.Popen(cmd, shell=True)
            except Exception as e:
                messagebox.showerror("Ошибка", f"Не удалось выполнить команду:\n{e}")

    def lock_screen(self, event=None):
        """Блокирует экран (Win+L)."""
        if messagebox.askyesno("Блокировка", "Заблокировать экран?"):
            self.root.withdraw()
            self.show_lock_screen()

    def show_lock_screen(self):
        """Показывает экран блокировки."""
        lock = tk.Toplevel(self.root)
        lock.title("Блокировка")
        lock.attributes('-fullscreen', True)
        lock.configure(bg='#1a1a1a')
        
        frame = tk.Frame(lock, bg='#1a1a1a')
        frame.place(relx=0.5, rely=0.5, anchor=tk.CENTER)
        
        tk.Label(frame, text="🔒", font=("Segoe UI", 72), bg='#1a1a1a', fg='white').pack()
        tk.Label(frame, text="Экран заблокирован", font=("Arial", 24), bg='#1a1a1a', fg='white').pack(pady=20)
        tk.Label(frame, text="Введите пароль для разблокировки:", bg='#1a1a1a', fg='white').pack()
        pass_entry = tk.Entry(frame, show="*", width=30)
        pass_entry.pack(pady=10)
        pass_entry.focus_set()
        
        def unlock():
            if self.users.get(self.current_user) == hash_password(pass_entry.get()):
                lock.destroy()
                self.root.deiconify()
            else:
                messagebox.showerror("Ошибка", "Неверный пароль", parent=lock)
        
        pass_entry.bind("<Return>", lambda e: unlock())
        tk.Button(frame, text="Разблокировать", command=unlock).pack()

    def minimize_all(self, event=None):
        """Сворачивает все окна (Win+M)."""
        for win, _ in self.open_windows:
            if isinstance(win, tk.Toplevel):
                win.skyos_app.minimize()

    def restore_all(self, event=None):
        """Восстанавливает все окна (Win+Shift+M)."""
        for win, _ in self.open_windows:
            if isinstance(win, tk.Toplevel):
                win.skyos_app.restore()

    def open_system_info(self, event=None):
        """Открывает информацию о системе (Win+Pause)."""
        self.open_system_monitor()

    def task_view(self, event=None):
        """Открывает представление задач (Win+Tab)."""
        windows = []
        for win, _ in self.open_windows:
            if isinstance(win, tk.Toplevel):
                windows.append(win.title())
        if windows:
            messagebox.showinfo("Активные окна", "\n".join(windows))

    def screenshot_region(self, event=None):
        """Делает скриншот области экрана (Win+Shift+S)."""
        if not self.PIL_AVAILABLE:
            messagebox.showerror("Ошибка", "PIL не установлен")
            return
        
        self.screenshot_window = tk.Toplevel(self.root)
        self.screenshot_window.attributes('-fullscreen', True)
        self.screenshot_window.attributes('-alpha', 0.3)
        self.screenshot_window.configure(bg='black')
        
        canvas = tk.Canvas(self.screenshot_window, highlightthickness=0, bg='black')
        canvas.pack(fill=tk.BOTH, expand=True)
        
        start_x = start_y = None
        rect = None
        
        def on_press(e):
            nonlocal start_x, start_y
            start_x = e.x_root
            start_y = e.y_root
            if rect:
                canvas.delete(rect)
        
        def on_drag(e):
            nonlocal rect
            if start_x and start_y:
                if rect:
                    canvas.delete(rect)
                rect = canvas.create_rectangle(
                    start_x, start_y, e.x_root, e.y_root,
                    outline='red', width=2, fill='white', stipple='gray25'
                )
        
        def on_release(e):
            nonlocal start_x, start_y, rect
            if start_x and start_y:
                x1 = min(start_x, e.x_root)
                y1 = min(start_y, e.y_root)
                x2 = max(start_x, e.x_root)
                y2 = max(start_y, e.y_root)
                
                if x2 - x1 > 10 and y2 - y1 > 10:
                    try:
                        from PIL import ImageGrab
                        screenshot = ImageGrab.grab(bbox=(x1, y1, x2, y2))
                        filename = os.path.join(
                            self.DESKTOP_DIR,
                            f"screenshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                        )
                        screenshot.save(filename)
                        messagebox.showinfo("Скриншот", f"Скриншот сохранён:\n{filename}")
                        self.open_image_viewer(filename)
                    except Exception as e:
                        messagebox.showerror("Ошибка", f"Не удалось сделать скриншот: {e}")
                self.screenshot_window.destroy()
        
        canvas.bind("<ButtonPress-1>", on_press)
        canvas.bind("<B1-Motion>", on_drag)
        canvas.bind("<ButtonRelease-1>", on_release)
        self.screenshot_window.bind("<Escape>", lambda e: self.screenshot_window.destroy())

    def screenshot_full(self, event=None):
        """Делает скриншот всего экрана (Win+PrtSc)."""
        if not self.PIL_AVAILABLE:
            messagebox.showerror("Ошибка", "PIL не установлен")
            return
        try:
            from PIL import ImageGrab
            screenshot = ImageGrab.grab()
            filename = os.path.join(
                self.DESKTOP_DIR,
                f"screenshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            )
            screenshot.save(filename)
            messagebox.showinfo("Скриншот", f"Скриншот сохранён:\n{filename}")
            self.open_image_viewer(filename)
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось сделать скриншот: {e}")

    def screenshot_window(self, event=None):
        """Делает скриншот активного окна (Alt+PrtSc)."""
        if not self.PIL_AVAILABLE:
            messagebox.showerror("Ошибка", "PIL не установлен")
            return
        active = None
        for win, _ in self.open_windows:
            if isinstance(win, tk.Toplevel):
                try:
                    if win.focus_displayof():
                        active = win
                        break
                except:
                    pass
        if active:
            x = active.winfo_rootx()
            y = active.winfo_rooty()
            w = active.winfo_width()
            h = active.winfo_height()
            try:
                from PIL import ImageGrab
                screenshot = ImageGrab.grab(bbox=(x, y, x+w, y+h))
                filename = os.path.join(
                    self.DESKTOP_DIR,
                    f"window_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                )
                screenshot.save(filename)
                messagebox.showinfo("Скриншот", f"Скриншот окна сохранён:\n{filename}")
                self.open_image_viewer(filename)
            except Exception as e:
                messagebox.showerror("Ошибка", f"Не удалось сделать скриншот: {e}")

    def volume_up(self, event=None):
        """Увеличивает громкость."""
        if os.name != "nt":
            os.system("pactl set-sink-volume @DEFAULT_SINK@ +10% >/dev/null 2>&1")
            return
        try:
            from ctypes import cast, POINTER
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = cast(interface, POINTER(IAudioEndpointVolume))
            current = volume.GetMasterVolumeLevelScalar()
            volume.SetMasterVolumeLevelScalar(min(1.0, current + 0.1), None)
        except:
            print("Не удалось изменить громкость")

    def volume_down(self, event=None):
        """Уменьшает громкость."""
        if os.name != "nt":
            os.system("pactl set-sink-volume @DEFAULT_SINK@ -10% >/dev/null 2>&1")
            return
        try:
            from ctypes import cast, POINTER
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = cast(interface, POINTER(IAudioEndpointVolume))
            current = volume.GetMasterVolumeLevelScalar()
            volume.SetMasterVolumeLevelScalar(max(0.0, current - 0.1), None)
        except:
            print("Не удалось изменить громкость")

    def volume_mute(self, event=None):
        """Отключает звук."""
        if os.name != "nt":
            os.system("pactl set-sink-mute @DEFAULT_SINK@ toggle >/dev/null 2>&1")
            return
        try:
            from ctypes import cast, POINTER
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            volume = cast(interface, POINTER(IAudioEndpointVolume))
            volume.SetMute(not volume.GetMute(), None)
        except:
            print("Не удалось изменить состояние звука")

    def win_hotkey_handler(self, event):
        """Обрабатывает комбинации с клавишей Win."""
        if event.state & 0x8:  # Win нажата
            key = event.keysym.lower()
            if key == 'e':
                self.open_file_manager()
                return "break"
            elif key == 'd':
                self.show_desktop()
                return "break"
            elif key == 'r':
                self.open_run_dialog()
                return "break"
            elif key == 'l':
                self.lock_screen()
                return "break"
            elif key == 'm':
                if event.state & 0x1:  # Shift тоже нажат
                    self.restore_all()
                else:
                    self.minimize_all()
                return "break"
            elif key == 'pause':
                self.open_system_monitor()
                return "break"
            elif key == 'tab':
                self.task_view()
                return "break"
            elif key in ('print', 'snapshot'):
                if event.state & 0x1:  # Win+Shift+S
                    self.screenshot_region()
                else:
                    self.screenshot_full()
                return "break"
        return None

    def setup_vlc(self):
        """Настраивает VLC после запуска главного цикла."""
        global VLC_PATH  # Добавьте эту строку
        print("🔍 Проверка наличия VLC...")
        self.VLC_PATH = check_and_install_vlc(self.root)
        VLC_PATH = self.VLC_PATH  # Обновляем глобальную переменную
        if self.VLC_PATH:
            print(f"✅ VLC готов к работе: {self.VLC_PATH}")
        else:
            print("⚠️ VLC не установлен. Медиаплеер будет недоступен.")
    # ---------- Рабочий стол ----------
    def on_root_resize(self, e):
        if e.widget == self.root:
            sz = (e.width, e.height)
            if getattr(self, '_last_root_sz', None) == sz:
                return
            self._last_root_sz = sz
            if self.resize_timer:
                self.root.after_cancel(self.resize_timer)
            self.resize_timer = self.root.after(180, self.delayed_resize)

    def delayed_resize(self):
        self.set_wallpaper(self.DEFAULT_WALLPAPER)
        self.refresh_desktop_icons()
        self.draw_stats()
        for win, _ in self.open_windows:
            if isinstance(win, tk.Toplevel):
                win.skyos_app.fit_desktop()
        self.resize_timer = None

    def refresh_desktop_icons(self):
        for ic in self.desktop_icons:
            ic.destroy()
        self.desktop_icons.clear()
        self.create_desktop_icons()

    def create_desktop(self):
        self.desktop_canvas = tk.Canvas(self.root, highlightthickness=0, bg=self.COLORS["desktop_bg"])
        self.desktop_canvas.pack(fill=tk.BOTH, expand=True)
        self.desktop_canvas.bind("<Button-3>", self.show_desktop_context_menu)
        self.desktop_canvas.bind("<Button-1>", self.desktop_click)

    def icon(self, name, size=32):
        key = (name, size)
        if key not in self.icon_cache:
            path = self.assets / (name + ".png")
            if self.PIL_AVAILABLE and path.is_file():
                with Image.open(path) as src:
                    height = round(size * src.height / src.width)
                    img = src.resize((size, height), Image.Resampling.LANCZOS)
                    self.icon_cache[key] = ImageTk.PhotoImage(img, master=self.root)
            else:
                self.icon_cache[key] = None
        return self.icon_cache[key]

    def folders(self):
        return [
            ("Документы", "docs", self.DOCUMENTS_DIR),
            ("Загрузки", "download", self.DOWNLOADS_DIR),
            ("Изображения", "photos", self.PICTURES_DIR),
            ("Музыка", "music", self.MUSIC_DIR),
            ("Видео", "folder", self.VIDEOS_DIR),
        ]

    def desktop_click(self, event):
        self.hide_start_menu()
        self.desktop_canvas.focus_set()
        for item in self.desktop_icons:
            item.select(self.drag_data["item"] is item)


    def create_desktop_icons(self):
        shortcuts = [
            ("Компьютер", "computer", self.open_file_manager, None),
            ("Документы", "docs", lambda: self.open_file_manager(self.DOCUMENTS_DIR), None),
            ("SkyLauncher", "game", self.open_skylauncher, None),
            ("Корзина", "trash", self.open_trash_manager, None),
        ]
        for name in sorted(os.listdir(self.DESKTOP_DIR), key=str.casefold)[:20]:
            path = os.path.join(self.DESKTOP_DIR, name)
            icon = "folder" if os.path.isdir(path) else "editor"
            shortcuts.append((name, icon, lambda p=path: self.open_desktop_item(p), path))
        canvas = self.desktop_canvas
        rows = max(1, canvas.winfo_height() // 106)
        for index, (name, image, action, path) in enumerate(shortcuts):
            col, row = divmod(index, rows)
            key = path or name
            x, y = self.desktop_icon_positions.get(key, (24 + col * 110, 14 + row * 106))
            item = DesktopIcon(self, name, image, action, path)
            item.place(x, y)
            self.desktop_icons.append(item)

    def start_drag(self, event, item):
        self.drag_data.update(item=item, x=event.x - item.x, y=event.y - item.y)
        self.desktop_canvas.tag_raise(item.tag)

    def on_drag(self, event, item):
        if self.drag_data["item"] is item:
            item.place(event.x - self.drag_data["x"], event.y - self.drag_data["y"])

    def stop_drag(self, event, item):
        self.drag_data["item"] = None
        key = item.full_path or item.name
        if self.desktop_icon_positions.get(key) != [item.x, item.y]:
            self.desktop_icon_positions[key] = [item.x, item.y]
            self.save_settings()

    def post_ui(self, callback, *args):
        """Фоновый поток отправляет событие в очередь. Tk вызывается из mainloop."""
        self.callbacks.put((callback, args))

    def _dispatch_callbacks(self):
        for _ in range(64):
            try:
                callback, args = self.callbacks.get_nowait()
            except queue.Empty:
                break
            try:
                callback(*args)
            except Exception:
                traceback.print_exc()
        self.root.after(50, self._dispatch_callbacks)

    def register_process(self, proc):
        """Добавляет процесс в список дочерних."""
        self.child_processes.append(proc)

    def unregister_process(self, proc):
        """Удаляет процесс из списка."""
        if proc in self.child_processes:
            self.child_processes.remove(proc)

    def show_desktop_context_menu(self, e):
        m = tk.Menu(self.root, tearoff=0, bg=self.COLORS["bg"], fg=self.COLORS["fg"])
        m.add_command(label="Создать папку...", command=self.create_folder_on_desktop)
        m.add_command(label="Создать файл...", command=self.create_file_on_desktop)
        m.add_command(label="Создать ярлык...", command=self.create_shortcut_dialog)
        m.add_command(label="📌 Добавить стикер-заметку", command=self.add_sticky_note)
        m.add_separator()
        m.add_command(label="Вставить", command=self.paste_files, state=tk.NORMAL if self.clipboard else tk.DISABLED)
        m.add_separator()
        m.add_command(label="Обновить", command=self.refresh_desktop_icons)
        m.add_command(label="Сменить обои...", command=self.change_wallpaper_from_menu)
        m.add_command(label="Настройки", command=self.open_settings)
        m.post(e.x_root, e.y_root)
        return "break"

    def create_shortcut_dialog(self):
        """Диалог создания ярлыка на рабочем столе."""
        dialog = tk.Toplevel(self.root)
        dialog.title("Создание ярлыка")
        dialog.geometry("500x300")
        dialog.configure(bg=self.COLORS["bg"])
        dialog.lift()
        dialog.attributes("-topmost", True)
        dialog.transient(self.root)
        dialog.grab_set()
        
        ttk.Label(dialog, text="Выберите цель:").pack(pady=5)
        
        # Поле для пути/URL
        target_var = tk.StringVar()
        target_entry = ttk.Entry(dialog, textvariable=target_var, width=60)
        target_entry.pack(pady=5)
        
        # Кнопки выбора
        btn_frame = ttk.Frame(dialog)
        btn_frame.pack(pady=5)
        
        def choose_file():
            path = filedialog.askopenfilename(title="Выберите файл или программу")
            if path:
                target_var.set(path)
        
        def choose_folder():
            path = filedialog.askdirectory(title="Выберите папку")
            if path:
                target_var.set(path)
        
        ttk.Button(btn_frame, text="Файл...", command=choose_file).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text="Папка...", command=choose_folder).pack(side=tk.LEFT, padx=2)
        
        ttk.Label(dialog, text="Имя ярлыка (оставьте пустым для автоматического):").pack(pady=5)
        name_var = tk.StringVar()
        name_entry = ttk.Entry(dialog, textvariable=name_var, width=50)
        name_entry.pack(pady=5)
        
        def do_create():
            target = target_var.get().strip()
            if not target:
                messagebox.showerror("Ошибка", "Укажите цель.")
                return
            name = name_var.get().strip() or None
            path = self.shortcut_manager.create_shortcut(target, name)
            if path:
                self.refresh_desktop_icons()
                play_sound("success")
                dialog.destroy()
        
        ttk.Button(dialog, text="Создать", command=do_create).pack(pady=10)

    def show_icon_context_menu(self, e, fr):
        m = tk.Menu(self.root, tearoff=0, bg=self.COLORS["bg"], fg=self.COLORS["fg"])
        if fr.is_system:
            m.add_command(label="Открыть", command=fr.open_action)
            m.add_command(label="Свойства", command=lambda: self.show_system_icon_properties(fr))
        else:
            m.add_command(label="Открыть", command=lambda: self.open_desktop_item(fr.full_path))
            self.native_actions(m, fr.full_path)
            m.add_command(label="Копировать", command=lambda: self.copy_desktop_item(fr.full_path))
            m.add_command(label="Вырезать", command=lambda: self.cut_desktop_item(fr.full_path))
            m.add_command(label="Удалить", command=lambda: self.delete_desktop_item(fr.full_path))
            m.add_command(label="Переименовать", command=lambda: self.rename_desktop_item(fr))
            m.add_separator()
            m.add_command(label="Свойства", command=lambda: self.show_file_properties(fr.full_path))
        m.post(e.x_root, e.y_root)
        return "break"

    def native_actions(self, menu, path):
        if os.path.isfile(path) and os.access(path, os.X_OK):
            menu.add_command(label="Запустить вне песочницы", command=lambda: self.launch_native(path))
            if os.name != "nt":
                menu.add_command(label="Запустить от администратора", command=lambda: self.launch_native(path, admin=True))

    def show_shortcut_properties(self, path):
        info = self.shortcut_manager.get_shortcut_info(path)
        if info:
            text = f"Имя: {info.get('name')}\nЦель: {info.get('target')}\nСоздан: {info.get('created')}"
            messagebox.showinfo("Свойства ярлыка", text)
        else:
            messagebox.showerror("Ошибка", "Не удалось прочитать ярлык.")

    def create_folder_on_desktop(self):
        name = simpledialog.askstring("Создать папку", "Имя папки:")
        if name and Path(name).name == name and name not in (".", ".."):
            path = os.path.join(self.DESKTOP_DIR, name)
            try:
                os.mkdir(path)
                self.refresh_desktop_icons()
                play_sound("success")
            except Exception as e:
                play_sound("error")
                messagebox.showerror("Ошибка", f"Не удалось создать папку: {e}")

    def create_file_on_desktop(self):
        name = simpledialog.askstring("Создать файл", "Имя файла (с расширением):")
        if name and Path(name).name == name and name not in (".", ".."):
            path = os.path.join(self.DESKTOP_DIR, name)
            try:
                with open(path, "x", encoding="utf-8") as f:
                    f.write("")
                self.refresh_desktop_icons()
                play_sound("success")
            except Exception as e:
                play_sound("error")
                messagebox.showerror("Ошибка", f"Не удалось создать файл: {e}")

    def open_desktop_item(self, path):
        if os.path.isdir(path):
            self.open_file_manager(path)
        elif path.lower().endswith('.sklnk'):
            self.shortcut_manager.open_shortcut(path)
        else:
            self.file_association_manager.open_file(path)

    def copy_desktop_item(self, path):
        self.clipboard = (path, "copy")
        messagebox.showinfo("Копирование", "Файл скопирован в буфер обмена.")

    def cut_desktop_item(self, path):
        self.clipboard = (path, "cut")
        messagebox.showinfo("Вырезание", "Файл вырезан в буфер обмена.")

    def delete_desktop_item(self, path):
        if messagebox.askyesno("Удаление", "Переместить в корзину?"):
            base = os.path.basename(path)
            dest = os.path.join(self.TRASH_DIR, base)
            cnt = 1
            while os.path.exists(dest):
                n, e = os.path.splitext(base)
                dest = os.path.join(self.TRASH_DIR, f"{n}_{cnt}{e}")
                cnt += 1
            try:
                shutil.move(path, dest)
                self.refresh_desktop_icons()
                play_sound("success")
            except Exception as e:
                play_sound("error")
                messagebox.showerror("Ошибка", f"Не удалось удалить: {e}")

    def rename_desktop_item(self, fr):
        old = fr.full_path
        old_name = os.path.basename(old)
        new_name = simpledialog.askstring("Переименовать", "Новое имя:", initialvalue=old_name)
        if new_name and new_name != old_name and Path(new_name).name == new_name and new_name not in (".", ".."):
            new = os.path.join(os.path.dirname(old), new_name)
            try:
                if os.path.lexists(new):
                    raise FileExistsError(new)
                os.rename(old, new)
                if old in self.desktop_icon_positions:
                    self.desktop_icon_positions[new] = self.desktop_icon_positions.pop(old)
                    self.save_settings()
                self.refresh_desktop_icons()
                play_sound("success")
            except Exception as e:
                play_sound("error")
                messagebox.showerror("Ошибка", f"Не удалось переименовать: {e}")

    def show_file_properties(self, path):
        st = os.stat(path)
        info = f"Имя: {os.path.basename(path)}\n"
        info += f"Путь: {path}\n"
        info += f"Размер: {self.format_size(st.st_size)}\n"
        info += f"Создан: {datetime.fromtimestamp(st.st_ctime)}\n"
        info += f"Изменён: {datetime.fromtimestamp(st.st_mtime)}\n"
        info += f"Доступ: {datetime.fromtimestamp(st.st_atime)}"
        messagebox.showinfo("Свойства", info)

    def show_system_icon_properties(self, fr):
        txt = fr.name
        messagebox.showinfo("Свойства", f"{txt}\n\nСистемная иконка")

    def change_wallpaper_from_menu(self):
        path = filedialog.askopenfilename(initialdir=self.WALLPAPER_DIR, filetypes=[("Изображения", "*.jpg *.jpeg *.png *.bmp"), ("Все файлы", "*.*")])
        if path:
            self.DEFAULT_WALLPAPER = path
            self.set_wallpaper(path)
            self.save_settings()
            play_sound("success")

    def format_size(self, size):
        for u in ['Б','КБ','МБ','ГБ']:
            if size < 1024.0:
                return f"{size:.1f} {u}"
            size /= 1024.0
        return f"{size:.1f} ТБ"

    def paste_files(self):
        if self.clipboard:
            src, op = self.clipboard
            dest = self.DESKTOP_DIR
            try:
                if op == "copy":
                    if os.path.isfile(src):
                        shutil.copy2(src, dest)
                    else:
                        shutil.copytree(src, os.path.join(dest, os.path.basename(src)))
                elif op == "cut":
                    shutil.move(src, dest)
                self.clipboard = None
                self.refresh_desktop_icons()
                play_sound("success")
            except Exception as e:
                play_sound("error")
                messagebox.showerror("Ошибка", f"Не удалось вставить: {e}")

    def set_wallpaper(self, path=None):
        canvas = self.desktop_canvas
        canvas.delete("wallpaper")
        self.wallpaper_image = None
        if not self.PIL_AVAILABLE:
            return
        path = path if path and os.path.isfile(path) else self.assets / "night.png"
        if not os.path.isfile(path):
            return
        size = (canvas.winfo_width(), canvas.winfo_height())
        if min(size) < 2:
            return
        try:
            with Image.open(path) as src:
                image = ImageOps.fit(src, size, method=Image.Resampling.BILINEAR)
                self.wallpaper_image = ImageTk.PhotoImage(image, master=self.root)
            canvas.create_image(0, 0, image=self.wallpaper_image, anchor="nw", tags="wallpaper")
            canvas.tag_lower("wallpaper")
        except (OSError, ValueError) as error:
            print(f"Ошибка обоев: {error}")
    # ---------- Панель задач ----------
    def button(self, container, text, cmd, icon=None, size=26, **options):
        bg = options.pop("bg", self.COLORS["button_bg"])
        image = self.icon(icon, size) if icon else None
        return tk.Button(container, text=text, image=image, compound=options.pop("compound", "left"),
                         command=cmd, relief=tk.FLAT, bd=0, cursor="hand2", bg=bg, fg=self.COLORS["button_fg"],
                         activebackground=self.COLORS["select_bg"], activeforeground="#ffffff",
                         highlightthickness=0, font=("Arial", 10), **options)

    def pinned_apps(self):
        return [
            ("Файлы", "folder", self.open_file_manager),
            ("Firefox", "browser", self.open_browser),
            ("Терминал", "terminal", self.open_terminal),
            ("Редактор", "editor", self.open_editor),
            ("SkyLauncher", "game", self.open_skylauncher),
            ("Настройки", "settings", self.open_settings),
            ("Магазин", "store", self.open_app_store),
            ("Монитор", "monitor", self.open_system_monitor),
        ]

    def create_taskbar(self):
        bg = self.COLORS["taskbar_bg"]
        self.taskbar = tk.Frame(self.root, bg=bg, height=60)
        self.taskbar.pack(side=tk.BOTTOM, fill=tk.X)
        self.taskbar.pack_propagate(False)
        self.start_button = self.button(self.taskbar, " SkyOS", self.toggle_start_menu, "start", 30, bg=bg)
        self.start_button.configure(font=("Arial", 13, "bold"))
        self.start_button.pack(side=tk.LEFT, padx=14, ipady=5)
        self.button(self.taskbar, "  Поиск          ", self.open_spotlight, "search", 18).pack(
            side=tk.LEFT, padx=(0, 10), ipadx=8, ipady=6)
        self.clock_label = tk.Label(self.taskbar, bg=bg, fg=self.COLORS["taskbar_fg"], font=("Arial", 9))
        self.clock_label.pack(side=tk.RIGHT, padx=14)
        self.clock_label.bind("<Button-1>", lambda e: self.open_calendar())
        self.tray_btn = self.button(self.taskbar, "", self.toggle_qs, "battery", 21, bg=bg)
        self.tray_btn.pack(side=tk.RIGHT, padx=4)
        self.button(self.taskbar, "", self.toggle_qs, "sound", 20, bg=bg).pack(side=tk.RIGHT, padx=4)
        self.button(self.taskbar, "", self.open_settings, "wifi", 20, bg=bg).pack(side=tk.RIGHT, padx=4)
        self.stasya_btn = self.button(self.taskbar, "VPN", self.open_stasya, bg=bg)
        if STASYA.is_file():
            self.stasya_btn.pack(side=tk.RIGHT, padx=4)
        self.current_lang = "EN"
        self.lang_btn = self.button(self.taskbar, "EN", self.toggle_keyboard_layout, bg=bg)
        self.lang_btn.pack(side=tk.RIGHT, padx=8)
        self.notif_btn = self.button(self.taskbar, "", self.show_notif_center, bg=bg)
        self.notif_btn.pack(side=tk.RIGHT, padx=2)
        for label, icon, command in self.pinned_apps()[:6]:
            button = self.button(self.taskbar, "", command, icon, 28, bg=bg)
            button.pack(side=tk.LEFT, padx=3, ipadx=5, ipady=6)
            button.bind("<Button-3>", lambda e, name=label: self.show_task_menu(e, name))
        self.root.bind_all("<Escape>", self.hide_start_menu, add="+")
        self.root.bind_all("<Control-Shift-d>", lambda e: self.open_file_manager(self.DOWNLOADS_DIR))
        self.root.bind_all("<Control-Shift-t>", lambda e: self.open_terminal())
        self.root.bind_all("<F2>", self.hotkey_rename)
        self.root.bind_all("<F5>", self.hotkey_refresh)
        self.root.bind_all("<Control-Shift-b>", lambda e: self.open_browser())
        self.notifications = []
        self.notif_file = os.path.join(self.SKYOS_ROOT, ".web_notifications.json")
        self.clip_history = []
        self.root.after(1500, self._poll_clipboard)
        self.root.after(1500, self._poll_web_notifications)
        self.root.after(2000, self.upd_bat)
        self.vol_level = 70
        self.vol_muted = False
        self.root.after(1000, self.sync_keyboard_layout)
        for seq, d in (("<XF86AudioRaiseVolume>", 5), ("<Control-Alt-Up>", 5),
                       ("<XF86AudioLowerVolume>", -5), ("<Control-Alt-Down>", -5),
                       ("<XF86AudioMute>", 0), ("<Control-Alt-m>", 0)):
            try:
                self.root.bind_all(seq, lambda e, delta=d: self.change_volume_osd(delta))
            except Exception:
                pass
        if os.name != "nt" and shutil.which("setxkbmap"):
            subprocess.Popen(["setxkbmap", "-layout", "us,ru", "-option", "grp:alt_shift_toggle,grp:ctrl_shift_toggle"])
        self.window_bar = tk.Frame(self.taskbar, bg=self.COLORS["taskbar_bg"])
        self.window_bar.pack(side=tk.LEFT, fill=tk.X, expand=True)

    def show_task_menu(self, event, name):
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label=name, command=event.widget.invoke)
        menu.add_separator()
        menu.add_command(label="Свернуть все окна", command=self.show_desktop)
        menu.add_command(label="Снимок экрана", command=self.take_quick_shot)
        menu.add_command(label="Буфер обмена", command=self.show_clip_history)
        menu.add_command(label="Сменить тему", command=self.quick_toggle_theme)
        menu.post(event.x_root, event.y_root)

    def open_spotlight(self):
        if not self.start_menu_visible:
            self.show_start_menu()
        self.start_search.focus_set()

    def create_hud_widget(self):
        self._upd_hud()

    def _upd_hud(self):
        self.draw_stats()
        self.root.after(2000, self._upd_hud)

    def draw_stats(self):
        canvas = self.desktop_canvas
        canvas.delete("stats")
        if self.show_stats and psutil:
            for i, (name, value, color) in enumerate((
                ("CPU", psutil.cpu_percent(), "#ff594d"),
                ("ОЗУ", psutil.virtual_memory().percent, "#8bd5ff"),
            )):
                x = canvas.winfo_width() - 218 + 102 * i
                canvas.create_text(x, 42, text=name, fill="#b9c9dc", anchor="w", tags="stats",
                                   font=("Arial", 9, "bold"))
                canvas.create_text(x + 78, 42, text=f"{value:.0f}%", fill="#ffffff", anchor="e",
                                   tags="stats", font=("Arial", 9, "bold"))
                canvas.create_line(x, 58, x + 78, 58, fill="#32455a", width=3, tags="stats")
                canvas.create_line(x, 58, x + value * .78, 58, fill=color, width=3, tags="stats")
    def quick_toggle_theme(self):
        self.CURRENT_THEME = "light" if self.CURRENT_THEME == "dark" else "dark"
        self.COLORS.update(self.LIGHT_THEME if self.CURRENT_THEME == "light" else self.DARK_THEME)
        self.desktop_canvas.configure(bg=self.COLORS["desktop_bg"])
        self.taskbar.configure(bg=self.COLORS["taskbar_bg"])
        self.window_bar.configure(bg=self.COLORS["taskbar_bg"])
        self.clock_label.configure(bg=self.COLORS["taskbar_bg"], fg=self.COLORS["taskbar_fg"])
        self.save_settings()

    def load_sticky_notes(self):
        self.notes_file = os.path.join(self.SKYOS_ROOT, "sticky_notes.json")
        self.sticky_widgets = []
        if os.path.exists(self.notes_file):
            try:
                for n in json.load(open(self.notes_file, encoding="utf-8")):
                    self._spawn_note(n.get("text", ""), n.get("x", 320), n.get("y", 80))
            except Exception: pass

    def save_sticky_notes(self):
        data = []
        for fr, txt in getattr(self, "sticky_widgets", []):
            if fr.winfo_exists():
                data.append({"text": txt.get("1.0", "end-1c"), "x": fr.winfo_x(), "y": fr.winfo_y()})
        try: json.dump(data, open(self.notes_file, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        except Exception: pass

    def add_sticky_note(self):
        self._spawn_note("Новая заметка...", 340, 100)
        self.save_sticky_notes()

    def _spawn_note(self, text, x, y):
        fr = tk.Frame(self.desktop_canvas, bg="#fef08a", bd=1, relief=tk.RAISED)
        fr.place(x=x, y=y, width=190, height=160)
        hdr = tk.Frame(fr, bg="#eab308", height=20); hdr.pack(fill=tk.X)
        tk.Label(hdr, text="📌 Заметка", font=("Arial", 8, "bold"), bg="#eab308", fg="#1f2937").pack(side=tk.LEFT, padx=4)
        txt = tk.Text(fr, bg="#fef08a", fg="#1f2937", font=("Segoe UI", 9), bd=0, wrap=tk.WORD)
        txt.insert("1.0", text); txt.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        def _del():
            fr.destroy(); self.save_sticky_notes()
        tk.Button(hdr, text="✕", font=("Arial", 7, "bold"), bg="#eab308", fg="#7f1d1d", bd=0, command=_del).pack(side=tk.RIGHT, padx=2)
        hdr.bind("<Button-1>", lambda e: setattr(fr, "_dx", e.x) or setattr(fr, "_dy", e.y))
        hdr.bind("<B1-Motion>", lambda e: fr.place(x=fr.winfo_x()+e.x-fr._dx, y=fr.winfo_y()+e.y-fr._dy))
        hdr.bind("<ButtonRelease-1>", lambda e: self.save_sticky_notes())
        txt.bind("<KeyRelease>", lambda e: self.save_sticky_notes())
        self.sticky_widgets.append((fr, txt))

    def open_pass_gen(self):
        import secrets, string
        w = tk.Toplevel(self.root); w.title("Генератор паролей и SHA-256"); w.geometry("420x250"); w.configure(bg=self.COLORS["bg"]); w.attributes("-topmost", True)
        res_var = tk.StringVar()
        ent = tk.Entry(w, textvariable=res_var, font=("Consolas", 12), bg=self.COLORS["entry_bg"], fg="#38bdf8", justify="center")
        ent.pack(fill=tk.X, padx=15, pady=15)
        def gen():
            alphabet = string.ascii_letters + string.digits + "!@#$%^&*"
            res_var.set("".join(secrets.choice(alphabet) for _ in range(16)))
        def copy_p():
            self.root.clipboard_clear(); self.root.clipboard_append(res_var.get())
            self.notify("Скопировано", "Пароль в буфере обмена", "Безопасность")
        bf = ttk.Frame(w); bf.pack(pady=5)
        ttk.Button(bf, text="🎲 Сгенерировать (16 симв.)", command=gen).pack(side=tk.LEFT, padx=4)
        ttk.Button(bf, text="📋 Копировать", command=copy_p).pack(side=tk.LEFT, padx=4)
        gen()

    def hide_start_menu(self, event=None):
        if self.start_menu_visible:
            self.start_menu.destroy()
            self.start_menu_visible = False

    def toggle_start_menu(self):
        if self.start_menu_visible:
            self.hide_start_menu()
        else:
            self.show_start_menu()

    def show_start_menu(self):
        bg = self.COLORS["bg"]
        fg = self.COLORS["fg"]
        menu = self.start_menu = tk.Frame(self.root, bg=bg, highlightthickness=1,
                                          highlightbackground="#304359")
        height = min(492, self.root.winfo_height() - 78)
        width = min(460, self.root.winfo_width() - 24)
        menu.place(x=12, y=self.root.winfo_height() - height - 69, width=width, height=height)
        self.start_menu_visible = True
        menu.lift()
        query = tk.StringVar()
        bar = tk.Frame(menu, bg=self.COLORS["entry_bg"])
        bar.pack(fill=tk.X, padx=20, pady=16)
        tk.Label(bar, image=self.icon("search", 18), bg=bar["bg"]).pack(side=tk.LEFT, padx=10)
        self.start_search = tk.Entry(bar, font=("Arial", 11), bg=bar["bg"], fg=fg, bd=0,
                                     textvariable=query, insertbackground=fg)
        self.start_search.pack(fill=tk.X, expand=True, ipady=10)
        self.start_search.focus_set()
        footer = tk.Frame(menu, bg=self.COLORS["taskbar_bg"])
        footer.pack(side=tk.BOTTOM, fill=tk.X)
        tk.Label(footer, text=self.current_user, bg=footer["bg"], fg=fg, font=("Arial", 10, "bold")).pack(
            side=tk.LEFT, padx=20, pady=16)
        self.button(footer, "", self.shutdown, "power", 20, bg=footer["bg"]).pack(side=tk.RIGHT, padx=16)
        panel = tk.Frame(menu, bg=bg)
        panel.pack(fill=tk.BOTH, expand=True, padx=20)
        apps = [
            ("Файловый менеджер", self.open_file_manager),
            ("Терминал", self.open_terminal),
            ("SkyLauncher", self.open_skylauncher),
            ("Калькулятор", self.open_calculator),
            ("Текстовый редактор", self.open_editor),
            ("Просмотр изображений", self.open_image_viewer),
            ("Медиаплеер", lambda: self.open_media_player()),
            ("Запуск .exe", self.open_exe_launcher),
            ("VPN Менеджер", self.open_vpn),
            ("Поиск файлов", self.open_file_search),
            ("Системный монитор", self.open_system_monitor),
            ("Firefox", self.open_browser),
            ("Погода", self.open_weather),
            ("Менеджер загрузок", self.open_download_manager),
            ("Магазин приложений", self.open_app_store),
            ("Антивирус", self.open_antivirus),
            ("Диспетчер задач", self.open_task_manager),
            ("Часы", self.open_clock),
            ("Камера", self.open_camera),
            ("Диктофон", self.open_recorder),
            ("Запись экрана", self.toggle_screen_record),
            ("Корзина", self.open_trash_manager),
            ("Календарь", self.open_calendar),
            ("Простой Paint", self.open_paint),
            ("Новая заметка на стол", self.add_sticky_note),
            ("Генератор паролей", self.open_pass_gen),
            ("Установить SkyOS на диск", self.open_installer),
            ("Настройки", self.open_settings),
            ("О программе", self.open_about),
            ("Завершение работы", self.shutdown),
            ("StasyaVPN", self.open_stasya),
            ("Bluetooth", self.open_bt_manager),
            ("Загрузки", lambda: self.open_file_manager(self.DOWNLOADS_DIR)),
            ("Документы", lambda: self.open_file_manager(self.DOCUMENTS_DIR)),
            ("Запустить вне песочницы", self.launch_native),
            ("Запустить от администратора", lambda: self.launch_native(admin=True)),
            ("Буфер обмена", self.show_clip_history),
            ("Снимок экрана", self.take_quick_shot),
            ("Сменить тему", self.quick_toggle_theme),
        ]
        results = []
        all_apps = False

        def launch(fn):
            self.hide_start_menu()
            fn()

        def show_all():
            nonlocal all_apps
            all_apps = True
            render()

        def render(*args):
            for child in panel.winfo_children():
                child.destroy()
            results.clear()
            term = query.get().strip()
            if term or all_apps:
                box = tk.Listbox(panel, bg=bg, fg=fg, selectbackground=self.COLORS["select_bg"],
                                 font=("Arial", 11), bd=0, highlightthickness=0, activestyle="none")
                scroll = ttk.Scrollbar(panel, command=box.yview)
                scroll.pack(side=tk.RIGHT, fill=tk.Y)
                box.pack(fill=tk.BOTH, expand=True)
                box.configure(yscrollcommand=scroll.set)
                for name, fn in apps:
                    if term.casefold() in name.casefold():
                        results.append(fn)
                        box.insert(tk.END, name)
                if term:
                    found = 0
                    for folder in (self.DESKTOP_DIR, self.DOWNLOADS_DIR, self.DOCUMENTS_DIR):
                        try:
                            with os.scandir(folder) as entries:
                                for item in entries:
                                    if term.casefold() in item.name.casefold():
                                        results.append(lambda path=item.path: self.open_desktop_item(path))
                                        box.insert(tk.END, "Файл  ·  " + item.name)
                                        found += 1
                                        if found >= 8:
                                            break
                        except OSError:
                            continue
                        if found >= 8:
                            break
                    results.append(lambda: self.open_browser("https://sky-search-lac.vercel.app/?q="
                                                             + urllib.parse.quote(term)))
                    box.insert(tk.END, "Найти в интернете  ·  " + term)
                box.selection_set(0)
                box.bind("<Double-Button-1>", run_selected)
                box.bind("<Return>", run_selected)
                self.start_search.bind("<Down>", lambda e: box.focus_set())
                self.start_results = box
                return
            self.start_results = None
            self.start_search.unbind("<Down>")
            row = tk.Frame(panel, bg=bg)
            row.pack(fill=tk.X)
            tk.Label(row, text="Закреплённые", bg=bg, fg=fg, font=("Arial", 11, "bold")).pack(side=tk.LEFT)
            self.button(row, "Все приложения  ›", show_all).pack(side=tk.RIGHT, ipadx=5, ipady=3)
            grid = tk.Frame(panel, bg=bg)
            grid.pack(fill=tk.BOTH, expand=True, pady=6)
            for i in range(4):
                grid.columnconfigure(i, weight=1, uniform="app")
            for i in range(2):
                grid.rowconfigure(i, weight=1)
            for i, (title, icon, fn) in enumerate(self.pinned_apps()):
                self.button(grid, title, lambda f=fn: launch(f), icon, 34, bg=bg,
                            compound="top").grid(row=i // 4, column=i % 4, sticky="nsew", pady=2)
            tk.Label(panel, text="Быстрый доступ", bg=bg, fg=fg, font=("Arial", 11, "bold")).pack(anchor="w")
            quick = tk.Frame(panel, bg=bg)
            quick.pack(fill=tk.X, pady=(8, 16))
            for title, icon, path in self.folders()[:3]:
                self.button(quick, " " + title, lambda p=path: launch(lambda: self.open_file_manager(p)),
                            icon, 18).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=3, ipady=8)

        def run_selected(event):
            if self.start_results and self.start_results.curselection():
                launch(results[self.start_results.curselection()[0]])

        self.start_search.bind("<Return>", run_selected)
        menu.bind("<FocusOut>", lambda e: menu.after_idle(check_focus))

        def check_focus():
            if menu.winfo_exists():
                focus = self.root.focus_get()
                if focus is None or not str(focus).startswith(str(menu)):
                    self.hide_start_menu()
        query.trace_add("write", render)
        render()

    def _poll_clipboard(self):
        try:
            t = self.root.clipboard_get().strip()
            if t and (not self.clip_history or self.clip_history[0] != t):
                self.clip_history.insert(0, t)
                self.clip_history = self.clip_history[:15]
        except Exception:
            pass
        self.root.after(1500, self._poll_clipboard)

    def show_clip_history(self):
        w = tk.Toplevel(self.root); w.title("История буфера обмена"); w.geometry("360x320"); w.configure(bg=self.COLORS["bg"]); w.attributes("-topmost", True)
        lb = tk.Listbox(w, bg=self.COLORS["entry_bg"], fg=self.COLORS["fg"]); lb.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        for item in self.clip_history: lb.insert(tk.END, item[:70].replace("\n", " "))
        def copy_sel(e=None):
            if lb.curselection():
                val = self.clip_history[lb.curselection()[0]]
                self.root.clipboard_clear(); self.root.clipboard_append(val)
                self.notify("Скопировано", val[:40], "Буфер"); w.destroy()
        lb.bind("<Double-Button-1>", copy_sel)
        tk.Button(w, text="Скопировать выбранное", command=copy_sel, bg=self.COLORS["button_bg"], fg=self.COLORS["button_fg"]).pack(pady=5)

    def toggle_screen_record(self):
        if os.name == "nt":
            messagebox.showinfo("Запись экрана", "Доступно в Linux-версии SkyOS"); return
        if getattr(self, "_rec_proc", None) and self._rec_proc.poll() is None:
            self._rec_proc.terminate()
            self._rec_proc = None
            self.refresh_desktop_icons()
            self.notify("Запись завершена", "Видео сохранено на рабочий стол", "Экран")
        else:
            if not shutil.which("ffmpeg"):
                messagebox.showinfo("Запись экрана", "Для записи экрана установите пакет ffmpeg.")
                return
            out = os.path.join(self.DESKTOP_DIR, f"rec_{datetime.now().strftime('%H%M%S')}.mp4")
            sz = f"{self.root.winfo_width()}x{self.root.winfo_height()}"
            self._rec_proc = subprocess.Popen(["ffmpeg", "-y", "-video_size", sz, "-framerate", "20", "-f", "x11grab", "-i", ":0.0", out], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.notify("Запись экрана идёт", "Нажмите '🎥 Запись экрана' снова для остановки", "Экран")

    def take_quick_shot(self):
        fn = os.path.join(self.DESKTOP_DIR, f"shot_{datetime.now().strftime('%H%M%S')}.png")
        if os.name != "nt":
            if not shutil.which("scrot"):
                messagebox.showerror("Скриншот", "Установите scrot для создания снимков экрана.")
                return
            try:
                subprocess.run(["scrot", fn], timeout=5, check=True)
            except (OSError, subprocess.SubprocessError) as error:
                messagebox.showerror("Скриншот", str(error))
                return
        elif self.PIL_AVAILABLE:
            ImageGrab.grab().save(fn)
        if os.path.exists(fn):
            self.refresh_desktop_icons(); self.notify("Скриншот сохранён", os.path.basename(fn), "Экран")
    def notify(self, title, text, source="SkyOS"):
        ts = datetime.now().strftime("%H:%M")
        self.notifications.insert(0, (ts, source, title, text))
        self.notif_btn.config(text=f"● {len(self.notifications)}")
        t = tk.Toplevel(self.root); t.overrideredirect(True); t.attributes("-topmost", True); t.configure(bg=self.COLORS["bg"], bd=2, relief=tk.RAISED)
        t.geometry(f"290x85+{max(10, self.root.winfo_width()-305)}+{max(10, self.root.winfo_height()-135)}")
        tk.Label(t, text=f"🔔 {source}: {title}", font=("Arial", 9, "bold"), bg=self.COLORS["bg"], fg="#4fc3f7", anchor="w").pack(fill=tk.X, padx=8, pady=(6, 2))
        tk.Label(t, text=text[:90], font=("Arial", 9), bg=self.COLORS["bg"], fg=self.COLORS["fg"], anchor="w", wraplength=270, justify=tk.LEFT).pack(fill=tk.X, padx=8)
        t.bind("<Button-1>", lambda e: t.destroy()); t.after(5000, lambda: t.destroy() if t.winfo_exists() else None)
    def _poll_web_notifications(self):
        if os.path.exists(self.notif_file):
            try:
                data = json.load(open(self.notif_file, encoding="utf-8"))
                os.remove(self.notif_file)
                self.notify(data.get("title", "Уведомление"), data.get("body", ""), data.get("origin", "Браузер"))
            except Exception: pass
        self.root.after(1500, self._poll_web_notifications)
    def show_notif_center(self):
        w = tk.Toplevel(self.root); w.title("Центр уведомлений"); w.geometry("340x400"); w.configure(bg=self.COLORS["bg"]); w.attributes("-topmost", True)
        tk.Button(w, text="Очистить все", command=lambda: (self.notifications.clear(), self.notif_btn.config(text=""), w.destroy()), bg=self.COLORS["button_bg"], fg=self.COLORS["button_fg"]).pack(fill=tk.X, padx=8, pady=5)
        lb = tk.Listbox(w, bg=self.COLORS["entry_bg"], fg=self.COLORS["fg"]); lb.pack(fill=tk.BOTH, expand=True, padx=8, pady=5)
        for ts, src, ttl, txt in self.notifications: lb.insert(tk.END, f"[{ts}] {src} — {ttl}: {txt}")
    def toggle_show_desktop(self):
        self._desk_min = not getattr(self, "_desk_min", False)
        if os.name != "nt":
            os.system(f"wmctrl -k {'on' if self._desk_min else 'off'} >/dev/null 2>&1")
        for w, _ in self.open_windows:
            if isinstance(w, tk.Toplevel):
                w.skyos_app.minimize() if self._desk_min else w.skyos_app.restore()
    def upd_bat(self):
        if psutil and hasattr(psutil, "sensors_battery") and psutil.sensors_battery():
            b = psutil.sensors_battery()
            self.tray_btn.config(text=f" {int(b.percent)}%")
        self.root.after(15000, self.upd_bat)
    def toggle_qs(self):
        qs = tk.Toplevel(self.root)
        qs.overrideredirect(True)
        qs.attributes("-topmost", True)
        qs.configure(bg=self.COLORS["bg"], padx=12, pady=10)
        qs.geometry(f"270x235+{self.taskbar.winfo_rootx() + self.taskbar.winfo_width() - 280}"
                    f"+{self.taskbar.winfo_rooty() - 245}")
        tk.Label(qs, text="Яркость / Звук", bg=self.COLORS["bg"], fg=self.COLORS["fg"]).pack(pady=4)
        s1 = ttk.Scale(qs, from_=20, to=100)
        s1.set(getattr(self, "brightness", 100))
        s1.pack(fill=tk.X, pady=6)
        s2 = ttk.Scale(qs, from_=0, to=100)
        s2.set(self.vol_level)
        s2.pack(fill=tk.X, pady=6)

        def brightness(event):
            self.brightness = s1.get()
            if os.name != "nt":
                command = ("xrandr --listmonitors | awk '/^ / {print $4}' | "
                           "xargs -I{} xrandr --output {} --brightness " + f"{self.brightness / 100:.2f}")
                subprocess.Popen(command, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def volume(event):
            self.vol_level = int(s2.get())
            if os.name != "nt":
                subprocess.Popen(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{self.vol_level}%"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        s1.bind("<ButtonRelease-1>", brightness)
        s2.bind("<ButtonRelease-1>", volume)
        for label, fn in (("Bluetooth", self.open_bt_manager), ("StasyaVPN", self.open_stasya),
                          ("Загрузки", lambda: self.open_file_manager(self.DOWNLOADS_DIR))):
            self.button(qs, label, lambda action=fn: (qs.destroy(), action())).pack(fill=tk.X, pady=3, ipady=3)
        qs.bind("<Escape>", lambda e: qs.destroy())
        qs.bind("<FocusOut>", lambda e: qs.after_idle(lambda: qs.destroy() if qs.winfo_exists()
                                                     and not qs.focus_get() else None))
        qs.focus_force()
    def sync_keyboard_layout(self):
        try:
            if os.name != "nt":
                out = subprocess.check_output(["xset", "-q"], text=True, stderr=subprocess.DEVNULL, timeout=1)
                for line in out.splitlines():
                    if "LED mask:" in line:
                        mask = int(line.split("LED mask:")[1].strip().split()[0], 16)
                        lang = "RU" if (mask & 0x1000) else "EN"
                        if getattr(self, "current_lang", "") != lang:
                            self.current_lang = lang
                            self.lang_btn.config(text=lang)
                        break
            else:
                import ctypes
                hwnd = ctypes.windll.user32.GetForegroundWindow()
                tid = ctypes.windll.user32.GetWindowThreadProcessId(hwnd, 0)
                klid = ctypes.windll.user32.GetKeyboardLayout(tid) & 0xFFFF
                lang = "RU" if klid == 0x0419 else "EN"
                if getattr(self, "current_lang", "") != lang:
                    self.current_lang = lang
                    self.lang_btn.config(text=lang)
        except Exception:
            pass
        self.root.after(700, self.sync_keyboard_layout)

    def change_volume_osd(self, delta):
        if delta == 0:
            self.vol_muted = not self.vol_muted
        else:
            self.vol_muted = False
            self.vol_level = max(0, min(100, self.vol_level + delta))
        if os.name != "nt":
            if self.vol_muted:
                os.system("pactl set-sink-mute @DEFAULT_SINK@ 1 >/dev/null 2>&1; amixer sset Master mute >/dev/null 2>&1 &")
            else:
                os.system(f"pactl set-sink-mute @DEFAULT_SINK@ 0 >/dev/null 2>&1; pactl set-sink-volume @DEFAULT_SINK@ {self.vol_level}% >/dev/null 2>&1; amixer sset Master unmute >/dev/null 2>&1; amixer sset Master {self.vol_level}% >/dev/null 2>&1 &")
        self.show_volume_osd()

    def show_volume_osd(self):
        if getattr(self, "_osd_after", None):
            self.root.after_cancel(self._osd_after)
        win = getattr(self, "_osd_win", None)
        if not win or not win.winfo_exists():
            win = tk.Toplevel(self.root)
            self._osd_win = win
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.configure(bg="#111827", bd=2, relief=tk.RIDGE)
            w, h = 260, 75
            x = (self.root.winfo_width() - w) // 2
            y = 45
            win.geometry(f"{w}x{h}+{x}+{y}")
            self._osd_lbl = tk.Label(win, font=("Arial", 11, "bold"), bg="#111827", fg="#38bdf8")
            self._osd_lbl.pack(pady=(10, 4))
            self._osd_bar = ttk.Progressbar(win, maximum=100, length=210)
            self._osd_bar.pack(pady=(0, 10))
        win.attributes("-alpha", 0.95)
        if self.vol_muted or self.vol_level == 0:
            self._osd_lbl.config(text="🔇 Звук выключен (0%)", fg="#f87171")
            self._osd_bar["value"] = 0
        else:
            ico = "🔊" if self.vol_level > 50 else "🔉"
            self._osd_lbl.config(text=f"{ico} Громкость: {self.vol_level}%", fg="#38bdf8")
            self._osd_bar["value"] = self.vol_level
        self._osd_after = self.root.after(1200, lambda: self._fade_osd(0.95))

    def _fade_osd(self, alpha):
        win = getattr(self, "_osd_win", None)
        if not win or not win.winfo_exists():
            return
        if alpha > 0.1:
            win.attributes("-alpha", alpha)
            self._osd_after = self.root.after(40, lambda: self._fade_osd(alpha - 0.12))
        else:
            win.destroy()

    def toggle_keyboard_layout(self):
        self.current_lang = "RU" if self.current_lang == "EN" else "EN"
        self.lang_btn.config(text=self.current_lang)
        if os.name != "nt":
            layout = "ru,us" if self.current_lang == "RU" else "us,ru"
            if shutil.which("setxkbmap"):
                subprocess.Popen(["setxkbmap", "-layout", layout, "-option", "grp:alt_shift_toggle,grp:ctrl_shift_toggle"])

    def update_clock(self):
        text = datetime.now().strftime("%H:%M\n%d.%m.%Y")
        if self.clock_label["text"] != text:
            self.clock_label.config(text=text)
        self.root.after(1000, self.update_clock)

    def add_window_to_taskbar(self, title, win):
        btn = self.button(self.window_bar, title[:16], lambda w=win: self.window_manager.toggle_window(w))
        btn.pack(side=tk.LEFT, padx=2, ipady=5)
        self.open_windows.append((win, btn))

    def remove_window_from_taskbar(self, win):
        for w, b in self.open_windows:
            if w == win:
                b.destroy()
                self.open_windows.remove((w, b))
                break

    def raise_window(self, win):
        if isinstance(win, tk.Toplevel):
            win.skyos_app.restore()
        else:
            self.window_manager.toggle_window(win)

    def stop_cameras(self):
        for win, _ in self.open_windows:
            app = getattr(win, "skyos_app", None)
            if isinstance(app, CameraApp):
                app.stop_event.set()
                if hasattr(app, "worker"):
                    app.worker.join(timeout=1)

    def restart(self):
        if messagebox.askokcancel('Перезагрузка', 'Перезагрузить SkyOS?'):
            self.stop_cameras()
            self.save_settings()
            self.save_exclusions()
            argv = [sys.executable] + ([] if getattr(sys, "frozen", False) else [str(Path(__file__).resolve())])
            subprocess.Popen(argv + ["--restarted"])
            self.root.destroy()
            sys.exit(0)

    def shutdown(self):
        if messagebox.askokcancel("Завершение работы", "Вы действительно хотите выйти из SkyOS?"):
            play_sound("shutdown")
            
            # Завершаем все дочерние процессы (например, браузер, .exe приложения)
            for proc in list(self.child_processes):
                try:
                    if proc.poll() is None:  # процесс ещё жив
                        proc.terminate()
                        proc.wait(timeout=2)
                except:
                    pass
            
            # Закрываем все окна SkyOS, которые могут иметь свои процессы
            self.stop_cameras()
            for win, _ in list(self.open_windows):
                if isinstance(win, dict) and 'browser_app' in win:
                    win['browser_app'].close()
                elif isinstance(win, tk.Toplevel):
                    win.skyos_app.close()
            
            self.save_settings()
            self.save_exclusions()
            self.root.quit()
            self.root.destroy()
            sys.exit()

    # ---------- Запуск приложений ----------
    def run_autostart_apps(self):
        for p in getattr(self, "autostart_apps", []):
            if os.path.exists(p):
                try: self.file_association_manager.open_file(p)
                except: pass

    def open_file_manager(self, path=None):
        FileManagerApp(self, path)

    def open_terminal(self):
        TerminalApp(self)

    def open_calculator(self):
        CalculatorApp(self)

    def open_editor(self, path=None):
        EditorApp(self, path)

    def open_image_viewer(self, path=None):
        ImageViewerApp(self, path)

    def open_media_player(self, filepath=None):
        if self.VLC_PATH is None and os.name != "nt":
            messagebox.showerror("VLC", "Установите пакеты vlc и python3-vlc.")
            return
        if self.VLC_PATH is None:
            if messagebox.askyesno("VLC не найден", 
                                "Для работы медиаплеера требуется VLC.\nУстановить сейчас?"):
                self.VLC_PATH = check_and_install_vlc(self.root)
                if not self.VLC_PATH:
                    messagebox.showerror("Ошибка", "VLC не установлен. Медиаплеер недоступен.")
                    return
            else:
                return
        MediaPlayerApp(self, filepath)

    def open_browser(self, url=None):
        try:
            if self.browser_instance is None:
                self.browser_instance = Firefox(self)
            self.browser_instance.open(url)
        except (OSError, ValueError) as error:
            messagebox.showerror("Firefox", str(error), parent=self.root)

    def open_bt_manager(self):
        if os.name == "nt":
            os.startfile("ms-settings:bluetooth")
            return
        if not shutil.which("bluetoothctl"):
            messagebox.showerror("Bluetooth", "Установите пакет bluez.")
            return
        BluetoothWindow(self)

    def open_stasya(self):
        for win, _ in self.open_windows:
            if isinstance(getattr(win, "skyos_app", None), StasyaWindow):
                self.raise_window(win)
                return
        StasyaWindow(self)

    def launch_native(self, path=None, admin=False):
        if not path:
            path = filedialog.askopenfilename(parent=self.root, initialdir=self.DOWNLOADS_DIR,
                                              title="Выберите исполняемый файл")
        if not path:
            return
        try:
            target = Path(path).resolve(strict=True)
            if not target.is_file() or not os.access(target, os.X_OK):
                raise ValueError("Файл должен быть исполняемым.")
            if os.name == "nt" and (target.suffix.lower() != ".exe" or admin):
                raise ValueError("Административный запуск доступен в Debian. Для Windows выберите .exe.")
            if admin:
                with target.open("rb") as stream:
                    if stream.read(4) != b"\x7fELF":
                        raise ValueError("Для запуска от администратора выберите нативную программу Linux (ELF).")
                if not Path("/usr/bin/pkexec").is_file():
                    raise ValueError("Установите пакеты pkexec и lxpolkit.")
                if not messagebox.askyesno("Права администратора",
                                           f"Запустить с правами root?\n\n{target}\n\n"
                                           "Разрешайте запуск только доверенных программ. "
                                           "Система запросит подтверждение прав.", parent=self.root):
                    return
            command = ["/usr/bin/pkexec", str(target)] if admin else [str(target)]
            process = subprocess.Popen(command, cwd="/" if admin else target.parent,
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.root.after(300, self.check_native, process, target.name)
        except (OSError, ValueError) as error:
            messagebox.showerror("Запуск приложения", str(error), parent=self.root)

    def check_native(self, process, name):
        code = process.poll()
        if code is None:
            self.root.after(1000, self.check_native, process, name)
        elif code:
            reason = {126: "Запуск отменён", 127: "Проверьте права и настройки Polkit"}.get(code, f"Код выхода {code}")
            self.notify(name, reason, "Запуск приложения")

    def open_weather(self):
        self.open_browser("https://skyweather-nnke.onrender.com")

    def open_download_manager(self):
        DownloadManagerApp(self)

    def open_app_store(self):
        AppStoreApp(self)

    def open_skylauncher(self, package=None):
        if not sys.platform.startswith("linux") or platform.machine().lower() not in ("x86_64", "amd64"):
            messagebox.showinfo("SkyLauncher", "Эта сборка предназначена для SkyOS на Debian x64.")
            return
        if sys.version_info < (3, 11):
            messagebox.showerror("SkyLauncher", "Нужен Python 3.11 или новее.")
            return
        if self.skylauncher_busy:
            self.notify("SkyLauncher", "Установка уже идёт", "Игры")
            return
        if self.skylauncher_process and self.skylauncher_process.poll() is None:
            if shutil.which("wmctrl"):
                subprocess.Popen(["wmctrl", "-a", "SkyLauncher"], stderr=subprocess.DEVNULL)
            return
        self.skylauncher_busy = True
        self.notify("SkyLauncher", "Подготовка лаунчера…", "Игры")

        def worker():
            try:
                entry = install_skylauncher(self.APPS_DIR, package)
            except Exception as error:
                self.post_ui(self._skylauncher_error, str(error))
            else:
                self.post_ui(self._launch_skylauncher, entry)

        threading.Thread(target=worker, daemon=True, name="SkyLauncherInstall").start()

    def _skylauncher_error(self, message):
        self.skylauncher_busy = False
        messagebox.showerror("SkyLauncher", message, parent=self.root)

    def _launch_skylauncher(self, entry):
        self.skylauncher_busy = False
        log = Path(self.APPS_DIR) / "SkyLauncher" / "launcher.log"
        try:
            with log.open("wb") as output:
                proc = subprocess.Popen(
                    [sys.executable, "-I", "-B", str(entry)], cwd=entry.parent,
                    stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
        except OSError as error:
            self._skylauncher_error(str(error))
            return
        self.skylauncher_process = proc
        self.register_process(proc)

        def watch():
            code = proc.poll()
            if code is None:
                self.root.after(500, watch)
                return
            self.unregister_process(proc)
            self.skylauncher_process = None
            if code:
                self._skylauncher_error(f"Лаунчер завершился с кодом {code}. Журнал: {log}")

        watch()

    def open_exe_launcher(self, filepath=None):
        """Запускает лаунчер .exe файлов. Если передан filepath, сразу запускает этот файл."""
        if filepath and os.name != "nt" and Path(filepath).name.lower() == "skylauncher.exe":
            self.open_skylauncher()
            return
        ExeLauncherApp(self, filepath)

    def open_antivirus(self):
        AntivirusApp(self)

    def open_task_manager(self):
        TaskManagerApp(self)

    def open_vpn(self):
        VPNApp(self)

    def open_clock(self):
        ClockApp(self)

    def open_camera(self):
        CameraApp(self)

    def open_recorder(self):
        RecorderApp(self)

    def open_trash_manager(self):
        TrashManagerApp(self)

    def open_calendar(self):
        CalendarApp(self)

    def open_paint(self):
        PaintApp(self)

    def open_installer(self):
        if os.name == "nt":
            messagebox.showinfo("Установщик", "Доступно только при загрузке с SkyOS Live-ISO!"); return
        w = tk.Toplevel(self.root); w.title("Установка SkyOS на диск"); w.geometry("460x320"); w.configure(bg=self.COLORS["bg"]); w.attributes("-topmost", True)
        tk.Label(w, text="Выберите целевой диск (ВНИМАНИЕ: данные на нём будут очищены!):", bg=self.COLORS["bg"], fg=self.COLORS["fg"]).pack(pady=8)
        lb = tk.Listbox(w, bg=self.COLORS["entry_bg"], fg=self.COLORS["fg"]); lb.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        disks = [l for l in subprocess.check_output(["lsblk", "-dno", "NAME,SIZE,MODEL"], text=True).splitlines() if not l.startswith(("loop", "sr"))]
        for d in disks: lb.insert(tk.END, f"/dev/{d}")
        def do_inst():
            if not lb.curselection(): return
            dev = lb.get(lb.curselection()[0]).split()[0]
            if messagebox.askyesno("Подтверждение", f"Записать SkyOS на {dev}? Все данные на {dev} удалятся!", parent=w):
                src = subprocess.getoutput("findmnt -no SOURCE /run/live/medium | sed 's/[0-9]*$//'").strip() or "/dev/sr0"
                cmd = f"sudo dd if={src} of={dev} bs=4M status=progress && sync && (echo -e 'n\\np\\n3\\n\\n\\nw' | sudo fdisk {dev}; sudo partprobe {dev}; sudo mkfs.ext4 -F -L persistence {dev}3; sudo mkdir -p /tmp/pm; sudo mount {dev}3 /tmp/pm; echo '/ union' | sudo tee /tmp/pm/persistence.conf; sudo umount /tmp/pm)"
                os.system(f"xterm -e '{cmd}' || bash -c '{cmd}' &")
                messagebox.showinfo("Установка", f"Запись образа на {dev} запущена в фоне!", parent=w); w.destroy()
        tk.Button(w, text="🚀 Установить на выбранный диск", command=do_inst, bg=self.COLORS["button_bg"], fg=self.COLORS["button_fg"]).pack(pady=10)
    def open_settings(self):
        SettingsApp(self)

    def open_file_search(self):
        FileSearchApp(self)

    def open_system_monitor(self):
        SystemMonitorApp(self)

    def open_about(self):
        AboutApp(self)


# ==================== Базовое окно приложения ====================
class DesktopIcon:
    def __init__(self, desktop, name, image, action, path):
        self.desktop = desktop
        self.canvas = desktop.desktop_canvas
        self.name, self.open_action = name, action
        self.full_path, self.is_system = path, path is None
        self.tag = f"shortcut{id(self)}"
        self.x = self.y = 0
        self.selected = False
        self.bg = self.canvas.create_rectangle(0, 0, 108, 96, fill="", outline="", tags=self.tag)
        icon = desktop.icon(image, 46)
        if icon:
            self.canvas.create_image(54, 35, image=icon, tags=self.tag)
        else:
            self.canvas.create_text(54, 35, text="◆", fill="#b9dfff", font=("Arial", 24), tags=self.tag)
        label = name if len(name) <= 15 else name[:12] + "…"
        for y, color in [(77, "#07101d"), (76, "#ffffff")]:
            self.canvas.create_text(54, y, text=label, font=("Arial", 9, "bold"), fill=color, tags=self.tag)
        for event, handler in (("<Button-1>", desktop.start_drag), ("<B1-Motion>", desktop.on_drag),
                               ("<ButtonRelease-1>", desktop.stop_drag), ("<Button-3>", desktop.show_icon_context_menu)):
            self.canvas.tag_bind(self.tag, event, lambda e, fn=handler: fn(e, self))
        self.canvas.tag_bind(self.tag, "<Double-Button-1>", lambda e: self.open_action())

    def place(self, x, y):
        x = max(0, min(x, self.canvas.winfo_width() - 108))
        y = max(0, min(y, self.canvas.winfo_height() - 96))
        self.canvas.move(self.tag, x - self.x, y - self.y)
        self.x, self.y = x, y

    def select(self, selected):
        self.selected = selected
        self.canvas.itemconfigure(self.bg, fill="#233d5b" if selected else "")

    def destroy(self):
        self.canvas.delete(self.tag)


class AppWindow:
    def __init__(self, parent, title, w=600, h=400, resizable=(True, True)):
        self.parent = parent
        self.win = tk.Toplevel(parent.root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.skyos_app = self
        self.win.title(title)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self._on_destroy, add="+")
        self.win.bind("<Button-1>", self.activate, add="+")
        self.win.configure(bg="#425870", padx=1, pady=1)
        self.resizable = resizable
        self.normal_geometry = None
        self.motion = None
        self.closing = False
        self.minimized = False
        self.header = tk.Frame(self.win, bg=parent.COLORS["button_bg"], height=48)
        self.header.pack(fill=tk.X)
        self.header.pack_propagate(False)
        icon = {"Файловый менеджер": "folder", "Терминал": "terminal", "Камера": "photos",
                "Настройки": "settings", "Текстовый редактор": "editor", "Калькулятор": "calc",
                "Системный монитор": "monitor", "Часы": "clock"}.get(title, "start")
        self.caption = tk.Label(self.header, image=parent.icon(icon, 22), compound="left",
                                text="  " + title, fg=parent.COLORS["fg"], bg=self.header["bg"],
                                font=("Arial", 10, "bold"), anchor="w")
        self.caption.pack(side=tk.LEFT, padx=14, fill=tk.Y)
        for widget in (self.header, self.caption):
            widget.bind("<ButtonPress-1>", self.begin_drag)
            widget.bind("<B1-Motion>", self.drag)
            widget.bind("<Double-Button-1>", self.maximize)
        for name, action, label in (("close", self.close, "×"), ("max", self.maximize, "□"),
                                    ("min", self.minimize, "−")):
            if name == "max" and not all(resizable):
                continue
            btn = parent.button(self.header, "", action, name, 32, bg=self.header["bg"])
            if not btn["image"]:
                btn.configure(text=label)
            btn.pack(side=tk.RIGHT, padx=6, pady=5)
            if name == "max":
                self.max_button = btn
        self.body = tk.Frame(self.win, bg=parent.COLORS["bg"])
        self.body.pack(fill=tk.BOTH, expand=True)
        if any(resizable):
            self.grip = tk.Label(self.win, text="◢", font=("Arial", 8), fg="#8fa7c1",
                                 bg=parent.COLORS["bg"], cursor="size_nw_se" if os.name == "nt" else "bottom_right_corner")
            self.grip.place(relx=1, rely=1, anchor="se")
            self.grip.bind("<B1-Motion>", self.resize)
        parent.add_window_to_taskbar(title, self.win)
        self.center_window(w, h)
        self.win.deiconify()
        self.activate()
        self.animate(-10)
        self.bg = parent.COLORS["bg"]
        self.fg = parent.COLORS["fg"]
        self.button_bg = parent.COLORS["button_bg"]
        self.button_fg = parent.COLORS["button_fg"]
        self.entry_bg = parent.COLORS["entry_bg"]
        self.style = ttk.Style()
        self.style.theme_use('clam')
        self.style.configure(".", background=self.bg, foreground=self.fg, fieldbackground=self.entry_bg,
                             bordercolor=self.button_bg, lightcolor=self.button_bg, darkcolor=self.button_bg)
        self.style.configure("TEntry", insertcolor=self.fg, padding=4)
        self.style.configure("TNotebook.Tab", padding=(6, 5))
        self.style.map("TNotebook.Tab", background=[("selected", parent.COLORS["select_bg"])])
        self.style.configure('TButton', background=self.button_bg, foreground=self.button_fg)
        self.style.map('TButton', background=[('active', parent.COLORS["select_bg"])])
        self.style.configure('TLabel', background=self.bg, foreground=self.fg)
        self.style.configure('TFrame', background=self.bg)
        self.style.configure('Treeview', borderwidth=0, background=parent.COLORS.get("tree_bg", self.bg),
                             foreground=parent.COLORS.get("tree_fg", self.fg), fieldbackground=parent.COLORS.get("tree_bg", self.bg))
        self.style.map('Treeview', background=[('selected', parent.COLORS["select_bg"])])

    def _on_destroy(self, event):
        if event.widget is self.win:
            if self.motion:
                self.win.after_cancel(self.motion)
            self.parent.remove_window_from_taskbar(self.win)

    def post_ui(self, callback, *args):
        def dispatch():
            if self.win.winfo_exists():
                callback(*args)
        self.parent.post_ui(dispatch)

    def set_title(self, title):
        self.win.title(title)
        self.caption.configure(text="  " + title)

    def desktop_bounds(self):
        canvas = self.parent.desktop_canvas
        return canvas.winfo_rootx(), canvas.winfo_rooty(), canvas.winfo_width(), canvas.winfo_height()

    def center_window(self, width, height):
        x, y, w, h = self.desktop_bounds()
        width, height = min(w, width), min(h, height)
        self.win.geometry(f"{width}x{height}+{x + (w - width)//2}+{y + (h - height)//2}")

    def activate(self, event=None):
        self.parent.hide_start_menu()
        self.win.lift()
        for win, button in self.parent.open_windows:
            button.config(bg=self.parent.COLORS["select_bg" if win is self.win else "button_bg"])
        if event is None:
            self.win.focus_force()

    def fit_desktop(self):
        x, y, w, h = self.desktop_bounds()
        if self.normal_geometry:
            self.win.geometry(f"{w}x{h}+{x}+{y}")
        else:
            width, height = min(w, self.win.winfo_width()), min(h, self.win.winfo_height())
            left = max(x, min(self.win.winfo_x(), x + w - width))
            top = max(y, min(self.win.winfo_y(), y + h - height))
            self.win.geometry(f"{width}x{height}+{left}+{top}")

    def begin_drag(self, event):
        self.cancel_motion()
        self.drag_origin = event.x_root - self.win.winfo_x(), event.y_root - self.win.winfo_y()

    def drag(self, event):
        if self.normal_geometry:
            return
        x, y, w, h = self.desktop_bounds()
        left = max(x, min(event.x_root - self.drag_origin[0], x + w - 130))
        top = max(y, min(event.y_root - self.drag_origin[1], y + h - 48))
        self.win.geometry(f"+{left}+{top}")

    def resize(self, event):
        if self.normal_geometry:
            return
        x, y, w, h = self.desktop_bounds()
        left, top = self.win.winfo_x(), self.win.winfo_y()
        width = min(x + w - left, max(320, event.x_root - left)) if self.resizable[0] else self.win.winfo_width()
        height = min(y + h - top, max(180, event.y_root - top)) if self.resizable[1] else self.win.winfo_height()
        self.win.geometry(f"{width}x{height}")

    def maximize(self, event=None):
        if not all(self.resizable):
            return
        self.cancel_motion()
        if self.normal_geometry:
            self.win.geometry(self.normal_geometry)
            self.normal_geometry = None
            self.grip.place(relx=1, rely=1, anchor="se")
        else:
            self.normal_geometry = self.win.geometry()
            self.grip.place_forget()
            self.fit_desktop()
        self.max_button.configure(image=self.parent.icon("restore" if self.normal_geometry else "max", 32))

    def cancel_motion(self):
        if self.motion:
            self.win.after_cancel(self.motion)
            self.motion = None
            self.win.geometry(self.motion_origin)

    def animate(self, distance, finish=None):
        self.cancel_motion()
        if not self.parent.animations_enabled or self.normal_geometry:
            if finish:
                finish()
            return
        self.win.update_idletasks()
        self.motion_origin = self.win.geometry()
        x, y = self.win.winfo_x(), self.win.winfo_y()

        def move(step):
            if step == 5:
                self.motion = None
                self.win.geometry(self.motion_origin)
                if finish:
                    finish()
                return
            offset = distance * (step if finish else 5 - step) // 5
            self.win.geometry(f"+{x}+{max(0, y + offset)}")
            self.motion = self.win.after(16, move, step + 1)

        move(0)

    def minimize(self):
        if not self.minimized and not self.closing:
            self.minimized = True
            self.animate(22, self.win.withdraw)
            for win, button in self.parent.open_windows:
                if win is self.win:
                    button.config(bg=self.button_bg)

    def restore(self):
        if self.closing:
            return
        if self.minimized:
            self.minimized = False
            self.cancel_motion()
            self.win.deiconify()
            self.animate(12)
        self.activate()

    def close(self):
        if self.closing:
            return
        self.closing = True
        self.parent.remove_window_from_taskbar(self.win)
        if self.minimized:
            self.win.destroy()
        else:
            self.animate(10, self.win.destroy)


# ==================== Файловый менеджер ====================
class FileManagerApp(AppWindow):
    def __init__(self, parent, path=None):
        super().__init__(parent, "Файловый менеджер", 800, 510)

        self.current_dir = path if (path and os.path.isdir(path)) else parent.USER_ROOT
        self.history = [self.current_dir]
        self.history_index = 0
        self.clipboard = parent.clipboard
        self.drag_start = None
        self.drag_item = None
        self.drag_source = None
        self.drag_threshold = 5
        self.create_widgets()
        self.refresh_list()

    def create_widgets(self):
        toolbar = ttk.Frame(self.body)
        toolbar.pack(fill=tk.X, padx=2, pady=2)
        self.btn_back = ttk.Button(toolbar, text="←", command=self.go_back, state='disabled')
        self.btn_back.pack(side=tk.LEFT, padx=2)
        self.btn_forward = ttk.Button(toolbar, text="→", command=self.go_forward, state='disabled')
        self.btn_forward.pack(side=tk.LEFT, padx=2)
        self.btn_up = ttk.Button(toolbar, text="↑", command=self.go_up)
        self.btn_up.pack(side=tk.LEFT, padx=2)
        self.btn_refresh = ttk.Button(toolbar, text="⟳", command=self.refresh_list)
        self.btn_refresh.pack(side=tk.LEFT, padx=2)
        self.address_var = tk.StringVar()
        self.address_entry = ttk.Entry(toolbar, textvariable=self.address_var)
        self.address_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        self.address_entry.bind("<Return>", self.navigate_to_address)
        self.btn_go = ttk.Button(toolbar, text="Перейти", command=self.navigate_to_address)
        self.btn_go.pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="💾 Диски/USB", command=self.open_drives_menu).pack(side=tk.LEFT, padx=2)
        self.ops = ops = ttk.Frame(self.body)
        ops.pack(fill=tk.X, pady=2)
        for txt, cmd in [("Копировать", self.copy_files), ("Вырезать", self.cut_files), ("Вставить", self.paste_files),
                         ("Удалить", self.delete_files), ("Переименовать", self.rename_file), ("Свойства", self.show_properties),
                         ("Новая папка", self.new_folder), ("Новый текст", self.new_text_file)]:
            ttk.Button(ops, text=txt, command=cmd).pack(side=tk.LEFT, padx=2)
        self.tree_frame = ttk.Frame(self.body)
        self.home = tk.Frame(self.tree_frame, bg=self.bg)
        self.details = ttk.Frame(self.tree_frame)
        self.home.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="folder")
        tk.Label(self.home, text="Папки", bg=self.bg, fg=self.fg,
                 font=("Arial", 12, "bold")).grid(row=0, column=0, sticky="w", padx=12, pady=12)
        self.parent.button(self.home, "Подробный список", self.show_details).grid(
            row=0, column=2, columnspan=2, sticky="e", padx=12)
        quick = [*self.parent.folders(), ("Рабочий стол", "computer", self.parent.DESKTOP_DIR),
                 ("Корзина", "trash", self.parent.TRASH_DIR)]
        for idx, (title, icon, path) in enumerate(quick):
            self.parent.button(self.home, title, lambda p=path: self.jump_to(p), icon, 40,
                               compound="top", bg=self.bg).grid(
                row=1 + idx // 4, column=idx % 4, sticky="nsew", pady=6, ipady=12)
        sidebar = tk.Frame(self.tree_frame, bg=self.bg)
        sidebar.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 8))
        self.sidebar_buttons = {}
        for label, icon, path in [("Файлы", "folder", self.parent.USER_ROOT), *self.parent.folders(),
                                  ("Корзина", "trash", self.parent.TRASH_DIR)]:
            button = self.parent.button(sidebar, "  " + label, lambda p=path: self.jump_to(p), icon, 20,
                                        anchor="w", bg=self.bg)
            button.pack(fill=tk.X, ipady=6, ipadx=6)
            self.sidebar_buttons[path] = button
        self.style.configure("Treeview", rowheight=32)
        self.style.configure("Treeview.Heading", background=self.button_bg, foreground=self.fg, relief="flat")
        self.style.configure("Nav.TButton", width=3, padding=5)
        for button in (self.btn_back, self.btn_forward, self.btn_up, self.btn_refresh):
            button.configure(style="Nav.TButton")
        self.tree_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.tree = ttk.Treeview(self.details, columns=("size", "modified", "type"), show="tree headings")
        self.tree.heading("#0", text="Имя")
        self.tree.heading("size", text="Размер")
        self.tree.heading("modified", text="Дата изменения")
        self.tree.heading("type", text="Тип")
        self.tree.column("#0", width=200)

        self.tree.column("size", width=78, anchor=tk.E)

        self.tree.column("modified", width=135)

        self.tree.column("type", width=72)

        vsb = ttk.Scrollbar(self.details, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<Button-1>", self.on_tree_button_press)
        self.tree.bind("<B1-Motion>", self.on_tree_motion)
        self.tree.bind("<ButtonRelease-1>", self.on_tree_release)
        self.tree.bind("<Double-Button-1>", self.on_item_double_click)
        self.tree.bind("<Button-3>", self.show_file_context_menu)
        self.status_bar = ttk.Label(self.body, text="", anchor=tk.W)
        self.status_bar.pack(side=tk.BOTTOM, fill=tk.X)

    def open_drives_menu(self):
        m = tk.Menu(self.win, tearoff=0, bg=self.bg, fg=self.fg)
        m.add_command(label="🏠 Папка SkyOS", command=lambda: self.jump_to(self.parent.SKYOS_ROOT))
        if os.name != "nt":
            m.add_command(label="🔌 Подключить несмонтированные USB/Диски", command=self.mount_all_usb)
        for base in ("/media", "/mnt", "/run/media"):
            if os.path.isdir(base):
                for root, dirs, _ in os.walk(base):
                    for d in dirs:
                        full = os.path.join(root, d)
                        m.add_command(label=f"💾 {d} ({full})", command=lambda p=full: self.jump_to(p))
        m.post(self.win.winfo_pointerx(), self.win.winfo_pointery())
    def mount_all_usb(self):
        def mount():
            try:
                out = subprocess.check_output(
                    ["lsblk", "-rno", "NAME,TYPE,MOUNTPOINT"], text=True, timeout=10)
                count = 0
                for line in out.splitlines():
                    parts = line.split()
                    if len(parts) == 2 and parts[1] == "part":
                        result = subprocess.run(["udisksctl", "mount", "-b", f"/dev/{parts[0]}"],
                                                capture_output=True, timeout=20)
                        count += result.returncode == 0
                self.post_ui(messagebox.showinfo, "Диски", f"Подключено разделов: {count}")
            except (OSError, subprocess.SubprocessError) as error:
                self.post_ui(messagebox.showerror, "Диски", str(error))
        threading.Thread(target=mount, daemon=True).start()
    def jump_to(self, p):
        self.current_dir = p; self.add_to_history(p); self.refresh_list()
    def new_text_file(self):
        name = simpledialog.askstring("Новый текст", "Имя файла (без расширения):")
        if name and Path(name).name == name and name not in (".", ".."):
            if not name.endswith('.txt'):
                name += '.txt'
            path = os.path.join(self.current_dir, name)
            try:
                with open(path, "x", encoding="utf-8") as f:
                    f.write("")
                self.refresh_list()
                play_sound("success")
            except Exception as e:
                play_sound("error")
                messagebox.showerror("Ошибка", f"Не удалось создать файл: {e}")

    def on_tree_button_press(self, e):
        item = self.tree.identify_row(e.y)
        if item:
            self.drag_start = (e.x_root, e.y_root)
            self.drag_item = item
            self.drag_source = self.current_dir
        else:
            self.drag_start = None
            self.drag_item = None

    def on_tree_motion(self, e):
        if self.drag_start and self.drag_item:
            dx = abs(e.x_root - self.drag_start[0])
            dy = abs(e.y_root - self.drag_start[1])
            if dx > self.drag_threshold or dy > self.drag_threshold:
                pass

    def verify_user_passwords(self, source_user, target_user):
        """Запрашивает пароли двух пользователей и проверяет их."""
        dialog = tk.Toplevel(self.win)
        dialog.title("Подтверждение")
        dialog.geometry("350x250")
        dialog.configure(bg=self.bg)
        dialog.transient(self.win)
        dialog.grab_set()

        tk.Label(dialog, text=f"Введите пароль пользователя {source_user}:", bg=self.bg, fg=self.fg).pack(pady=5)
        entry_src = tk.Entry(dialog, show="*", bg=self.entry_bg, fg=self.fg)
        entry_src.pack(pady=5)

        tk.Label(dialog, text=f"Введите пароль пользователя {target_user}:", bg=self.bg, fg=self.fg).pack(pady=5)
        entry_tgt = tk.Entry(dialog, show="*", bg=self.entry_bg, fg=self.fg)
        entry_tgt.pack(pady=5)

        result = [False]

        def on_submit():
            src_pw = entry_src.get()
            tgt_pw = entry_tgt.get()
            # Проверяем пароли
            if (self.parent.users.get(source_user) == hash_password(src_pw) and
                self.parent.users.get(target_user) == hash_password(tgt_pw)):
                result[0] = True
                dialog.destroy()
            else:
                messagebox.showerror("Ошибка", "Неверный пароль одного из пользователей", parent=dialog)

        tk.Button(dialog, text="Подтвердить", command=on_submit, bg=self.button_bg, fg=self.button_fg).pack(pady=10)
        tk.Button(dialog, text="Отмена", command=dialog.destroy, bg=self.button_bg, fg=self.button_fg).pack()

        dialog.wait_window()
        return result[0]

    def on_tree_release(self, e):
        if not self.drag_item or not self.drag_start:
            self.drag_item = None
            self.drag_start = None
            return
        dx = abs(e.x_root - self.drag_start[0])
        dy = abs(e.y_root - self.drag_start[1])
        if dx <= self.drag_threshold and dy <= self.drag_threshold:
            self.drag_item = None
            self.drag_start = None
            return
        target = self.tree.identify_row(e.y)
        if target:
            tname = self.tree.item(target, "text")
            tpath = os.path.join(self.current_dir, tname)
            if os.path.isdir(tpath):
                sname = self.tree.item(self.drag_item, "text")
                spath = os.path.join(self.drag_source, sname)
                dpath = os.path.join(tpath, sname)
                if spath == tpath or os.path.lexists(dpath):
                    self.drag_item = self.drag_start = None
                    return
                try:
                    shutil.move(spath, dpath)
                    self.refresh_list()
                    play_sound("success")
                except Exception as ex:
                    play_sound("error")
                    messagebox.showerror("Ошибка", f"Не удалось переместить: {ex}")
        self.drag_item = None
        self.drag_start = None

    def show_details(self):
        self.home.pack_forget()
        self.ops.pack(before=self.tree_frame, fill=tk.X, pady=2)
        self.details.pack(fill=tk.BOTH, expand=True)
        self.address_var.set(self.current_dir)

    def refresh_list(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        try:
            items = os.listdir(self.current_dir)
            names = {Path(path).name: icon for _, icon, path in self.parent.folders()}
            names.update({"Trash": "trash", "Desktop": "computer"})

            for name in sorted(items, key=lambda n: (not os.path.isdir(os.path.join(self.current_dir, n)), n.casefold())):
                fp = os.path.join(self.current_dir, name)
                try:
                    stat = os.stat(fp)
                except OSError:
                    continue
                is_dir = os.path.isdir(fp)
                mod = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")
                kind = "Папка" if is_dir else os.path.splitext(name)[1].lower() or "Файл"
                size = "" if is_dir else self.format_size(stat.st_size)
                image = "editor"
                if is_dir:
                    image = names.get(name, "folder") if self.current_dir == self.parent.USER_ROOT else "folder"
                icon = self.parent.icon(image, 20)
                self.tree.insert("", tk.END, text=name, image=icon or "", values=(size, mod, kind))
            self.address_var.set(self.current_dir)
            self.update_status()
            for path, button in self.sidebar_buttons.items():
                button.config(bg=self.button_bg if path == self.current_dir else self.bg)
            if self.current_dir == self.parent.USER_ROOT:
                self.ops.pack_forget()
                self.details.pack_forget()
                self.home.pack(fill=tk.BOTH, expand=True)
                self.address_var.set("Домашняя папка")
            else:
                self.show_details()
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось прочитать директорию: {e}")

    def format_size(self, sz):
        for u in ['Б', 'КБ', 'МБ', 'ГБ']:
            if sz < 1024.0:
                return f"{sz:.1f} {u}"
            sz /= 1024.0
        return f"{sz:.1f} ТБ"

    def update_status(self):
        cnt = len(self.tree.get_children())
        self.status_bar.config(text=f"Элементов: {cnt}")

    def go_home(self):
        self.jump_to(self.parent.USER_ROOT)

    def navigate_to_address(self, e=None):

        path = self.address_var.get().strip()
        if path == "Домашняя папка":
            path = self.parent.USER_ROOT
        if (path.startswith('"') and path.endswith('"')) or (path.startswith("'") and path.endswith("'")):
            path = path[1:-1]
        if os.path.isdir(path):
            self.current_dir = path
            self.add_to_history(path)
            self.refresh_list()
        else:
            messagebox.showerror("Ошибка", "Некорректный путь или доступ запрещён.")

    def add_to_history(self, p):
        if self.history_index < len(self.history) - 1:
            self.history = self.history[:self.history_index + 1]
        self.history.append(p)
        self.history_index += 1
        self.update_nav_buttons()

    def go_back(self):
        if self.history_index > 0:
            self.history_index -= 1
            self.current_dir = self.history[self.history_index]
            self.refresh_list()
            self.update_nav_buttons()

    def go_forward(self):
        if self.history_index < len(self.history) - 1:
            self.history_index += 1
            self.current_dir = self.history[self.history_index]
            self.refresh_list()
            self.update_nav_buttons()

    def go_up(self):
        p = os.path.dirname(self.current_dir)
        if p and os.path.isdir(p):
            self.current_dir = p
            self.add_to_history(p)
            self.refresh_list()

    def update_nav_buttons(self):
        self.btn_back.config(state=tk.NORMAL if self.history_index > 0 else tk.DISABLED)
        self.btn_forward.config(state=tk.NORMAL if self.history_index < len(self.history) - 1 else tk.DISABLED)

    def get_selected_paths(self):
        sel = self.tree.selection()
        return [os.path.join(self.current_dir, self.tree.item(i, "text")) for i in sel]

    def on_item_double_click(self, e):
        paths = self.get_selected_paths()
        if not paths:
            return
        path = paths[0]
        if os.path.isdir(path):
            self.current_dir = path
            self.add_to_history(path)
            self.refresh_list()
        else:
            # Используем менеджер ассоциаций вместо прямого открытия
            self.parent.file_association_manager.open_file(path)

    def show_file_context_menu(self, e):
        row = self.tree.identify_row(e.y)
        if row and row not in self.tree.selection():
            self.tree.selection_set(row)
        sel = self.tree.selection()
        if not sel:
            return
        m = tk.Menu(self.win, tearoff=0, bg=self.bg, fg=self.fg)
        m.add_command(label="Открыть", command=lambda: self.on_item_double_click(None))
        paths = self.get_selected_paths()
        if len(paths) == 1:
            self.parent.native_actions(m, paths[0])
        m.add_command(label="Копировать", command=self.copy_files)
        m.add_command(label="Вырезать", command=self.cut_files)
        m.add_command(label="Удалить (в корзину)", command=self.delete_files)
        m.add_command(label="Переименовать", command=self.rename_file)
        if any(p.lower().endswith(".zip") for p in self.get_selected_paths()):
            m.add_command(label="📦 Извлечь сюда", command=self.extract_selected_zip)
        m.add_command(label="🗜️ Упаковать в ZIP", command=self.pack_selected_zip)
        m.add_separator()
        m.add_command(label="Свойства", command=self.show_properties)
        m.post(e.x_root, e.y_root)
        return "break"

    def pack_selected_zip(self):
        paths = self.get_selected_paths()
        if not paths: return
        name = simpledialog.askstring("Архивация", "Имя архива (без .zip):", initialvalue=os.path.basename(paths[0]))
        if not name: return
        out_zip = os.path.join(self.current_dir, name + ".zip")
        with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in paths:
                if os.path.isfile(p):
                    zf.write(p, os.path.basename(p))
                else:
                    for rd, _, fs in os.walk(p):
                        for f in fs:
                            fp = os.path.join(rd, f)
                            zf.write(fp, os.path.relpath(fp, os.path.dirname(p)))
        self.refresh_list(); play_sound("success")

    def extract_selected_zip(self):
        for p in self.get_selected_paths():
            if p.lower().endswith(".zip"):
                out = os.path.join(self.current_dir, os.path.splitext(os.path.basename(p))[0])
                try:
                    os.makedirs(out, exist_ok=False)
                    with zipfile.ZipFile(p, "r") as z:
                        z.extractall(out)
                except (OSError, zipfile.BadZipFile, RuntimeError) as error:
                    messagebox.showerror("Распаковка", str(error))
                    return
        self.refresh_list()
        play_sound("success")
    def copy_files(self):
        p = self.get_selected_paths()
        if p:
            self.parent.clipboard = (p[0], "copy")
            messagebox.showinfo("Копирование", "Файл скопирован в буфер обмена.")

    def cut_files(self):
        """Помечает выделенные файлы как вырезанные и копирует в буфер обмена."""
        paths = self.get_selected_paths()
        if not paths:
            return
        # Используем только первый выделенный файл (как в оригинале)
        src = paths[0]
        self.parent.clipboard = (src, "cut")
        messagebox.showinfo("Вырезание", f"Файл помечен для вырезания:\n{os.path.basename(src)}")

    def paste_files(self):
        """Вставляет файлы из буфера обмена в текущую директорию с проверкой прав."""
        if not self.parent.clipboard:
            return

        src, op = self.parent.clipboard
        dest_dir = self.current_dir

        # Проверяем, является ли исходный файл пользовательским (лежит в Users/имя/...)
        try:
            # Получаем относительный путь от корня SkyOS
            rel_path = os.path.relpath(src, self.parent.SKYOS_ROOT)
            parts = rel_path.split(os.sep)
            # Если первый компонент 'Users' и есть второй компонент (имя пользователя)
            if len(parts) > 1 and parts[0] == 'Users':
                src_user = parts[1]
            else:
                src_user = None
        except ValueError:
            src_user = None

        # Если исходный файл принадлежит другому пользователю, запрашиваем подтверждение
        if src_user and src_user != self.parent.current_user:
            # Запрашиваем пароли двух пользователей
            if not self.verify_user_passwords(src_user, self.parent.current_user):
                messagebox.showwarning("Отмена", "Операция отменена: неверные пароли или отказ пользователя.")
                return

        # Выполняем операцию копирования/перемещения
        try:
            if op == "copy":
                if os.path.isfile(src):
                    shutil.copy2(src, dest_dir)
                else:
                    # Копируем папку со всем содержимым
                    dst = os.path.join(dest_dir, os.path.basename(src))
                    shutil.copytree(src, dst)
            elif op == "cut":
                # Перемещаем файл/папку
                shutil.move(src, dest_dir)
            else:
                return

            # Очищаем буфер обмена только после успешной вставки
            self.parent.clipboard = None
            self.refresh_list()
            play_sound("success")
        except Exception as e:
            play_sound("error")
            messagebox.showerror("Ошибка", f"Не удалось выполнить операцию:\n{e}")

    def delete_files(self):
        paths = self.get_selected_paths()
        if not paths:
            return
        if messagebox.askyesno("Удаление", f"Переместить {len(paths)} элемент(ов) в корзину?"):
            trash = self.parent.TRASH_DIR
            for p in paths:
                base = os.path.basename(p)
                dest = os.path.join(trash, base)
                cnt = 1
                while os.path.exists(dest):
                    n, e = os.path.splitext(base)
                    dest = os.path.join(trash, f"{n}_{cnt}{e}")
                    cnt += 1
                try:
                    shutil.move(p, dest)
                except Exception as ex:
                    play_sound("error")
                    messagebox.showerror("Ошибка", f"Не удалось удалить {p}: {ex}")
            self.refresh_list()
            play_sound("success")

    def rename_file(self):
        paths = self.get_selected_paths()
        if len(paths) == 1:
            old = paths[0]
            old_name = os.path.basename(old)
            new_name = simpledialog.askstring("Переименовать", "Новое имя:", initialvalue=old_name)
            if new_name and Path(new_name).name == new_name and new_name not in (".", ".."):
                new = os.path.join(self.current_dir, new_name)
                try:
                    if os.path.lexists(new):
                        raise FileExistsError(new)
                    os.rename(old, new)
                    self.refresh_list()
                    play_sound("success")
                except Exception as e:
                    play_sound("error")
                    messagebox.showerror("Ошибка", f"Не удалось переименовать: {e}")

    def new_folder(self):
        name = simpledialog.askstring("Новая папка", "Имя папки:")
        if name and Path(name).name == name and name not in (".", ".."):
            path = os.path.join(self.current_dir, name)
            try:
                os.mkdir(path)
                self.refresh_list()
                play_sound("success")
            except Exception as e:
                play_sound("error")
                messagebox.showerror("Ошибка", f"Не удалось создать папку: {e}")

    def show_properties(self):
        paths = self.get_selected_paths()
        if len(paths) == 1:
            p = paths[0]
            st = os.stat(p)
            info = f"Имя: {os.path.basename(p)}\nПуть: {p}\nРазмер: {self.format_size(st.st_size)}\n"
            info += f"Создан: {datetime.fromtimestamp(st.st_ctime)}\n"
            info += f"Изменён: {datetime.fromtimestamp(st.st_mtime)}\n"
            info += f"Доступ: {datetime.fromtimestamp(st.st_atime)}"
            messagebox.showinfo("Свойства", info)


# ==================== Магазин приложений (GitHub) ====================
class AppStoreApp(AppWindow):
    def __init__(self, parent):
        super().__init__(parent, "Магазин приложений", 800, 600)
        self.repo_owner = "skytech-alt"
        self.repo_name = "SkyOS-market-of-exe"
        self.api_url = f"https://api.github.com/repos/{self.repo_owner}/{self.repo_name}/git/trees/main?recursive=1"
        self.install_dir = os.path.join(parent.APPS_DIR, "StoreApps")
        os.makedirs(self.install_dir, exist_ok=True)
        self.apps_list = []  # список словарей с информацией о файлах
        self.create_widgets()
        self.load_apps()

    def create_widgets(self):
        # Панель инструментов
        toolbar = ttk.Frame(self.body)
        toolbar.pack(fill=tk.X, padx=5, pady=5)

        ttk.Button(toolbar, text="Обновить", command=self.load_apps).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Установить", command=self.install_selected).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="🎮 SkyLauncher", command=self.parent.open_skylauncher).pack(side=tk.LEFT, padx=2)

        self.progress = ttk.Progressbar(toolbar, mode='indeterminate')
        self.progress.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

        # Список приложений
        columns = ("name", "size", "type")
        self.tree = ttk.Treeview(self.body, columns=columns, show="headings")
        self.tree.heading("name", text="Название")
        self.tree.heading("size", text="Размер")
        self.tree.heading("type", text="Тип")
        self.tree.column("name", width=300)
        self.tree.column("size", width=100)
        self.tree.column("type", width=100)

        vsb = ttk.Scrollbar(self.body, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5, pady=5)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        self.status = ttk.Label(self.body, text="Готов")
        self.status.pack(fill=tk.X)

    def load_apps(self):
        """Загружает список файлов из репозитория через GitHub API."""
        self.progress.start()
        self.status.config(text="Загрузка списка...")
        self.tree.delete(*self.tree.get_children())
        self.apps_list.clear()

        def fetch():
            try:
                import requests
                response = requests.get(self.api_url, timeout=10)
                if response.status_code == 200:
                    tree = response.json().get('tree', [])
                    files = []
                    for item in tree:
                        if item.get('type') == 'blob':
                            path = item['path']
                            name = os.path.basename(path)
                            if name.lower().endswith(('.exe', '.zip')):
                                raw_url = f"https://raw.githubusercontent.com/{self.repo_owner}/{self.repo_name}/main/{urllib.parse.quote(path)}"
                                files.append({
                                    'name': path,
                                    'size': item.get('size', 0),
                                    'download_url': raw_url,
                                    'type': 'exe' if name.lower().endswith('.exe') else 'zip'
                                })
                    self.apps_list = files
                    self.post_ui(self.update_tree)
                else:
                    self.post_ui(lambda: self.status.config(text=f"Ошибка загрузки: HTTP {response.status_code}"))
            except Exception as e:
                self.post_ui(self.status.config, {"text": f"Ошибка: {e}"})
            finally:
                self.post_ui(self.progress.stop)

        threading.Thread(target=fetch, daemon=True).start()

    def update_tree(self):
        for app in self.apps_list:
            size_str = self.format_size(app['size'])
            self.tree.insert("", tk.END, values=(app['name'], size_str, app['type']))
        self.status.config(text=f"Найдено {len(self.apps_list)} приложений")

    def format_size(self, size):
        for unit in ['Б', 'КБ', 'МБ', 'ГБ']:
            if size < 1024.0:
                return f"{size:.1f} {unit}"
            size /= 1024.0
        return f"{size:.1f} ТБ"

    def install_selected(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Инфо", "Выберите приложение для установки")
            return
        item = self.tree.item(selected[0])
        name = item['values'][0]
        # Находим в списке
        app = next((a for a in self.apps_list if a['name'] == name), None)
        if not app:
            return
        self.progress.start()
        self.status.config(text=f"Установка {name}...")
        threading.Thread(target=self.download_and_install, args=(app,), daemon=True).start()

    def download_and_install(self, app):
        try:
            import requests
            filename = os.path.basename(app["name"])
            if filename in ("", ".", ".."):
                raise ValueError("Недопустимое имя приложения.")
            with tempfile.TemporaryDirectory(prefix=".skyos-install-", dir=self.install_dir) as tmp:
                file_path = Path(tmp) / filename
                with requests.get(app["download_url"], stream=True, timeout=(10, 30)) as response:
                    response.raise_for_status()
                    with file_path.open("wb") as stream:
                        for chunk in response.iter_content(chunk_size=65536):
                            stream.write(chunk)
                if app["type"] == "zip":
                    final_path = Path(self.install_dir) / file_path.stem
                    if final_path.exists():
                        raise FileExistsError(f"Приложение уже установлено: {final_path}")
                    stage = Path(tmp) / "app"
                    with zipfile.ZipFile(file_path) as archive:
                        archive.extractall(stage)
                    stage.rename(final_path)
                else:
                    final_path = Path(self.install_dir) / filename
                    file_path.replace(final_path)
            self.post_ui(self.status.config, {"text": f"Установка завершена: {filename}"})
            self.post_ui(messagebox.showinfo, "Успех", f"Приложение установлено в {final_path}")
        except Exception as error:
            self.post_ui(self.status.config, {"text": f"Ошибка установки: {error}"})
        finally:
            self.post_ui(self.progress.stop)


# ==================== Лаунчер .exe с поддержкой ярлыков ====================
class ExeLauncherApp(AppWindow):
    def __init__(self, parent, filepath=None):
        super().__init__(parent, "Запуск .exe файлов", 800, 600)
        self.sandbox_dir = parent.SANDBOX_DIR
        self.apps_dir = parent.APPS_DIR
        self.store_apps_dir = os.path.join(parent.APPS_DIR, "StoreApps")
        os.makedirs(self.store_apps_dir, exist_ok=True)
        self.current_dir = parent.DOWNLOADS_DIR
        self.processes = parent.exe_processes
        self.create_widgets()
        self.refresh_list()
        self.update_status()
        # Если передан filepath, автоматически запускаем его через небольшую задержку
        if filepath and os.path.isfile(filepath):
            self.win.after(100, lambda: self.run_exe(os.path.basename(filepath), filepath))

    def create_widgets(self):
        bar = ttk.Frame(self.body)
        bar.pack(fill=tk.X, padx=6, pady=4)
        ttk.Button(bar, text="Запустить вне песочницы", command=self.parent.launch_native).pack(side=tk.LEFT)
        if os.name != "nt":
            ttk.Button(bar, text="От администратора", command=lambda: self.parent.launch_native(admin=True)).pack(
                side=tk.LEFT, padx=6)
        self.notebook = ttk.Notebook(self.body)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        # Вкладка "Файловая система"
        self.fs_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.fs_frame, text="Файловая система")
        self.create_fs_widgets()

        # Вкладка "Мои приложения"
        self.apps_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.apps_frame, text="Мои приложения")
        self.create_apps_widgets()
        self.running = tk.Listbox(self.body, height=3, bg=self.entry_bg, fg=self.fg)
        self.running.pack(fill=tk.X, padx=5)
        self.status = ttk.Label(self.body, text="")
        self.status.pack(fill=tk.X, padx=5, pady=4)

    # ---------- Вкладка "Файловая система" ----------
    def create_fs_widgets(self):
        # Панель адреса
        addr_frame = ttk.Frame(self.fs_frame)
        addr_frame.pack(fill=tk.X, padx=5, pady=5)

        ttk.Label(addr_frame, text="Папка:").pack(side=tk.LEFT)
        self.dir_var = tk.StringVar(value=self.current_dir)
        addr_entry = ttk.Entry(addr_frame, textvariable=self.dir_var)
        addr_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        ttk.Button(addr_frame, text="Обзор", command=self.browse_folder).pack(side=tk.LEFT)
        ttk.Button(addr_frame, text="Перейти", command=self.change_folder).pack(side=tk.LEFT, padx=5)

        # Список файлов
        self.fs_listbox = tk.Listbox(self.fs_frame, bg=self.entry_bg, fg=self.fg)
        self.fs_listbox.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.fs_listbox.bind("<Double-Button-1>", self.run_selected_fs)

        # Кнопки управления
        btn_frame = ttk.Frame(self.fs_frame)
        btn_frame.pack(fill=tk.X)

        ttk.Button(btn_frame, text="Запустить", command=self.run_selected_fs).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text="Завершить выбранное", command=self.terminate_selected).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text="Обновить", command=self.refresh_fs_list).pack(side=tk.LEFT, padx=2)

    # ---------- Вкладка "Мои приложения" ----------
    def create_apps_widgets(self):
        # Список приложений из StoreApps
        self.apps_listbox = tk.Listbox(self.apps_frame, bg=self.entry_bg, fg=self.fg)
        self.apps_listbox.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.apps_listbox.bind("<Double-Button-1>", self.run_selected_apps)

        btn_frame = ttk.Frame(self.apps_frame)
        btn_frame.pack(fill=tk.X)

        ttk.Button(btn_frame, text="Запустить", command=self.run_selected_apps).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text="Завершить выбранное", command=self.terminate_selected).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text="Обновить", command=self.refresh_apps_list).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text="Открыть папку", command=self.open_store_folder).pack(side=tk.LEFT, padx=2)

    # ---------- Обновление списков ----------
    def refresh_fs_list(self):
        self.fs_listbox.delete(0, tk.END)
        try:
            files = sorted(os.listdir(self.current_dir), key=str.casefold)
        except OSError as error:
            self.status.config(text=str(error))
            return
        if files:
            for f in files:
                if f.lower().endswith(('.exe', '.lnk')):
                    icon = "🔗" if f.lower().endswith('.lnk') else "📄"
                    self.fs_listbox.insert(tk.END, f"{icon} {f}")

    def refresh_apps_list(self):
        self.apps_listbox.delete(0, tk.END)
        if os.path.exists(self.store_apps_dir):
            for item in os.listdir(self.store_apps_dir):
                full = os.path.join(self.store_apps_dir, item)
                if os.path.isdir(full):
                    # Папка – распакованный zip
                    for root, _dirs, files in os.walk(full):
                        for f in files:
                            if f.lower().endswith(('.exe', '.lnk')):
                                icon = "🔗" if f.lower().endswith('.lnk') else "📄"
                                rel_path = os.path.relpath(os.path.join(root, f), self.store_apps_dir)
                                self.apps_listbox.insert(tk.END, f"{icon} {rel_path}")
                elif item.lower().endswith(('.exe', '.lnk')):
                    icon = "🔗" if item.lower().endswith('.lnk') else "📄"
                    self.apps_listbox.insert(tk.END, f"{icon} {item}")

    def refresh_list(self):
        """Обновляет обе вкладки."""
        self.refresh_fs_list()
        self.refresh_apps_list()

    # ---------- Вспомогательные методы ----------
    def extract_filename(self, display_name):
        """Убирает иконку из отображаемого имени, возвращает чистый путь."""
        if display_name.startswith(("📄 ", "🔗 ", "📁 ")):
            return display_name[2:]
        return display_name

    def resolve_lnk(self, lnk_path):
        """Возвращает целевой путь .lnk файла (только для Windows)."""
        if os.name != 'nt':
            return None
        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "(New-Object -ComObject WScript.Shell).CreateShortcut('" +
                 lnk_path.replace("'", "''") + "').TargetPath"],
                capture_output=True, text=True, check=True, timeout=5
            )
            target = result.stdout.strip()
            if target and os.path.isfile(target):
                return target
            else:
                print(f"resolve_lnk: целевой файл не существует: {target}")
                return None
        except subprocess.CalledProcessError as e:
            print(f"resolve_lnk: ошибка PowerShell: {e.stderr}")
            return None
        except Exception as e:
            print(f"resolve_lnk: исключение: {e}")
            return None

    # ---------- Навигация по папкам ----------
    def browse_folder(self):
        path = filedialog.askdirectory(initialdir=self.current_dir)
        if path:
            self.dir_var.set(path)
            self.change_folder()

    def change_folder(self):
        new_dir = self.dir_var.get().strip()
        if os.path.isdir(new_dir):
            self.current_dir = new_dir
            self.refresh_fs_list()
        else:
            messagebox.showerror("Ошибка", "Указанная папка не существует")

    # ---------- Запуск ----------
    def run_selected_fs(self, event=None):
        sel = self.fs_listbox.curselection()
        if not sel:
            return
        display_name = self.fs_listbox.get(sel[0])
        filename = self.extract_filename(display_name)
        full_path = os.path.join(self.current_dir, filename)
        self.run_exe(display_name, full_path)

    def run_selected_apps(self, event=None):
        sel = self.apps_listbox.curselection()
        if not sel:
            return
        display_name = self.apps_listbox.get(sel[0])
        filename = self.extract_filename(display_name)
        full_path = os.path.join(self.store_apps_dir, filename)
        self.run_exe(display_name, full_path)

    def run_exe(self, display_name, full_path):
        exe = Path(full_path).absolute()
        if exe.suffix.lower() == ".lnk":
            target = self.resolve_lnk(str(exe))
            if not target:
                messagebox.showerror("Ошибка", "Ярлык Windows .lnk нельзя открыть здесь. Выберите сам файл .exe.")
                return
            exe = Path(target)
        if exe.suffix.lower() != ".exe" or not exe.is_file():
            messagebox.showerror("Ошибка", f"Исполняемый файл не найден: {exe}")
            return
        if os.name != "nt" and exe.name.lower() == "skylauncher.exe":
            self.parent.open_skylauncher()
            return
        try:
            if os.name == "nt":
                profile_name = self.get_profile_name(exe.stem)
                profile_dir = self.create_sandbox(profile_name)
                command = [str(exe)]
                log = Path(profile_dir) / "launch.log"
            else:
                wine = shutil.which("wine") or shutil.which("wine64")
                if not wine and Path("/usr/lib/wine/wine64").is_file():
                    wine = "/usr/lib/wine/wine64"
                if not wine:
                    raise RuntimeError("Установите пакеты wine и wine64 для запуска .exe.")
                profile_dir = os.path.expanduser("~/.wine")
                command = [wine, str(exe)]
                log = Path(self.sandbox_dir) / f"wine-{time.time_ns()}.log"
            with log.open("wb") as stream:
                proc = subprocess.Popen(
                    command, cwd=exe.parent, env=self.get_environment(profile_dir),
                    stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
        except (OSError, RuntimeError) as error:
            messagebox.showerror("Ошибка запуска", str(error))
            return
        self.processes[proc.pid] = (proc, str(exe), log)
        self.parent.register_process(proc)
        self.parent.root.after(300, self.wait_process, proc)
        for win, _ in self.parent.open_windows:
            if isinstance(getattr(win, 'skyos_app', None), ExeLauncherApp):
                win.skyos_app.update_status()

    def wait_process(self, proc):
        code = proc.poll()
        if code is None:
            self.parent.root.after(350, self.wait_process, proc)
            return
        _, path, log = self.processes.pop(proc.pid)
        self.parent.unregister_process(proc)
        for win, _ in self.parent.open_windows:
            if isinstance(getattr(win, 'skyos_app', None), ExeLauncherApp):
                win.skyos_app.update_status()
        if code and code != -signal.SIGTERM:
            try:
                with log.open("rb") as stream:
                    stream.seek(max(0, log.stat().st_size - 2048))
                    details = stream.read().decode("utf-8", errors="replace").strip()
            except OSError:
                details = ""
            messagebox.showerror("Ошибка запуска", f"{Path(path).name} завершился с кодом {code}.\n"
                                 f"Журнал: {log}\n{details[-1000:]}", parent=self.parent.root)

    # ---------- Управление профилями ----------
    def get_profile_name(self, base_name):
        profile = base_name
        counter = 1
        profile_path = os.path.join(self.sandbox_dir, profile)
        while os.path.exists(profile_path):
            profile = f"{base_name}_{counter}"
            profile_path = os.path.join(self.sandbox_dir, profile)
            counter += 1
        return profile

    def create_sandbox(self, profile_name):
        profile_dir = os.path.join(self.sandbox_dir, profile_name)
        os.makedirs(profile_dir, exist_ok=True)
        user_dirs = [
            "AppData", "AppData\\Local", "AppData\\Roaming",
            "Documents", "Downloads", "Music", "Pictures", "Videos",
            "Desktop", "Favorites", "Templates", "Temp"
        ]
        for d in user_dirs:
            os.makedirs(os.path.join(profile_dir, d), exist_ok=True)
        return profile_dir

    def get_environment(self, profile_dir):
        env = os.environ.copy()
        if os.name != "nt":
            env.setdefault("WINEPREFIX", profile_dir)
            env.setdefault("WINEDEBUG", "err+all,warn+module")
            return env
        env["USERPROFILE"] = profile_dir
        env["APPDATA"] = os.path.join(profile_dir, "AppData", "Roaming")
        env["LOCALAPPDATA"] = os.path.join(profile_dir, "AppData", "Local")
        env["TEMP"] = os.path.join(profile_dir, "Temp")
        env["TMP"] = os.path.join(profile_dir, "Temp")
        env["HOMEDRIVE"] = os.path.splitdrive(profile_dir)[0]
        env["HOMEPATH"] = profile_dir[len(env["HOMEDRIVE"]):]
        return env

    # ---------- Завершение процессов ----------
    def terminate_selected(self):
        selected = self.running.curselection()
        if not selected:
            messagebox.showinfo("Процессы", "Выберите запущенную программу в нижнем списке.")
            return
        pid = self.running_pids[selected[0]]
        item = self.processes.get(pid)
        if item:
            try:
                item[0].terminate()
            except OSError as error:
                messagebox.showerror("Ошибка", str(error))

    def update_status(self):
        selected = self.running.curselection()
        pid = self.running_pids[selected[0]] if selected else None
        self.running.delete(0, tk.END)
        self.running_pids = list(self.processes)
        for i, current in enumerate(self.running_pids):
            _, path, _ = self.processes[current]
            self.running.insert(tk.END, f"{current} · {path}")
            if current == pid:
                self.running.selection_set(i)
        self.status.config(text=f"Запущено программ: {len(self.processes)}")

    def open_store_folder(self):
        self.parent.open_file_manager(self.store_apps_dir)

    
# ==================== Менеджер загрузок ====================
class DownloadManagerApp(AppWindow):
    def __init__(self, parent):
        super().__init__(parent, "Менеджер загрузок", 800, 500)
        self.downloads_dir = parent.DOWNLOADS_DIR
        self.create_widgets()
        self.refresh_list()
        self.win.after(2000, self.auto_refresh)

    def auto_refresh(self):
        if self.win.winfo_viewable():
            self.refresh_list()
        self.win.after(2000, self.auto_refresh)

    def create_widgets(self):
        # Панель инструментов
        toolbar = ttk.Frame(self.body)
        toolbar.pack(fill=tk.X, padx=5, pady=5)

        ttk.Button(toolbar, text="Обновить", command=self.refresh_list).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Открыть папку", command=self.open_downloads_folder).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Импортировать файл", command=self.import_file).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Переместить в...", command=self.move_selected).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Удалить (в корзину)", command=self.delete_selected).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Очистить список", command=self.clear_list).pack(side=tk.LEFT, padx=2)

        # Таблица загрузок
        columns = ('name', 'size', 'date', 'path')
        self.tree = ttk.Treeview(self.body, columns=columns, show='headings', height=15)
        self.tree.heading('name', text='Имя файла')
        self.tree.heading('size', text='Размер')
        self.tree.heading('date', text='Дата изменения')
        self.tree.heading('path', text='Полный путь')

        self.tree.column('name', width=250)
        self.tree.column('size', width=100, anchor=tk.E)
        self.tree.column('date', width=150)
        self.tree.column('path', width=300)

        vsb = ttk.Scrollbar(self.body, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)

        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5, pady=5)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree.bind("<Double-Button-1>", self.on_double_click)
        self.tree.bind("<Button-3>", self.show_context_menu)

        # Статус
        self.status = ttk.Label(self.body, text="Готов", anchor=tk.W)
        self.status.pack(fill=tk.X, padx=5, pady=2)

        # Контекстное меню
        self.context_menu = tk.Menu(self.win, tearoff=0, bg=self.bg, fg=self.fg)
        self.context_menu.add_command(label="Открыть", command=self.open_selected)
        self.context_menu.add_command(label="Открыть папку", command=self.open_containing_folder)
        self.context_menu.add_command(label="Переместить в...", command=self.move_selected)
        self.context_menu.add_command(label="Удалить (в корзину)", command=self.delete_selected)
        self.context_menu.add_command(label="Свойства", command=self.show_properties)

    def refresh_list(self):
        """Обновляет список файлов в папке загрузок."""
        previous = self.get_selected_path()
        y = self.tree.yview()[0]
        self.tree.delete(*self.tree.get_children())

        if not os.path.exists(self.downloads_dir):
            self.status.config(text="Папка загрузок не найдена")
            return

        files = []
        for f in os.listdir(self.downloads_dir):
            full_path = os.path.join(self.downloads_dir, f)
            if os.path.isfile(full_path):
                try:
                    info = os.stat(full_path)
                except OSError:
                    continue
                date_str = datetime.fromtimestamp(info.st_mtime).strftime("%Y-%m-%d %H:%M")
                files.append((f, self.format_size(info.st_size), date_str, full_path, info.st_mtime))

        # Сортируем по дате (сначала новые)
        files.sort(key=lambda x: x[4], reverse=True)
        for f in files:
            row = self.tree.insert("", tk.END, values=f[:4])
            if f[3] == previous:
                self.tree.selection_set(row)
        self.tree.yview_moveto(y)

        self.status.config(text=f"Всего файлов: {len(files)}")

    def format_size(self, size):
        for unit in ['Б', 'КБ', 'МБ', 'ГБ']:
            if size < 1024.0:
                return f"{size:.1f} {unit}"
            size /= 1024.0
        return f"{size:.1f} ТБ"

    def open_downloads_folder(self):
        """Открывает папку загрузок в системном проводнике."""
        self.parent.open_file_manager(self.downloads_dir)

    def import_file(self):
        """Импортирует файл в папку загрузок."""
        files = filedialog.askopenfilenames(
            title="Выберите файлы для импорта",
            initialdir=os.path.expanduser("~")
        )
        if not files:
            return

        for src in files:
            dst = os.path.join(self.downloads_dir, os.path.basename(src))
            # Если файл уже существует, добавляем номер
            base, ext = os.path.splitext(dst)
            counter = 1
            while os.path.exists(dst):
                dst = f"{base} ({counter}){ext}"
                counter += 1
            try:
                shutil.copy2(src, dst)
            except Exception as e:
                play_sound("error")
                messagebox.showerror("Ошибка", f"Не удалось импортировать {src}:\n{e}")
                return

        self.refresh_list()
        play_sound("success")
        self.status.config(text="Файлы импортированы")

    def get_selected_path(self):
        """Возвращает путь к выбранному файлу."""
        selected = self.tree.selection()
        if not selected:
            return None
        item = self.tree.item(selected[0])
        # Полный путь находится в четвёртой колонке (индекс 3)
        return item['values'][3] if item['values'] else None

    def open_selected(self, event=None):
        """Открывает выбранный файл."""
        path = self.get_selected_path()
        if not path:
            return
        self.parent.file_association_manager.open_file(path)

    def open_containing_folder(self):
        """Открывает папку, содержащую выбранный файл."""
        path = self.get_selected_path()
        if not path:
            return
        self.parent.open_file_manager(os.path.dirname(path))

    def move_selected(self):
        """Перемещает выбранный файл в другую папку."""
        path = self.get_selected_path()
        if not path:
            return

        dest_dir = filedialog.askdirectory(
            title="Выберите папку назначения",
            initialdir=self.downloads_dir
        )
        if not dest_dir:
            return

        dest = os.path.join(dest_dir, os.path.basename(path))
        # Если файл уже существует, спрашиваем
        if os.path.exists(dest):
            if not messagebox.askyesno("Подтверждение", "Файл с таким именем уже существует. Заменить?"):
                return
            os.remove(dest)

        try:
            shutil.move(path, dest)
            self.refresh_list()
            play_sound("success")
            self.status.config(text=f"Файл перемещён в {dest_dir}")
        except Exception as e:
            play_sound("error")
            messagebox.showerror("Ошибка", f"Не удалось переместить файл:\n{e}")

    def delete_selected(self):
        """Перемещает выбранный файл в корзину SkyOS."""
        path = self.get_selected_path()
        if not path:
            return

        if not messagebox.askyesno("Удаление", f"Переместить '{os.path.basename(path)}' в корзину?"):
            return

        # Формируем путь в корзине
        trash_dir = self.parent.TRASH_DIR
        base = os.path.basename(path)
        dest = os.path.join(trash_dir, base)
        counter = 1
        while os.path.exists(dest):
            name, ext = os.path.splitext(base)
            dest = os.path.join(trash_dir, f"{name}_{counter}{ext}")
            counter += 1

        try:
            shutil.move(path, dest)
            self.refresh_list()
            play_sound("success")
            self.status.config(text=f"Файл перемещён в корзину")
        except Exception as e:
            play_sound("error")
            messagebox.showerror("Ошибка", f"Не удалось удалить файл:\n{e}")

    def clear_list(self):
        """Очищает только список, не удаляя файлы."""

        self.tree.delete(*self.tree.get_children())
        self.status.config(text="Список очищен. Файлы сохранены.")

    def show_properties(self):
        """Показывает свойства файла."""
        path = self.get_selected_path()
        if not path:
            return

        try:
            stat = os.stat(path)
            info = f"Имя: {os.path.basename(path)}\n"
            info += f"Путь: {path}\n"
            info += f"Размер: {self.format_size(stat.st_size)}\n"
            info += f"Создан: {datetime.fromtimestamp(stat.st_ctime)}\n"
            info += f"Изменён: {datetime.fromtimestamp(stat.st_mtime)}\n"
            info += f"Доступ: {datetime.fromtimestamp(stat.st_atime)}"
            messagebox.showinfo("Свойства", info)
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось получить свойства:\n{e}")

    def on_double_click(self, event):
        self.open_selected()

    def show_context_menu(self, event):
        row = self.tree.identify_row(event.y)
        if row:
            self.tree.selection_set(row)
        selected = self.tree.selection()
        if not selected:
            return
        self.context_menu.post(event.x_root, event.y_root)

    
# ==================== Менеджер окон ====================
# ==================== Менеджер окон (исправленный) ====================
class WindowManager:
    def __init__(self, skyos):
        self.skyos = skyos
        self.fullscreen = False
        self.normal_geometry = None
        self.resizing = False  # флаг для предотвращения рекурсии

    def toggle_window(self, win):
        if isinstance(win, dict):
            win["browser_app"].toggle_window()
            return
        app = win.skyos_app
        focused = win.focus_displayof()
        if app.minimized or focused is None or focused.winfo_toplevel() != win:
            app.restore()
        else:
            app.minimize()

    def raise_window(self, win):
        self.skyos.raise_window(win)

    def toggle_fullscreen(self, event=None):
        """Переключает полноэкранный режим рабочего стола (F11)."""
        if self.resizing:
            return
        
        self.resizing = True
        root = self.skyos.root
        
        try:
            if not self.fullscreen:
                # Переход в полноэкранный режим
                self.normal_geometry = root.geometry()
                root.attributes('-fullscreen', True)
                self.fullscreen = True
            else:
                # Выход из полноэкранного режима
                root.attributes('-fullscreen', False)
                if self.normal_geometry:
                    root.geometry(self.normal_geometry)
                self.fullscreen = False
            
            # Обновляем обои с задержкой
            root.after(100, lambda: self.skyos.set_wallpaper(self.skyos.DEFAULT_WALLPAPER))
        finally:
            self.resizing = False

    def on_window_state_change(self, event):
        """Обработчик изменения состояния окна (развернуть/свернуть)."""
        if self.resizing:
            return
        
        self.resizing = True
        root = self.skyos.root
        
        try:
            # Проверяем, развернуто ли окно (не полноэкранный режим F11)
            if root.state() == 'zoomed':
                # Окно развернуто на весь экран (через кнопку в заголовке)
                # Это не полноэкранный режим, просто максимизация
                self.fullscreen = False
            elif root.state() == 'normal':
                # Нормальный режим
                pass
        finally:
            self.resizing = False


# ==================== VPN Менеджер (исправленный) ====================
class VPNApp(AppWindow):
    def __init__(self, parent):
        super().__init__(parent, "VPN Менеджер", 600, 500)
        self.vpn_dir = os.path.join(parent.SKYOS_ROOT, "VPN_Configs")
        os.makedirs(self.vpn_dir, exist_ok=True)
        self.ovpn_dir = os.path.join(self.vpn_dir, "OpenVPN")
        os.makedirs(self.ovpn_dir, exist_ok=True)
        self.connections = {}
        self.current_process = None
        self.openvpn_path = self.find_openvpn()  # <-- добавить
        self.create_widgets()
        self.load_connections()

    def find_openvpn(self):
        """Ищет исполняемый файл openvpn в системе и в папке StoreApps."""
        # Стандартные системные пути
        possible_paths = [
            "C:\\Program Files\\OpenVPN\\bin\\openvpn.exe",
            "C:\\Program Files (x86)\\OpenVPN\\bin\\openvpn.exe",
            shutil.which('openvpn'),
            "/usr/sbin/openvpn",
        ]

        # Путь к папке StoreApps (где хранятся приложения из магазина)
        store_apps = os.path.join(self.parent.APPS_DIR, "StoreApps")
        if os.path.exists(store_apps):
            # Проверяем сразу несколько вероятных мест
            candidates = [
                os.path.join(store_apps, "openvpn.exe"),
                os.path.join(store_apps, "OpenVPN", "bin", "openvpn.exe"),
                os.path.join(store_apps, "openvpn", "bin", "openvpn.exe"),
            ]
            # Также ищем рекурсивно, но только при первом вызове (не часто)
            for root, _dirs, files in os.walk(store_apps):
                if "openvpn.exe" in files:
                    candidates.append(os.path.join(root, "openvpn.exe"))
                    break  # нашли первый – достаточно

            for cand in candidates:
                if cand and os.path.exists(cand):
                    possible_paths.append(cand)
                    break  # добавляем только первый найденный

        # Возвращаем первый существующий путь
        for path in possible_paths:
            if path and os.path.exists(path):
                print(f"✅ OpenVPN найден в: {path}")
                return path

        print("❌ OpenVPN не найден")
        return None

    def create_widgets(self):
        self.notebook = ttk.Notebook(self.body)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        # Вкладка L2TP/IPsec (Windows)
        self.ras_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.ras_frame, text="L2TP/IPsec (Windows)")

        ttk.Label(self.ras_frame, text="Имя соединения:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.ras_name = ttk.Entry(self.ras_frame, width=30)
        self.ras_name.grid(row=0, column=1, pady=5, padx=5)

        ttk.Label(self.ras_frame, text="Сервер (адрес):").grid(row=1, column=0, sticky=tk.W, pady=5)
        self.ras_server = ttk.Entry(self.ras_frame, width=30)
        self.ras_server.grid(row=1, column=1, pady=5, padx=5)

        ttk.Label(self.ras_frame, text="Имя пользователя:").grid(row=2, column=0, sticky=tk.W, pady=5)
        self.ras_username = ttk.Entry(self.ras_frame, width=30)
        self.ras_username.grid(row=2, column=1, pady=5, padx=5)

        ttk.Label(self.ras_frame, text="Пароль:").grid(row=3, column=0, sticky=tk.W, pady=5)
        self.ras_password = ttk.Entry(self.ras_frame, width=30, show="*")
        self.ras_password.grid(row=3, column=1, pady=5, padx=5)

        ttk.Label(self.ras_frame, text="Предварительный ключ (опционально):").grid(row=4, column=0, sticky=tk.W, pady=5)
        self.ras_psk = ttk.Entry(self.ras_frame, width=30)
        self.ras_psk.grid(row=4, column=1, pady=5, padx=5)

        btn_frame = ttk.Frame(self.ras_frame)
        btn_frame.grid(row=5, column=0, columnspan=2, pady=10)
        ttk.Button(btn_frame, text="Создать соединение", command=self.create_ras_connection).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="Подключиться", command=self.connect_ras).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_frame, text="Отключиться", command=self.disconnect_ras).pack(side=tk.LEFT, padx=5)  # исправлено

        # Вкладка OpenVPN
        self.ovpn_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.ovpn_frame, text="OpenVPN")

        ttk.Label(self.ovpn_frame, text="Выберите .ovpn конфиг:").pack(anchor=tk.W, padx=5, pady=5)
        self.ovpn_listbox = tk.Listbox(self.ovpn_frame, bg=self.entry_bg, fg=self.fg, height=6)
        self.ovpn_listbox.pack(fill=tk.X, padx=5, pady=5)
        self.refresh_ovpn_list()

        ttk.Label(self.ovpn_frame, text="Логин (если требуется):").pack(anchor=tk.W, padx=5)
        self.ovpn_username = ttk.Entry(self.ovpn_frame)
        self.ovpn_username.pack(fill=tk.X, padx=5, pady=5)

        ttk.Label(self.ovpn_frame, text="Пароль:").pack(anchor=tk.W, padx=5)
        self.ovpn_password = ttk.Entry(self.ovpn_frame, show="*")
        self.ovpn_password.pack(fill=tk.X, padx=5, pady=5)

        btn_ovpn = ttk.Frame(self.ovpn_frame)
        btn_ovpn.pack(pady=10)
        ttk.Button(btn_ovpn, text="Импорт .ovpn", command=self.import_ovpn).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_ovpn, text="Подключиться", command=self.connect_ovpn).pack(side=tk.LEFT, padx=5)
        ttk.Button(btn_ovpn, text="Отключиться", command=self.disconnect_ovpn).pack(side=tk.LEFT, padx=5)

        # Общий статус
        self.status_frame = ttk.LabelFrame(self.body, text="Статус")
        self.status_frame.pack(fill=tk.X, padx=5, pady=5)
        self.status_label = ttk.Label(self.status_frame, text="Отключено", foreground="red")
        self.status_label.pack(side=tk.LEFT, padx=5)
        self.ip_label = ttk.Label(self.status_frame, text="")
        self.ip_label.pack(side=tk.RIGHT, padx=5)

        self.update_ip()

    def refresh_ovpn_list(self):
        self.ovpn_listbox.delete(0, tk.END)
        if os.path.exists(self.ovpn_dir):
            for f in os.listdir(self.ovpn_dir):
                if f.endswith('.ovpn'):
                    self.ovpn_listbox.insert(tk.END, f)

    def import_ovpn(self):
        path = filedialog.askopenfilename(
            initialdir=self.parent.DOWNLOADS_DIR,
            filetypes=[("OpenVPN config", "*.ovpn"), ("All files", "*.*")]
        )
        if path:
            dst = os.path.join(self.ovpn_dir, os.path.basename(path))
            try:
                shutil.copy2(path, dst)
                self.refresh_ovpn_list()
                play_sound("success")
            except Exception as e:
                play_sound("error")
                messagebox.showerror("Ошибка", f"Не удалось импортировать: {e}")

    def create_ras_connection(self):
        name = self.ras_name.get().strip()
        server = self.ras_server.get().strip()
        if not name or not server:
            messagebox.showerror("Ошибка", "Имя и сервер обязательны")
            return
        # Создание L2TP/IPsec соединения через PowerShell
        psk = self.ras_psk.get().strip()
        ps_cmd = f'Add-VpnConnection -Name "{name}" -ServerAddress "{server}" -TunnelType "L2tp" -L2tpPsk "{psk}" -Force'
        try:
            result = subprocess.run(['powershell', '-Command', ps_cmd], capture_output=True, text=True)
            if result.returncode == 0:
                play_sound("success")
                messagebox.showinfo("Успех", f"Соединение {name} создано")
            else:
                play_sound("error")
                messagebox.showerror("Ошибка", f"Не удалось создать соединение:\n{result.stderr}")
        except Exception as e:
            play_sound("error")
            messagebox.showerror("Ошибка", str(e))

    def connect_ras(self):
        name = self.ras_name.get().strip()
        if not name:
            messagebox.showerror("Ошибка", "Укажите имя соединения")
            return
        username = self.ras_username.get()
        password = self.ras_password.get()
        cmd = ['rasdial', name]
        if username:
            cmd.extend([username, password])
        try:
            result = subprocess.run(cmd, capture_output=True, text=True)
            output = result.stdout + result.stderr
            if "successfully connected" in output or "успешно подключено" in output:
                self.status_label.config(text="Подключено (L2TP/IPsec)", foreground="green")
                play_sound("success")
                self.update_ip()
            else:
                play_sound("error")
                messagebox.showerror("Ошибка", f"Не удалось подключиться:\n{output}")
        except Exception as e:
            play_sound("error")
            messagebox.showerror("Ошибка", str(e))

    def disconnect_ras(self):
        name = self.ras_name.get().strip()
        if not name:
            messagebox.showerror("Ошибка", "Укажите имя соединения")
            return
        try:
            subprocess.run(['rasdial', name, '/disconnect'], capture_output=True)
            self.status_label.config(text="Отключено", foreground="red")
            play_sound("success")
            self.update_ip()
        except Exception as e:
            play_sound("error")
            messagebox.showerror("Ошибка", str(e))

    def connect_ovpn(self):
        sel = self.ovpn_listbox.curselection()
        if not sel:
            messagebox.showerror("Ошибка", "Выберите конфигурацию")
            return

        if not self.openvpn_path:
            messagebox.showerror("Ошибка", "OpenVPN не найден в системе.\n"
                                "Установите OpenVPN (например, через магазин приложений) "
                                "или укажите путь вручную.")
            return

        config = self.ovpn_listbox.get(sel[0])
        config_path = os.path.join(self.ovpn_dir, config)

        auth_file = None
        username = self.ovpn_username.get().strip()
        password = self.ovpn_password.get().strip()
        if username and password:
            with tempfile.NamedTemporaryFile(mode="w", dir=self.vpn_dir, delete=False) as f:
                auth_file = f.name
                f.write(f"{username}\n{password}")

        cmd = [self.openvpn_path, '--config', config_path]
        if auth_file:
            cmd.extend(['--auth-user-pass', auth_file])

        try:
            self.current_process = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
            )
            self.status_label.config(text="Подключается (OpenVPN)", foreground="orange")
            self.parent.register_process(self.current_process)
            play_sound("success")

            threading.Thread(target=self.monitor_ovpn, args=(self.current_process, auth_file), daemon=True).start()
        except Exception as e:
            if auth_file:
                Path(auth_file).unlink(missing_ok=True)
            play_sound("error")
            messagebox.showerror("Ошибка", f"Не удалось запустить OpenVPN: {e}")

    def monitor_ovpn(self, proc, auth_file):
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.post_ui(self._vpn_status, proc, True)
            proc.wait()
        finally:
            if auth_file:
                Path(auth_file).unlink(missing_ok=True)
            self.parent.post_ui(self.parent.unregister_process, proc)
        self.post_ui(self._vpn_status, proc, False)

    def _vpn_status(self, proc, connected):
        if self.current_process is not proc:
            return
        self.status_label.config(text="OpenVPN запущен" if connected else "OpenVPN завершён",
                                 foreground="green" if connected else "red")
        if not connected:
            self.current_process = None
        self.update_ip()

    def close(self):
        if self.current_process and self.current_process.poll() is None:
            self.current_process.terminate()
        super().close()

    def disconnect_ovpn(self):
        if self.current_process and self.current_process.poll() is None:
            self.current_process.terminate()
            self.current_process = None
            self.status_label.config(text="Отключено", foreground="red")
            play_sound("success")
            self.update_ip()
        else:
            messagebox.showinfo("Инфо", "Нет активного OpenVPN соединения")

    def is_openvpn_installed(self):
        try:
            subprocess.run(['openvpn', '--version'], capture_output=True, check=True)
            return True
        except:
            return False

    def load_connections(self):
        """Загружает существующие RAS соединения (заглушка)."""
        # Можно реализовать получение списка через rasdial /?
        pass

    def update_ip(self):
        threading.Thread(target=self._fetch_ip, daemon=True).start()

    def _fetch_ip(self):
        try:
            import requests
            ip = requests.get('https://api.ipify.org', timeout=5).text
            self.post_ui(lambda: self.ip_label.config(text=f"IP: {ip}"))
        except:
            self.post_ui(lambda: self.ip_label.config(text="IP: не определен"))

# ==================== Терминал для разработчиков ====================
class TerminalApp(AppWindow):
    def __init__(self, parent):
        super().__init__(parent, "Терминал", 650, 400)
        self.current_dir = parent.SKYOS_ROOT
        self.history = []          # список выполненных команд
        self.history_index = -1    # текущая позиция в истории (для стрелок)
        self.command_buffer = ""   # буфер для текущей команды при навигации
        self.aliases = {}          # алиасы (можно будет добавить позже)
        self.process = None
        self.output_queue = queue.Queue(maxsize=64)
        self.closed = threading.Event()
        self.create_widgets()
        self.print_banner()

    def create_widgets(self):
        # Область вывода с прокруткой
        self.output = scrolledtext.ScrolledText(
            self.body, wrap=tk.WORD, bg="#0c1623", fg="#e1eaf4", bd=0, padx=14, pady=10,
            insertbackground="white", font=("Courier New", 10)
        )
        self.output.pack(fill=tk.BOTH, expand=True)
        self.output.config(state=tk.DISABLED)

        # Строка ввода
        input_frame = tk.Frame(self.body, bg=self.bg)
        input_frame.pack(fill=tk.X)

        self.prompt_label = tk.Label(
            input_frame, text=self.prompt(),

            bg=self.bg, fg="#8aeac2", font=("Courier New", 10, "bold")
        )
        self.prompt_label.pack(side=tk.LEFT)

        self.input_entry = tk.Entry(
            input_frame, bg="#0c1623", fg="#eef3ff",
            insertbackground="white", font=("Courier New", 10),
            relief=tk.FLAT, highlightthickness=0
        )
        self.input_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.input_entry.bind("<Return>", self.execute_command)
        self.input_entry.bind("<Control-c>", self.interrupt)
        self.input_entry.bind("<Control-C>", self.interrupt)
        self.input_entry.bind("<Up>", self.history_up)
        self.input_entry.bind("<Down>", self.history_down)
        self.input_entry.bind("<Tab>", self.auto_complete)
        self.input_entry.focus_set()

    def print_banner(self):
        self.print_output(f"SkyOS {self.parent.VERSION}    ·    help — список команд", color="#a7bcd1")

    def prompt(self):
        path = "~" if self.current_dir == self.parent.SKYOS_ROOT else self.current_dir
        return f"{self.parent.current_user}@SkyOS {path} $ "

    def print_output(self, text, color=None):
        """Вывод текста с возможностью указания цвета."""
        self.output.config(state=tk.NORMAL)
        if color:
            self.output.insert(tk.END, text + "\n", color)
            self.output.tag_config(color, foreground=color)
        else:
            self.output.insert(tk.END, text + "\n")
        if int(self.output.index("end-1c").split(".")[0]) > 5000:
            self.output.delete("1.0", "1001.0")
        self.output.see(tk.END)
        self.output.config(state=tk.DISABLED)

    # ---------- История команд ----------
    def history_up(self, event):
        if not self.history:
            return
        if self.history_index == -1:
            self.command_buffer = self.input_entry.get()
            self.history_index = len(self.history) - 1
        else:
            self.history_index = max(0, self.history_index - 1)
        self.input_entry.delete(0, tk.END)
        self.input_entry.insert(0, self.history[self.history_index])

    def history_down(self, event):
        if self.history_index == -1:
            return
        self.history_index += 1
        if self.history_index >= len(self.history):
            self.history_index = -1
            self.input_entry.delete(0, tk.END)
            self.input_entry.insert(0, self.command_buffer)
            self.command_buffer = ""
        else:
            self.input_entry.delete(0, tk.END)
            self.input_entry.insert(0, self.history[self.history_index])

    # ---------- Автодополнение ----------
    def auto_complete(self, event):
        text = self.input_entry.get()
        if not text:
            return "break"

        # Разбиваем на части
        parts = text.split()
        if len(parts) == 1:
            # Дополняем команду
            prefix = parts[0]
            candidates = self.get_command_candidates(prefix)
            if len(candidates) == 1:
                self.input_entry.delete(0, tk.END)
                self.input_entry.insert(0, candidates[0] + " ")
            elif len(candidates) > 1:
                self.print_output("\n".join(candidates), color="#87ceeb")
        elif len(parts) > 1:
            # Дополняем аргумент (путь к файлу или пакет)
            prefix = parts[-1]
            candidates = self.get_path_candidates(prefix)
            if len(candidates) == 1:
                # Заменяем последний аргумент
                new_text = " ".join(parts[:-1] + [candidates[0]])
                self.input_entry.delete(0, tk.END)
                self.input_entry.insert(0, new_text + " ")
            elif len(candidates) > 1:
                self.print_output("\n".join(candidates), color="#87ceeb")
        return "break"

    def get_command_candidates(self, prefix):
        """Возвращает список команд, начинающихся с prefix."""
        commands = [
            "help", "ls", "dir", "cd", "pwd", "mkdir", "rm", "trash", "restore",
            "emptytrash", "echo", "clear", "python", "py", "node", "js", "calc",
            "edit", "view", "tasklist", "kill", "exit", "close", "shutdown",
            "restart", "pip", "pip3", "venv", "sysinfo", "mem", "cpu", "disk",
            "history", "alias", "skylauncher", "firefox", "stasya", "downloads"
        ]
        return [cmd for cmd in commands if cmd.startswith(prefix)]

    def get_path_candidates(self, prefix):
        """Возвращает список файлов/папок в текущей директории, начинающихся с prefix."""
        try:
            files = os.listdir(self.current_dir)
            # Добавляем слэш для папок
            candidates = []
            for f in files:
                if f.startswith(prefix):
                    full = os.path.join(self.current_dir, f)
                    if os.path.isdir(full):
                        candidates.append(f + "/")
                    else:
                        candidates.append(f)
            return candidates
        except:
            return []

    # ---------- Основной обработчик команд ----------
    def execute_command(self, event=None):
        if self.process is not None:
            self.print_output("Команда выполняется. Для остановки нажмите Ctrl+C.")
            return "break"
        cmd = self.input_entry.get().strip()
        self.input_entry.delete(0, tk.END)
        if not cmd:
            return

        # Добавляем в историю
        self.history.append(cmd)
        self.history_index = -1

        self.print_output(self.prompt() + cmd, color="#8aeac2")

        # Разбор команды
        word, _, rest = cmd.partition(" ")
        if word.lower() in self.aliases:
            cmd = self.aliases[word.lower()] + " " + rest
        parts = cmd.split()
        command = parts[0].lower()
        args = parts[1:]
        if command in ("cd", "mkdir", "rm", "trash", "restore", "edit", "view", "venv"):
            try:
                args = shlex.split(cmd, posix=os.name != "nt")[1:]
            except ValueError as error:
                self.print_output(str(error), "#ff5555")
                return "break"

        # Встроенные команды
        if command == "skylauncher":
            self.parent.open_skylauncher()
        elif command == "firefox":
            self.parent.open_browser(args[0] if args else None)
        elif command == "stasya":
            self.parent.open_stasya()
        elif command == "downloads":
            self.parent.open_file_manager(self.parent.DOWNLOADS_DIR)
        elif command == "help":
            self.show_help()
        elif command in ("ls", "dir"):
            self.list_directory(args)
        elif command == "cd":
            self.change_directory(args)
        elif command == "pwd":
            self.print_output(self.current_dir)
        elif command == "mkdir":
            self.make_directory(args)
        elif command == "rm":
            self.remove_file(args)
        elif command == "trash":
            self.move_to_trash(args)
        elif command == "restore":
            self.restore_from_trash(args)
        elif command == "emptytrash":
            self.empty_trash()
        elif command == "echo":
            self.print_output(" ".join(args))
        elif command == "clear":
            self.output.config(state=tk.NORMAL)
            self.output.delete(1.0, tk.END)
            self.output.config(state=tk.DISABLED)
        elif command in ("python", "py", "node", "js"):
            self.run_language(command, cmd[len(parts[0]):].strip())
        elif command == "calc":
            self.parent.open_calculator()
        elif command == "edit":
            self.edit_file(args)
        elif command == "view":
            self.view_image(args)
        elif command == "tasklist":
            self.show_tasklist()
        elif command == "kill":
            self.kill_process(args)
        elif command in ("exit", "close"):
            self.close()
        elif command == "shutdown":
            self.parent.shutdown()
        elif command == "restart":
            self.parent.restart()
        elif command == "pip" or command == "pip3":
            self.handle_pip(args)
        elif command == "venv":
            self.handle_venv(args)
        elif command == "sysinfo":
            self.show_sysinfo()
        elif command == "mem":
            self.show_memory()
        elif command == "cpu":
            self.show_cpu()
        elif command == "disk":
            self.show_disk()
        elif command == "history":
            self.show_history()
        elif command == "alias":
            self.handle_alias(args)
        else:
            self.run_external(cmd, shell=True)
        return "break"

    def run_external(self, command, shell=False):
        if self.process is not None:
            return
        try:
            self.process = subprocess.Popen(
                command, shell=shell, cwd=self.current_dir, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                start_new_session=os.name != "nt", creationflags=(
                    subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
                ),
            )
        except OSError as error:
            self.print_output(f"Ошибка запуска: {error}", "#ff5555")
            return
        self.parent.register_process(self.process)
        threading.Thread(target=self._read_output, args=(self.process,),
                         daemon=True, name="SkyOS-Terminal").start()
        self.win.after(30, self._flush_output)

    def _read_output(self, proc):
        decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")

        def send(item):
            while not self.closed.is_set():
                try:
                    self.output_queue.put(item, timeout=0.1)
                    break
                except queue.Full:
                    continue

        try:
            with proc.stdout:
                while not self.closed.is_set():
                    data = proc.stdout.read1(8192)
                    if not data:
                        break
                    send(decoder.decode(data))
                send(decoder.decode(b"", final=True))
        except OSError as error:
            send(str(error))
        finally:
            code = proc.wait()
            self.parent.post_ui(self.parent.unregister_process, proc)
            send(code)

    def _flush_output(self):
        chunks = []
        code = None
        for _ in range(16):
            try:
                item = self.output_queue.get_nowait()
            except queue.Empty:
                break
            if isinstance(item, int):
                code = item
                break
            chunks.append(item)
        if chunks:
            self.output.config(state=tk.NORMAL)
            self.output.insert(tk.END, "".join(chunks))
            if int(self.output.index("end-1c").split(".")[0]) > 5000:
                self.output.delete("1.0", "1001.0")
            if self.output.count("1.0", "end", "chars")[0] > 500000:
                self.output.delete("1.0", "end-400000c")
            self.output.see(tk.END)
            self.output.config(state=tk.DISABLED)
        if code is None:
            self.win.after(40, self._flush_output)
        else:
            self.process = None
            if code:
                self.print_output(f"Код завершения: {code}", "#ffaa55")
            self.input_entry.focus_set()

    def interrupt(self, event=None):
        proc = self.process
        if proc is None:
            return
        try:
            if os.name == "nt":
                proc.terminate()
            else:
                os.killpg(proc.pid, signal.SIGINT)
        except ProcessLookupError:
            pass
        except OSError as error:
            self.print_output(str(error), "#ff5555")
        return "break"

    def close(self):
        self.closed.set()
        if self.process:
            try:
                if os.name == "nt":
                    self.process.terminate()
                else:
                    os.killpg(self.process.pid, signal.SIGTERM)
            except OSError:
                pass
        super().close()

    def show_help(self):
        help_text = """Доступные команды:
  Работа с файлами:
    ls / dir               - список файлов и папок
    cd <папка>             - сменить директорию
    pwd                    - текущая директория
    mkdir <имя>            - создать папку
    rm <файл>              - удалить файл/папку (безвозвратно!)
    trash <файл>           - переместить в корзину
    restore <файл>         - восстановить из корзины
    emptytrash             - очистить корзину

  Программирование:
    python / py <файл>     - выполнить Python скрипт
    python / py <код>      - выполнить Python код
    node / js <файл>       - выполнить Node.js скрипт
    node / js <код>        - выполнить Node.js код
    pip <install/uninstall/list/freeze> - управление пакетами Python
    venv <create/activate> - работа с виртуальными окружениями

  Система:
    sysinfo                - информация о системе
    firefox [URL]          - открыть Firefox
    stasya                 - открыть StasyaVPN
    downloads              - папка загрузок
    mem                    - использование памяти
    cpu                    - загрузка процессора
    disk                   - информация о дисках
    tasklist               - список открытых окон
    kill <имя>             - закрыть окно по имени

  Утилиты:
    echo <текст>           - вывести текст
    clear                  - очистить экран
    calc                   - открыть калькулятор
    edit <файл>            - открыть редактор
    view <файл>            - просмотр изображения
    history                - показать историю команд
    alias <имя=команда>    - создать алиас

  Прочее:
    skylauncher            - открыть SkyLauncher
    Ctrl+C                 - остановить выполняемую команду
    help                   - эта справка
    exit / close           - закрыть терминал
    shutdown               - выключить SkyOS
    restart                - перезагрузить SkyOS"""
        self.print_output(help_text)

    # ---------- Команды работы с файлами ----------
    def list_directory(self, args):
        try:
            items = os.listdir(self.current_dir)
            dirs = []
            files = []
            for i in items:
                full = os.path.join(self.current_dir, i)
                if os.path.isdir(full):
                    dirs.append(i + "/")
                else:
                    files.append(i)
            dirs.sort(key=str.lower)
            files.sort(key=str.lower)
            for d in dirs:
                self.print_output(f"  📁 {d}", color="#87ceeb")
            for f in files:
                self.print_output(f"  📄 {f}", color="#f0e68c")
        except Exception as ex:
            self.print_output(f"Ошибка: {ex}", color="#ff5555")

    def change_directory(self, args):
        if not args:
            self.current_dir = self.parent.SKYOS_ROOT
        else:
            path = " ".join(args)
            if (path.startswith('"') and path.endswith('"')) or (path.startswith("'") and path.endswith("'")):
                path = path[1:-1]
            new_dir = os.path.join(self.current_dir, path)
            if os.path.isdir(new_dir):
                self.current_dir = new_dir
            else:
                self.print_output(f"Папка не найдена: {path}", color="#ff5555")
        self.prompt_label.config(text=self.prompt())

    def make_directory(self, args):
        if not args:
            self.print_output("Укажите имя папки.", color="#ff5555")
            return
        name = args[0]
        path = os.path.join(self.current_dir, name)
        try:
            os.mkdir(path)
            self.print_output(f"Папка '{name}' создана.", color="#55ff55")
        except Exception as ex:
            self.print_output(f"Ошибка: {ex}", color="#ff5555")

    def remove_file(self, args):
        if len(args) != 1 or args[0] in (".", "..") or Path(args[0]).name != args[0]:
            self.print_output("Укажите одно имя файла или папки в текущем каталоге.", "#ff5555")
            return
        path = Path(self.current_dir) / args[0]
        if not path.exists() and not path.is_symlink():
            self.print_output("Файл не найден.", "#ff5555")
            return
        if not messagebox.askyesno("Удаление", f"Удалить безвозвратно {path.name}?", parent=self.win):
            return
        try:
            if path.is_symlink() or path.is_file():
                path.unlink()
            elif path.is_dir():
                shutil.rmtree(path)
        except OSError as error:
            self.print_output(str(error), "#ff5555")

    def move_to_trash(self, args):
        if not args:
            self.print_output("Укажите файл.", color="#ff5555")
            return
        name = args[0]
        src = os.path.join(self.current_dir, name)
        if not os.path.exists(src):
            self.print_output(f"'{name}' не найден.", color="#ff5555")
            return
        base = os.path.basename(src)
        dest = os.path.join(self.parent.TRASH_DIR, base)
        cnt = 1
        while os.path.exists(dest):
            n, e = os.path.splitext(base)
            dest = os.path.join(self.parent.TRASH_DIR, f"{n}_{cnt}{e}")
            cnt += 1
        try:
            shutil.move(src, dest)
            self.print_output(f"'{name}' перемещён в корзину.", color="#55ff55")
        except Exception as ex:
            self.print_output(f"Ошибка: {ex}", color="#ff5555")

    def restore_from_trash(self, args):
        if not args:
            self.print_output("Укажите файл.", color="#ff5555")
            return
        name = args[0]
        src = os.path.join(self.parent.TRASH_DIR, name)
        if not os.path.exists(src):
            self.print_output(f"'{name}' не найден в корзине.", color="#ff5555")
            return
        dest = os.path.join(self.parent.SKYOS_ROOT, name)
        cnt = 1
        while os.path.exists(dest):
            n, e = os.path.splitext(name)
            dest = os.path.join(self.parent.SKYOS_ROOT, f"{n}_{cnt}{e}")
            cnt += 1
        try:
            shutil.move(src, dest)
            self.print_output(f"'{name}' восстановлен в {dest}.", color="#55ff55")
        except Exception as ex:
            self.print_output(f"Ошибка: {ex}", color="#ff5555")

    def empty_trash(self):
        try:
            for item in os.listdir(self.parent.TRASH_DIR):
                p = os.path.join(self.parent.TRASH_DIR, item)
                if os.path.isfile(p):
                    os.remove(p)
                else:
                    shutil.rmtree(p)
            self.print_output("Корзина очищена.", color="#55ff55")
        except Exception as ex:
            self.print_output(f"Ошибка: {ex}", color="#ff5555")

    # ---------- Программирование ----------
    def get_python_cmd(self):
        if not getattr(sys, "frozen", False):
            return [sys.executable]
        for name in ("python", "python3", "py"):
            if path := shutil.which(name):
                return [path]
        return None

    def run_language(self, command, text):
        if not text:
            self.print_output("Укажите файл или код.", "#ffff55")
            return
        python = command in ("python", "py")
        exe = self.get_python_cmd() if python else ["node"]
        if not exe:
            self.print_output("Интерпретатор не найден.", "#ff5555")
            return
        try:
            args = shlex.split(text, posix=os.name != "nt")
        except ValueError:
            args = []
        if os.name == "nt":
            args = [arg[1:-1] if len(arg) > 1 and arg[0] == arg[-1] and arg[0] in ('"', "'") else arg
                    for arg in args]
        if args and (args[0].startswith("-") or os.path.isfile(os.path.join(self.current_dir, args[0]))):
            self.run_external(exe + args)
        else:
            self.run_external(exe + (["-c"] if python else ["-e"]) + [text])

    def handle_pip(self, args):
        command = self.get_python_cmd()
        if not command or not args or args[0] not in ("install", "uninstall", "list", "freeze"):
            self.print_output("Использование: pip install/uninstall/list/freeze", "#ffff55")
            return
        options = []
        if args[0] == "install":
            options = ["-i", MIRROR_URL]
            if os.name != "nt":
                options.append("--break-system-packages")
        elif args[0] == "uninstall":
            options = ["-y"]
        self.run_external(command + ["-m", "pip", args[0]] + options + args[1:])

    def handle_venv(self, args):
        if len(args) != 2 or args[0] != "create":
            self.print_output("Создание: venv create <имя>. Для запуска используйте Python из папки окружения.", "#ffff55")
            return
        command = self.get_python_cmd()
        if command:
            self.run_external(command + ["-m", "venv", args[1]])
    # ---------- Системная информация ----------
    def show_sysinfo(self):
        os_info = platform.uname()
        self.print_output(f"Система       SkyOS {self.parent.VERSION}")
        self.print_output(f"Платформа     {os_info.system} {os_info.release} · {os_info.machine}")
        if psutil:
            memory = psutil.virtual_memory()
            self.print_output(f"Память        {memory.used / 2**30:.1f} из {memory.total / 2**30:.1f} ГБ")
        self.print_output(f"Пользователь  {self.parent.current_user}")

    def show_memory(self):
        try:
            import psutil
            mem = psutil.virtual_memory()
            total_gb = mem.total / 1024**3
            avail_gb = mem.available / 1024**3
            used_gb = mem.used / 1024**3
            percent = mem.percent
            self.print_output(f"Память: всего {total_gb:.1f} ГБ, доступно {avail_gb:.1f} ГБ, используется {used_gb:.1f} ГБ ({percent:.1f}%)")
        except ImportError:
            self.print_output("Установите psutil для получения информации о памяти.", color="#ffff55")
        except Exception as ex:
            self.print_output(f"Ошибка: {ex}", color="#ff5555")

    def show_cpu(self):
        try:
            import psutil
            cpu_percent = psutil.cpu_percent(interval=None)
            cpu_count = psutil.cpu_count(logical=True)
            cpu_freq = psutil.cpu_freq()
            freq = f"{cpu_freq.current:.0f} МГц" if cpu_freq else "N/A"
            self.print_output(f"CPU: загрузка {cpu_percent}%, ядер {cpu_count}, частота {freq}")
        except ImportError:
            self.print_output("Установите psutil для получения информации о CPU.", color="#ffff55")
        except Exception as ex:
            self.print_output(f"Ошибка: {ex}", color="#ff5555")

    def show_disk(self):
        try:
            import psutil
            for part in psutil.disk_partitions():
                try:
                    usage = psutil.disk_usage(part.mountpoint)
                    total_gb = usage.total / 1024**3
                    used_gb = usage.used / 1024**3
                    free_gb = usage.free / 1024**3
                    percent = usage.percent
                    self.print_output(f"{part.device} на {part.mountpoint}: всего {total_gb:.1f} ГБ, свободно {free_gb:.1f} ГБ ({percent:.1f}%)")
                except:
                    self.print_output(f"{part.device} на {part.mountpoint}: недоступно")
        except ImportError:
            self.print_output("Установите psutil для получения информации о дисках.", color="#ffff55")
        except Exception as ex:
            self.print_output(f"Ошибка: {ex}", color="#ff5555")

    # ---------- Управление окнами ----------
    def show_tasklist(self):
        self.print_output("Запущенные окна SkyOS:")
        if self.parent.open_windows:
            for win, _ in self.parent.open_windows:
                if isinstance(win, tk.Toplevel):
                    self.print_output(f"  {win.title()}")
                elif "browser_app" in win:
                    self.print_output("  Firefox")
        else:
            self.print_output("  Нет открытых окон")

    def kill_process(self, args):
        if not args:
            self.print_output("Укажите имя окна (или часть имени).", color="#ffff55")
            return
        target = " ".join(args).lower()
        found = False
        for win, _ in self.parent.open_windows:
            if isinstance(win, tk.Toplevel):
                if target in win.title().lower():
                    title = win.title()
                    if win is not self.win:
                        win.skyos_app.close()
                    self.print_output(f"Окно '{title}' закрыто.", color="#55ff55")
                    if win is self.win:
                        self.close()
                    found = True
                    break
            elif "browser_app" in win and target in ("firefox", "браузер", "web"):
                win["browser_app"].close()
                self.print_output("Firefox закрыт.", color="#55ff55")
                found = True
                break
        if not found:
            self.print_output(f"Окно с именем '{target}' не найдено.", color="#ff5555")

    def edit_file(self, args):
        if args:
            self.parent.open_editor(os.path.join(self.current_dir, args[0]))
        else:
            self.parent.open_editor()

    def view_image(self, args):
        if args:
            self.parent.open_image_viewer(os.path.join(self.current_dir, args[0]))
        else:
            self.print_output("Укажите файл изображения.", color="#ffff55")

    # ---------- История и алиасы ----------
    def show_history(self):
        if self.history:
            for i, cmd in enumerate(self.history, 1):
                self.print_output(f"{i:3}  {cmd}")
        else:
            self.print_output("История пуста.")

    def handle_alias(self, args):
        if not args:
            self.print_output("Текущие алиасы:", color="#ffff55")
            for k, v in self.aliases.items():
                self.print_output(f"  {k} = {v}")
            return
        arg = " ".join(args)
        if "=" in arg:
            name, value = arg.split("=", 1)
            name = name.strip()
            value = value.strip()
            self.aliases[name] = value
            self.print_output(f"Алиас {name} создан: {value}", color="#55ff55")
        else:
            self.print_output("Формат: alias имя=команда", color="#ffff55")



# ==================== Системный монитор ====================
class SystemMonitorApp(AppWindow):
    def __init__(self, parent):
        super().__init__(parent, "Системный монитор", 700, 500)
        self.parent = parent
        self.create_widgets()
        self.update_stats()

    def create_widgets(self):
        # Проверка наличия psutil
        try:
            import psutil
            self.psutil_available = True
        except ImportError:
            self.psutil_available = False
            ttk.Label(self.body, text="Библиотека psutil не установлена.\nУстановите: pip install psutil\n\nОтображение информации будет ограничено.",
                     foreground="red").pack(pady=20)
            return

        # Основной фрейм
        main_frame = ttk.Frame(self.body)
        main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # CPU
        cpu_frame = ttk.LabelFrame(main_frame, text="Процессор (CPU)")
        cpu_frame.pack(fill=tk.X, pady=5)
        self.cpu_percent = ttk.Label(cpu_frame, text="Загрузка: 0%")
        self.cpu_percent.pack(side=tk.LEFT, padx=5)
        self.cpu_count = ttk.Label(cpu_frame, text=f"Ядер: {psutil.cpu_count(logical=True)}")
        self.cpu_count.pack(side=tk.RIGHT, padx=5)

        # RAM
        ram_frame = ttk.LabelFrame(main_frame, text="Оперативная память (RAM)")
        ram_frame.pack(fill=tk.X, pady=5)
        self.ram_used = ttk.Label(ram_frame, text="Использовано: 0 MB")
        self.ram_used.pack(side=tk.LEFT, padx=5)
        self.ram_total = ttk.Label(ram_frame, text="Всего: 0 MB")
        self.ram_total.pack(side=tk.RIGHT, padx=5)

        # Диски
        disk_frame = ttk.LabelFrame(main_frame, text="Диски")
        disk_frame.pack(fill=tk.X, pady=5)
        self.disks_text = scrolledtext.ScrolledText(disk_frame, height=4, wrap=tk.NONE, bg=self.entry_bg, fg=self.fg)
        self.disks_text.pack(fill=tk.X, padx=5, pady=5)

        # Сеть
        net_frame = ttk.LabelFrame(main_frame, text="Сеть")
        net_frame.pack(fill=tk.X, pady=5)
        self.net_sent = ttk.Label(net_frame, text="Отправлено: 0 MB")
        self.net_sent.pack(anchor=tk.W, padx=5)
        self.net_recv = ttk.Label(net_frame, text="Получено: 0 MB")
        self.net_recv.pack(anchor=tk.W, padx=5)

        # Выделение памяти для SkyOS
        mem_frame = ttk.LabelFrame(main_frame, text="Выделение памяти для SkyOS")
        mem_frame.pack(fill=tk.X, pady=5)

        self.memory_reserve = tk.IntVar(value=512)  # МБ по умолчанию
        scale = ttk.Scale(mem_frame, from_=0, to=4096, orient=tk.HORIZONTAL, variable=self.memory_reserve, command=self.update_reserve_label)
        scale.pack(fill=tk.X, padx=5, pady=5)
        self.reserve_label = ttk.Label(mem_frame, text="512 МБ")
        self.reserve_label.pack()

        f = ttk.Frame(mem_frame); f.pack(pady=5)
        ttk.Button(f, text="Применить", command=self.apply_memory_reserve).pack(side=tk.LEFT, padx=4)
        ttk.Button(f, text="Очистить память SkyOS", command=self.collect_memory).pack(side=tk.LEFT, padx=4)

        # Статус
        self.status = ttk.Label(self.body, text="", anchor=tk.W)
        self.status.pack(fill=tk.X)

    def collect_memory(self):
        import gc
        count = gc.collect()
        self.status.config(text=f"Освобождено объектов Python: {count}")

    def update_reserve_label(self, val):
        self.reserve_label.config(text=f"{int(float(val))} МБ")

    def apply_memory_reserve(self):
        reserve_mb = self.memory_reserve.get()
        # Сохраняем настройку в родительском объекте (SkyOS)
        self.parent.memory_reserve = reserve_mb
        # Здесь можно реализовать логику принудительного освобождения памяти или предупреждения
        play_sound("success")
        self.status.config(text=f"Резерв памяти установлен: {reserve_mb} МБ")

    def update_stats(self):
        if not self.psutil_available:
            return

        import psutil

        # CPU
        cpu = psutil.cpu_percent(interval=None)
        self.cpu_percent.config(text=f"Загрузка: {cpu:.1f}%")

        # RAM
        mem = psutil.virtual_memory()
        used_mb = mem.used / 1024 / 1024
        total_mb = mem.total / 1024 / 1024
        self.ram_used.config(text=f"Использовано: {used_mb:.0f} МБ ({mem.percent:.1f}%)")
        self.ram_total.config(text=f"Всего: {total_mb:.0f} МБ")

        # Диски
        self.disks_text.delete(1.0, tk.END)
        for part in psutil.disk_partitions():
            try:
                usage = psutil.disk_usage(part.mountpoint)
                free_gb = usage.free / 1024 / 1024 / 1024
                total_gb = usage.total / 1024 / 1024 / 1024
                percent = usage.percent
                self.disks_text.insert(tk.END, f"{part.device} {part.mountpoint} – {free_gb:.1f} ГБ свободно из {total_gb:.1f} ГБ ({percent:.1f}%)\n")
            except:
                self.disks_text.insert(tk.END, f"{part.device} {part.mountpoint} – недоступно\n")

        # Сеть
        net = psutil.net_io_counters()
        if net is None:
            self.net_sent.config(text="Нет сетевых интерфейсов")
            self.net_recv.config(text="")
            self.win.after(1000, self.update_stats)
            return
        sent_mb = net.bytes_sent / 1024 / 1024
        recv_mb = net.bytes_recv / 1024 / 1024
        self.net_sent.config(text=f"Отправлено: {sent_mb:.1f} МБ")
        self.net_recv.config(text=f"Получено: {recv_mb:.1f} МБ")

        # Проверка выделенной памяти
        if hasattr(self.parent, 'memory_reserve'):
            reserve = self.parent.memory_reserve
            # Если свободной памяти меньше резерва, выдаём предупреждение
            free_mb = mem.available / 1024 / 1024
            if free_mb < reserve:
                self.status.config(text=f"⚠️ ВНИМАНИЕ: свободно только {free_mb:.0f} МБ, что меньше резерва {reserve} МБ!", foreground="orange")
            else:
                self.status.config(text=f"✓ Свободно: {free_mb:.0f} МБ, резерв {reserve} МБ соблюдается", foreground="green")

        # Обновление каждую секунду
        self.win.after(1000, self.update_stats)

    def update_stats_stub(self):
        pass


# ==================== Калькулятор ====================
class CalculatorApp(AppWindow):
    def __init__(self, parent):
        super().__init__(parent, "Калькулятор", 350, 450)
        self.exp = ""
        self.create_widgets()

    def create_widgets(self):
        self.var = tk.StringVar()
        e = tk.Entry(self.body, textvariable=self.var, font=("Arial", 20), justify=tk.RIGHT, bd=10, bg=self.entry_bg, fg=self.fg)
        e.grid(row=0, column=0, columnspan=4, sticky="nsew")
        btns = [
            '7', '8', '9', '/', 
            '4', '5', '6', '*', 
            '1', '2', '3', '-', 
            '0', '.', '=', '+', 
            'C', '←', '√', '^'
        ]
        r = 1
        c = 0
        for b in btns:
            if b == '=':
                cmd = self.calc
            elif b == 'C':
                cmd = self.clear
            elif b == '←':
                cmd = self.back
            elif b == '√':
                cmd = self.sqrt
            elif b == '^':
                cmd = lambda: self.add('**')
            else:
                cmd = lambda x=b: self.add(x)
            btn = tk.Button(self.body, text=b, font=("Arial", 14), command=cmd, bg=self.button_bg, fg=self.button_fg)
            btn.grid(row=r, column=c, sticky="nsew", padx=2, pady=2)
            c += 1
            if c > 3:
                c = 0
                r += 1
        for i in range(4):
            self.body.grid_columnconfigure(i, weight=1)
        for i in range(1, 6):
            self.body.grid_rowconfigure(i, weight=1)

    def evaluate(self):
        import ast
        import operator
        operators = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
                     ast.Div: operator.truediv, ast.Pow: operator.pow}

        def calculate(node):
            if isinstance(node, ast.Constant) and type(node.value) in (float, int):
                return float(node.value)
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
                value = calculate(node.operand)
                return -value if isinstance(node.op, ast.USub) else value
            if isinstance(node, ast.BinOp) and type(node.op) in operators:
                return operators[type(node.op)](calculate(node.left), calculate(node.right))
            raise ValueError("Недопустимое выражение")

        expression = self.var.get()
        if len(expression) > 256:
            raise ValueError("Слишком длинное выражение")
        value = calculate(ast.parse(expression, mode="eval").body)
        if isinstance(value, complex):
            raise ValueError("Комплексное число")
        return int(value) if value.is_integer() else value

    def add(self, val):

        self.exp = self.var.get() + str(val)
        self.var.set(self.exp)

    def calc(self):
        try:
            res = self.evaluate()
            self.var.set(res)
            self.exp = str(res)
        except:
            self.var.set("Ошибка")
            self.exp = ""

    def clear(self):
        self.exp = ""
        self.var.set("")

    def back(self):
        self.exp = self.var.get()[:-1]
        self.var.set(self.exp)

    def sqrt(self):
        try:
            res = self.evaluate() ** 0.5
            self.var.set(res)
            self.exp = str(res)
        except:
            self.var.set("Ошибка")


# ==================== Текстовый редактор ====================
class EditorApp(AppWindow):
    def __init__(self, parent, filepath=None):
        super().__init__(parent, "Текстовый редактор", 800, 600)
        self.fp = filepath
        self.create_widgets()
        if filepath and os.path.isfile(filepath):
            self.load_file()

    def create_widgets(self):
        menubar = tk.Menu(self.win)
        self.win.config(menu=menubar)
        fm = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Файл", menu=fm)
        fm.add_command(label="Открыть", command=self.open_file)
        fm.add_command(label="Сохранить", command=self.save_file)
        fm.add_command(label="Сохранить как...", command=self.save_as_file)
        fm.add_separator()
        fm.add_command(label="Выход", command=self.close)
        em = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Правка", menu=em)
        em.add_command(label="Копировать", command=lambda: self.win.focus_get().event_generate("<<Copy>>"))
        em.add_command(label="Вставить", command=lambda: self.win.focus_get().event_generate("<<Paste>>"))
        em.add_command(label="Вырезать", command=lambda: self.win.focus_get().event_generate("<<Cut>>"))
        fm.add_command(label="Поиск", command=self.search)

        self.text = scrolledtext.ScrolledText(self.body, wrap=tk.WORD, bg="#1e1e1e", fg="#ffffff", insertbackground="white", font=("Courier", 12), undo=True)
        self.text.pack(fill=tk.BOTH, expand=True)

        self.text.tag_configure("keyword", foreground="#ff79c6")
        self.text.tag_configure("string", foreground="#f1fa8c")
        self.text.tag_configure("comment", foreground="#6272a4")
        self.text.tag_configure("number", foreground="#bd93f9")
        self.text.bind("<KeyRelease>", self.highlight)

    def highlight(self, event=None):
        # Простая подсветка для Python
        content = self.text.get(1.0, tk.END)
        for tag in ["keyword", "string", "comment", "number"]:
            self.text.tag_remove(tag, 1.0, tk.END)

        keywords = ["def", "class", "if", "else", "elif", "for", "while", "try", "except", "finally", "with", "as", "import", "from", "return", "yield", "break", "continue", "pass", "lambda", "True", "False", "None"]
        for kw in keywords:
            start = 1.0
            while True:
                pos = self.text.search(r'\y' + kw + r'\y', start, tk.END, regexp=True)
                if not pos:
                    break
                end = f"{pos}+{len(kw)}c"
                self.text.tag_add("keyword", pos, end)
                start = end

    def search(self):
        word = simpledialog.askstring("Поиск", "Введите текст для поиска:")
        if word:
            self.text.tag_remove("search", 1.0, tk.END)
            start = 1.0
            while True:
                pos = self.text.search(word, start, tk.END)
                if not pos:
                    break
                end = f"{pos}+{len(word)}c"
                self.text.tag_add("search", pos, end)
                start = end
            self.text.tag_config("search", background="yellow", foreground="black")

    def load_file(self):
        try:
            with open(self.fp, "r", encoding="utf-8") as f:
                self.text.insert(1.0, f.read())
            self.set_title(f"Текстовый редактор - {os.path.basename(self.fp)}")
            self.highlight()
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить файл: {e}")

    def open_file(self):
        p = filedialog.askopenfilename(initialdir=self.parent.SKYOS_ROOT, filetypes=[("Текстовые файлы","*.txt"),("Python","*.py"),("Все файлы","*.*")])
        if p:
            self.fp = p
            self.text.delete(1.0, tk.END)
            self.load_file()

    def save_file(self):
        if self.fp:
            try:
                destination = Path(self.fp)
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent,
                                                 delete=False) as output:
                    output.write(self.text.get("1.0", "end-1c"))
                temp = Path(output.name)
                if destination.exists():
                    shutil.copymode(destination, temp)
                temp.replace(destination)

                play_sound("success")
            except Exception as e:
                play_sound("error")
                messagebox.showerror("Ошибка", f"Не удалось сохранить файл: {e}")
        else:
            self.save_as_file()

    def save_as_file(self):
        p = filedialog.asksaveasfilename(initialdir=self.parent.SKYOS_ROOT, defaultextension=".txt", filetypes=[("Текстовые файлы","*.txt"),("Python","*.py"),("Все файлы","*.*")])
        if p:
            self.fp = p
            self.save_file()
            self.set_title(f"Текстовый редактор - {os.path.basename(self.fp)}")


# ==================== Просмотр изображений ====================
class ImageViewerApp(AppWindow):
    def __init__(self, parent, filepath=None):
        super().__init__(parent, "Просмотр изображений", 800, 600)
        self.fp = filepath
        self.img = None
        self.photo = None
        self.create_widgets()
        if filepath and os.path.isfile(filepath) and parent.PIL_AVAILABLE:
            self.load_image(filepath)

    def create_widgets(self):
        toolbar = ttk.Frame(self.body)
        toolbar.pack(fill=tk.X)
        ttk.Button(toolbar, text="Открыть", command=self.open_image).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Увеличить", command=self.zoom_in).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Уменьшить", command=self.zoom_out).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="По размеру", command=self.fit).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="↻ Поворот 90°", command=self.rotate_90).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="📐 Размер", command=self.resize_img).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="✂️ Обрезать 10%", command=self.crop_center).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="💾 Сохранить", command=self.save_img).pack(side=tk.LEFT, padx=2)
        self.canvas = tk.Canvas(self.body, bg=self.bg, highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.image_on_canvas = None

    def load_image(self, p):
        try:
            self.img = Image.open(p)
            self.orig = self.img.copy()
            self.display()
            self.set_title(f"Просмотр - {os.path.basename(p)}")
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить: {e}")

    def display(self):
        if self.img:
            self.photo = ImageTk.PhotoImage(self.img)
            if self.image_on_canvas:
                self.canvas.delete(self.image_on_canvas)
            self.canvas.update_idletasks()
            self.image_on_canvas = self.canvas.create_image(self.canvas.winfo_width() // 2, self.canvas.winfo_height() // 2, image=self.photo, anchor=tk.CENTER)
            self.canvas.config(scrollregion=self.canvas.bbox(tk.ALL))

    def rotate_90(self):
        if self.img:
            self.orig = self.orig.rotate(-90, expand=True)
            self.img = self.orig.copy(); self.display()
    def resize_img(self):
        if self.img:
            w, h = self.orig.size
            nw = simpledialog.askinteger("Размер", f"Новая ширина (сейчас {w}px):", initialvalue=w, parent=self.win)
            if nw and nw > 10:
                nh = int(h * (nw / w))
                self.orig = self.orig.resize((nw, nh), Image.Resampling.LANCZOS)
                self.img = self.orig.copy(); self.display()
    def crop_center(self):
        if self.img:
            w, h = self.orig.size
            dx, dy = int(w * 0.05), int(h * 0.05)
            if w - 2*dx > 20 and h - 2*dy > 20:
                self.orig = self.orig.crop((dx, dy, w - dx, h - dy))
                self.img = self.orig.copy(); self.display()
    def save_img(self):
        if self.orig:
            p = filedialog.asksaveasfilename(initialdir=self.parent.PICTURES_DIR, defaultextension=".png", filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg")])
            if p:
                self.orig.save(p); play_sound("success"); messagebox.showinfo("Готово", f"Сохранено: {p}", parent=self.win)
    def open_image(self):
        p = filedialog.askopenfilename(initialdir=self.parent.PICTURES_DIR, filetypes=[("Изображения","*.jpg *.jpeg *.png *.gif *.bmp"),("Все файлы","*.*")])
        if p:
            self.load_image(p)

    def zoom_in(self):
        if self.img:
            w, h = self.img.size
            self.img = self.orig.resize((int(w * 1.2), int(h * 1.2)))
            self.display()

    def zoom_out(self):
        if self.img:
            w, h = self.img.size
            self.img = self.orig.resize((int(w * 0.8), int(h * 0.8)))
            self.display()

    def fit(self):
        if self.img:
            cw = self.canvas.winfo_width()
            ch = self.canvas.winfo_height()
            iw, ih = self.orig.size
            r = min(cw / iw, ch / ih)
            nw, nh = int(iw * r), int(ih * r)
            self.img = self.orig.resize((nw, nh))
            self.display()


# ==================== Медиаплеер (исправленный) ====================
# ==================== Медиаплеер (исправленный) ====================
class MediaPlayerApp(AppWindow):
    def __init__(self, parent, filepath=None):
        super().__init__(parent, "Медиаплеер", 900, 600)
        self.parent = parent
        self.current_file = None
        self.playlist = []
        self.current_index = -1
        self.playing = False
        self.paused = False
        self.volume = 50
        self.fullscreen = False
        self.vlc_instance = None
        self.player = None
        self.update_timer = None
        self.is_video = False
        self.vlc_available = False
        self.vlc = None
        self.win.bind("<Escape>", self.exit_fullscreen)
        
        # Получаем путь к VLC из родительского класса или из переменной окружения
        self.vlc_path = None
        if hasattr(parent, 'VLC_PATH') and parent.VLC_PATH:
            self.vlc_path = parent.VLC_PATH
        elif 'VLC_PATH' in os.environ:
            self.vlc_path = os.environ.get('VLC_PATH')
        
        # Настраиваем пути для VLC
        self.setup_vlc_paths()
        
        # Проверяем доступность VLC
        if not self.check_vlc():
            messagebox.showerror("Ошибка", 
                "Не удалось загрузить VLC. Убедитесь, что VLC установлен.\n\n"
                "Если VLC уже установлен, проверьте настройки в папке SkyOS_User\\VLC")
            self.close()
            return
        
        self.create_widgets()
        if filepath and os.path.isfile(filepath):
            self.add_to_playlist(filepath)
            self.load_file(0)

    def setup_vlc_paths(self):
        """Настраивает пути для VLC (дублирование для надёжности)."""
        if VLC_PATH and os.path.exists(os.path.join(VLC_PATH, "libvlc.dll")):
            os.environ['PATH'] = VLC_PATH + os.pathsep + os.environ.get('PATH', '')
            plugins_dir = os.path.join(VLC_PATH, "plugins")
            if os.path.exists(plugins_dir):
                os.environ['VLC_PLUGIN_PATH'] = plugins_dir
            return True
        return False
            
    def check_vlc(self):
        """Проверяет доступность VLC."""
        global VLC_PATH  # Добавьте эту строку
        
        # Сначала пробуем использовать путь из родительского объекта
        if hasattr(self.parent, 'VLC_PATH') and self.parent.VLC_PATH:
            vlc_path = self.parent.VLC_PATH
        else:
            vlc_path = VLC_PATH
        
        # Если путь есть, добавляем его в PATH
        if vlc_path and os.path.exists(os.path.join(vlc_path, "libvlc.dll")):
            os.environ['PATH'] = vlc_path + os.pathsep + os.environ.get('PATH', '')
            plugins_dir = os.path.join(vlc_path, "plugins")
            if os.path.exists(plugins_dir):
                os.environ['VLC_PLUGIN_PATH'] = plugins_dir
        
        try:
            import vlc
            self.vlc = vlc
            # Пробуем создать экземпляр
            test = self.vlc.Instance()
            if test:
                test.release()
                self.vlc_available = True
                print("VLC успешно загружен")
                return True
            else:
                print("VLC.Instance() вернул None")
        except ImportError as e:
            print(f"Ошибка импорта vlc: {e}")
        except Exception as e:
            print(f"Ошибка загрузки VLC: {e}")
        
        self.vlc_available = False
        return False

    def create_widgets(self):
        # Основной фрейм
        main_frame = ttk.Frame(self.body)
        main_frame.pack(fill=tk.BOTH, expand=True)

        # Видео область
        self.video_frame = ttk.Frame(main_frame)
        self.video_frame.pack(fill=tk.BOTH, expand=True)

        # Информация о текущем файле
        self.info_label = ttk.Label(main_frame, text="", font=("Arial", 10))
        self.info_label.pack(fill=tk.X)

        # Панель управления
        self.control_frame = ttk.Frame(self.body)
        self.control_frame.pack(fill=tk.X, padx=5, pady=5)

        # Кнопки управления
        btn_frame = ttk.Frame(self.control_frame)
        btn_frame.pack(side=tk.LEFT)

        self.play_btn = ttk.Button(btn_frame, text="▶", command=self.play_pause, width=3)
        self.play_btn.pack(side=tk.LEFT, padx=2)

        self.stop_btn = ttk.Button(btn_frame, text="⏹", command=self.stop, width=3)
        self.stop_btn.pack(side=tk.LEFT, padx=2)

        ttk.Button(btn_frame, text="⏮", command=self.prev, width=3).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text="⏭", command=self.next, width=3).pack(side=tk.LEFT, padx=2)

        # Прогресс
        progress_frame = ttk.Frame(self.control_frame)
        progress_frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

        self.time_label = ttk.Label(progress_frame, text="00:00 / 00:00")
        self.time_label.pack(side=tk.TOP)

        self.progress_scale = ttk.Scale(progress_frame, from_=0, to=100, orient=tk.HORIZONTAL, command=self.seek)
        self.progress_scale.pack(fill=tk.X)

        # Громкость
        vol_frame = ttk.Frame(self.control_frame)
        vol_frame.pack(side=tk.RIGHT)

        ttk.Label(vol_frame, text="🔊").pack(side=tk.LEFT)
        self.volume_scale = ttk.Scale(vol_frame, from_=0, to=100, orient=tk.HORIZONTAL, command=self.set_volume)
        self.volume_scale.set(self.volume)
        self.volume_scale.pack(side=tk.LEFT, padx=5)
        self.volume_label = ttk.Label(vol_frame, text=f"{self.volume}%")
        self.volume_label.pack(side=tk.LEFT)

        # Плейлист
        self.playlist_frame = ttk.LabelFrame(self.body, text="Плейлист")
        self.playlist_frame.pack(fill=tk.X, expand=False, padx=5, pady=5)

        playlist_controls = ttk.Frame(self.playlist_frame)
        playlist_controls.pack(fill=tk.X)

        ttk.Button(playlist_controls, text="➕ Добавить файлы", command=self.add_files).pack(side=tk.LEFT, padx=2)
        ttk.Button(playlist_controls, text="➕ Добавить папку", command=self.add_folder).pack(side=tk.LEFT, padx=2)
        ttk.Button(playlist_controls, text="🗑️ Очистить", command=self.clear_playlist).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text="⛶", command=self.toggle_fullscreen, width=3).pack(side=tk.LEFT, padx=2)

        self.playlist_listbox = tk.Listbox(self.playlist_frame, bg=self.entry_bg, fg=self.fg, height=5)
        self.playlist_listbox.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.playlist_listbox.bind("<Double-Button-1>", self.play_selected)

        # Статус
        self.status = ttk.Label(self.body, text="Готов")
        self.status.pack(fill=tk.X)

        # Привязка клавиш
        self.win.bind("<space>", lambda e: self.play_pause())
        self.win.bind("<F11>", self.toggle_fullscreen)

    def add_files(self):
        files = filedialog.askopenfilenames(
            initialdir=self.parent.DOWNLOADS_DIR,
            title="Выберите медиафайлы",
            filetypes=[
                ("Все медиафайлы", "*.mp3 *.wav *.ogg *.flac *.m4a *.mp4 *.avi *.mkv *.mov *.wmv *.webm *.flv"),
                ("Аудио", "*.mp3 *.wav *.ogg *.flac *.m4a"),
                ("Видео", "*.mp4 *.avi *.mkv *.mov *.wmv *.webm *.flv"),
                ("🗿Все файлы🗿", "*.*")
            ]
        )
        for f in files:
            self.add_to_playlist(f)

    def add_folder(self):
        folder = filedialog.askdirectory(
            initialdir=self.parent.DOWNLOADS_DIR,
            title="Выберите папку с медиафайлами"
        )
        if folder:
            for root, _dirs, files in os.walk(folder):
                for file in files:
                    if file.lower().endswith(('.mp3', '.wav', '.ogg', '.flac', '.m4a', 
                                              '.mp4', '.avi', '.mkv', '.mov', '.wmv', '.webm', '.flv')):
                        self.add_to_playlist(os.path.join(root, file))

    def add_to_playlist(self, filepath):
        self.playlist.append(filepath)
        self.playlist_listbox.insert(tk.END, os.path.basename(filepath))
        if self.current_index == -1:
            self.current_index = 0

    def clear_playlist(self):
        self.stop()
        self.playlist.clear()
        self.playlist_listbox.delete(0, tk.END)
        self.current_index = -1
        self.current_file = None
        self.info_label.config(text="")

    def load_file(self, index):
        """Загружает файл из плейлиста по индексу."""
        if not (0 <= index < len(self.playlist)):
            return
        
        self.stop()
        self.current_index = index
        self.current_file = self.playlist[index]
        if self.player:
            self.player.release()
        if self.vlc_instance:
            self.vlc_instance.release()
        self.player = self.vlc_instance = None
        ext = os.path.splitext(self.current_file)[1].lower()
        self.is_video = ext in ['.mp4', '.avi', '.mkv', '.mov', '.wmv', '.webm', '.flv']
        
        try:
            # Повторно проверяем VLC, если вдруг не загрузился
            if not self.vlc_available or self.vlc is None:
                self.check_vlc()
                if not self.vlc_available:
                    raise Exception("VLC не доступен")
            
            self.vlc_instance = self.vlc.Instance()
            if self.vlc_instance is None:
                raise Exception("Не удалось создать экземпляр VLC.Instance()")
            
            self.player = self.vlc_instance.media_player_new()
            if self.player is None:
                raise Exception("Не удалось создать media_player")
            
            media = self.vlc_instance.media_new(self.current_file)
            self.player.set_media(media)
            if self.is_video:
                self.video_frame.update_idletasks()
                if os.name == "nt":
                    self.player.set_hwnd(self.video_frame.winfo_id())
                else:
                    self.player.set_xwindow(self.video_frame.winfo_id())
            
            
            self.player.audio_set_volume(self.volume)
            self.info_label.config(text=f"▶ {os.path.basename(self.current_file)}")
            self.play_pause()
            
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить файл:\n{e}")
            import traceback
            traceback.print_exc()

    def play_pause(self):
        if not self.player:
            if self.current_index >= 0:
                self.load_file(self.current_index)
            else:
                return
        
        if self.player.is_playing():
            self.player.pause()
            self.playing = False
            self.paused = True
            self.play_btn.config(text="▶")
            if self.update_timer:
                self.win.after_cancel(self.update_timer)
                self.update_timer = None
        else:
            self.player.play()
            self.playing = True
            self.paused = False
            self.play_btn.config(text="⏸")
            self.update_progress()

    def stop(self):
        if self.player:
            self.player.stop()
            self.playing = False
            self.paused = False
            self.play_btn.config(text="▶")
            self.progress_scale.set(0)
            self.time_label.config(text="00:00 / 00:00")
            if self.update_timer:
                self.win.after_cancel(self.update_timer)
                self.update_timer = None

    def seek(self, value):
        if self.player:
            self.player.set_position(float(value) / 100)

    def set_volume(self, value):
        self.volume = int(float(value))
        if self.player:
            self.player.audio_set_volume(self.volume)
        self.volume_label.config(text=f"{self.volume}%")

    def update_progress(self):
        if self.player and self.player.is_playing():
            length = self.player.get_length()
            pos = self.player.get_position()
            if length > 0 and pos >= 0:
                if not self.progress_scale.instate(['pressed']):
                    self.progress_scale.set(pos * 100)
                current_time = int(pos * length / 1000)
                total_time = int(length / 1000)
                self.time_label.config(text=f"{self.format_time(current_time)} / {self.format_time(total_time)}")
            self.update_timer = self.win.after(500, self.update_progress)
        else:
            self.update_timer = None

    def format_time(self, seconds):
        h = seconds // 3600
        m = (seconds % 3600) // 60
        s = seconds % 60
        if h > 0:
            return f"{h}:{m:02d}:{s:02d}"
        else:
            return f"{m:02d}:{s:02d}"

    def prev(self):
        if self.playlist and self.current_index > 0:
            self.current_index -= 1
            self.load_file(self.current_index)

    def next(self):
        if self.playlist and self.current_index < len(self.playlist) - 1:
            self.current_index += 1
            self.load_file(self.current_index)
        elif self.playlist and self.current_index == len(self.playlist) - 1:
            self.current_index = 0
            self.load_file(self.current_index)

    def play_selected(self, event):
        sel = self.playlist_listbox.curselection()
        if sel:
            self.current_index = sel[0]
            self.load_file(self.current_index)

    def toggle_fullscreen(self, event=None):
        """Переключает полноэкранный режим видео."""
        if not self.player or not self.is_video:
            return

        self.fullscreen = not self.fullscreen
        self.player.set_fullscreen(self.fullscreen)

        if self.fullscreen:
            # Скрываем панель управления и меню, убираем рамку окна
            self.control_frame.pack_forget()
            self.playlist_frame.pack_forget()
            self.header.pack_forget()
            self.win.attributes('-fullscreen', True)
            self.win.focus_set()  # Чтобы клавиши работали
        else:
            # Восстанавливаем обычный вид
            self.header.pack(before=self.body, fill=tk.X)
            self.win.attributes('-fullscreen', False)
            self.control_frame.pack(fill=tk.X, padx=5, pady=5)
            self.playlist_frame.pack(fill=tk.X, expand=False, padx=5, pady=5)

    def close(self):
        self.stop()
        if self.player:
            try: self.player.release()
            except: pass
        if self.vlc_instance:
            try: self.vlc_instance.release()
            except: pass
        super().close()

    def exit_fullscreen(self, event=None):
        if self.fullscreen:
            self.fullscreen = False
            self.player.set_fullscreen(False)
            self.header.pack(before=self.body, fill=tk.X)
            self.win.attributes('-fullscreen', False)
            self.control_frame.pack(fill=tk.X, padx=5, pady=5)
            self.playlist_frame.pack(fill=tk.X, expand=False, padx=5, pady=5)

                
# ==================== Менеджер ярлыков ====================
class ShortcutManager:
    """Управляет созданием и обработкой ярлыков .sklnk."""
    
    SHORTCUT_EXT = ".sklnk"
    
    def __init__(self, skyos):
        self.skyos = skyos
    
    def create_shortcut(self, target_path, name=None, icon=None):
        """
        Создаёт файл ярлыка на рабочем столе.
        target_path: полный путь к цели (файл/папка/URL)
        name: отображаемое имя (если None, берётся из целевого имени)
        icon: путь к значку (опционально)
        """
        if name is None:
            name = os.path.basename(target_path)
            if not name:  # для URL
                name = "Ссылка"
        
        # Убираем недопустимые символы в имени файла
        safe_name = "".join(c for c in name if c.isalnum() or c in (' ', '.', '_', '-')).rstrip()
        if not safe_name:
            safe_name = "Shortcut"
        
        # Формируем имя файла ярлыка
        filename = safe_name + self.SHORTCUT_EXT
        filepath = os.path.join(self.skyos.DESKTOP_DIR, filename)
        
        # Если файл уже существует, добавляем номер
        counter = 1
        while os.path.exists(filepath):
            filename = f"{safe_name}_{counter}{self.SHORTCUT_EXT}"
            filepath = os.path.join(self.skyos.DESKTOP_DIR, filename)
            counter += 1
        
        # Данные ярлыка
        shortcut_data = {
            "target": target_path,
            "name": name,
            "icon": icon,
            "created": datetime.now().isoformat()
        }
        
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(shortcut_data, f, ensure_ascii=False, indent=2)
            return filepath
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось создать ярлык:\n{e}")
            return None
    
    def resolve_shortcut(self, shortcut_path):
        """Читает файл ярлыка и возвращает цель (или None при ошибке)."""
        try:
            with open(shortcut_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return data.get("target")
        except:
            return None
    
    def open_shortcut(self, shortcut_path):
        """Открывает цель ярлыка."""
        target = self.resolve_shortcut(shortcut_path)
        if not target:
            messagebox.showerror("Ошибка", "Не удалось прочитать ярлык или цель не указана.")
            return False
        
        # Проверяем, является ли цель URL
        if target.startswith(("http://", "https://", "ftp://")):
            self.skyos.open_browser(target)
            return True
        
        # Локальный путь
        if not os.path.exists(target):
            messagebox.showerror("Ошибка", f"Цель не существует:\n{target}")
            return False
        
        return self.skyos.file_association_manager.open_file(target)
    
    def get_shortcut_info(self, shortcut_path):
        """Возвращает словарь с данными ярлыка (имя, цель, иконка)."""
        try:
            with open(shortcut_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            return None

                    
class Firefox:
    def __init__(self, desktop):
        self.desktop = desktop
        self.profile = Path(desktop.USER_ROOT) / "Firefox"
        self.downloads = Path(desktop.DOWNLOADS_DIR).absolute()
        self.process = None
        self.win_ref = {"browser_app": self}

    @staticmethod
    def executable():
        for name in ("firefox-esr", "firefox", "firefox.exe"):
            binary = shutil.which(name)
            if binary:
                return binary
        if os.name == "nt":
            for key in ("ProgramFiles", "ProgramFiles(x86)"):
                binary = Path(os.environ.get(key, "")) / "Mozilla Firefox" / "firefox.exe"
                if binary.is_absolute() and binary.is_file():
                    return str(binary)
        raise FileNotFoundError("Установите Firefox ESR (пакет firefox-esr).")

    def configure(self):
        self.profile.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.downloads.mkdir(parents=True, exist_ok=True)
        prefs = self.profile / "user.js"
        settings = {
            "browser.download.folderList": 2,
            "browser.download.dir": str(self.downloads),
            "browser.download.useDownloadDir": True,
            "browser.download.start_downloads_in_tmp_dir": False,
            "browser.shell.checkDefaultBrowser": False,
        }
        begin, end = "// SkyOS downloads begin", "// SkyOS downloads end"
        previous = prefs.read_text(encoding="utf-8") if prefs.exists() else ""
        previous = re.sub(re.escape(begin) + ".*?" + re.escape(end), "", previous, flags=re.DOTALL)
        values = [f'user_pref("{key}", {json.dumps(value)});' for key, value in settings.items()]
        content = "\n".join([previous.rstrip(), begin, *values, end, ""])
        with tempfile.NamedTemporaryFile("w", dir=self.profile, encoding="utf-8", delete=False) as tmp:
            tmp.write(content)
        os.replace(tmp.name, prefs)

    def open(self, url=None):
        if url and not url.startswith(("https://", "http://", "ftp://", "file://")):
            raise ValueError("Неподдерживаемый адрес.")
        binary = self.executable()
        running = self.process is not None and self.process.poll() is None
        if running and not url:
            self.toggle_window()
            return
        self.configure()
        command = [binary, "--profile", str(self.profile)]
        if url:
            command.extend(["--new-tab", url])
        env = dict(os.environ, SKYOS_DOWNLOADS=str(self.downloads))
        proc = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        if not running:
            self.process = proc
            self.desktop.add_window_to_taskbar("Firefox", self.win_ref)
        self.desktop.root.after(500, self.poll, proc)

    def poll(self, proc):
        if proc.poll() is None:
            self.desktop.root.after(1000, self.poll, proc)
        elif proc is self.process:
            self.process = None
            self.desktop.remove_window_from_taskbar(self.win_ref)
            if proc.returncode:
                self.desktop.notify("Ошибка запуска", f"Код выхода {proc.returncode}", "Firefox")

    def toggle_window(self):
        if shutil.which("wmctrl"):
            subprocess.Popen(["wmctrl", "-a", "Firefox"])
        elif os.name == "nt":
            self.open("about:blank")

    def close(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()


# ==================== Поиск файлов (исправленный, с поддержкой папок) ====================
class FileSearchApp(AppWindow):
    def __init__(self, parent):
        super().__init__(parent, "Поиск файлов", 800, 600)
        self.parent = parent
        self.search_root = parent.SKYOS_ROOT
        self.search_thread = None
        self.stop_search = False
        self.results = []  # список кортежей (отображаемый_текст, полный_путь, это_папка)
        self.create_widgets()

    def create_widgets(self):
        # Верхняя панель
        top_frame = ttk.Frame(self.body)
        top_frame.pack(fill=tk.X, padx=5, pady=5)

        ttk.Label(top_frame, text="Искать в:").pack(side=tk.LEFT)
        self.path_var = tk.StringVar(value=self.search_root)
        path_entry = ttk.Entry(top_frame, textvariable=self.path_var, width=40)
        path_entry.pack(side=tk.LEFT, padx=5)
        ttk.Button(top_frame, text="Обзор", command=self.browse_folder).pack(side=tk.LEFT)

        # Параметры поиска
        options_frame = ttk.LabelFrame(self.body, text="Параметры поиска")
        options_frame.pack(fill=tk.X, padx=5, pady=5)

        # Поиск по имени
        name_frame = ttk.Frame(options_frame)
        name_frame.pack(fill=tk.X, padx=5, pady=2)
        ttk.Label(name_frame, text="Имя файла (можно использовать * и ?):").pack(side=tk.LEFT)
        self.name_pattern = ttk.Entry(name_frame, width=30)
        self.name_pattern.pack(side=tk.LEFT, padx=5)
        self.name_pattern.insert(0, "*")

        # Чекбоксы
        check_frame = ttk.Frame(options_frame)
        check_frame.pack(fill=tk.X, padx=5, pady=5)

        self.include_subdirs = tk.BooleanVar(value=True)
        ttk.Checkbutton(check_frame, text="Включая подпапки", variable=self.include_subdirs).pack(side=tk.LEFT, padx=5)
        
        self.search_folders = tk.BooleanVar(value=True)
        ttk.Checkbutton(check_frame, text="Искать папки", variable=self.search_folders).pack(side=tk.LEFT, padx=5)

        # Кнопки управления
        btn_frame = ttk.Frame(self.body)
        btn_frame.pack(fill=tk.X, padx=5, pady=5)

        ttk.Button(btn_frame, text="Найти", command=self.start_search).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text="Остановить", command=self.stop_searching).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text="Очистить", command=self.clear_results).pack(side=tk.LEFT, padx=2)

        self.progress = ttk.Progressbar(btn_frame, mode='indeterminate')
        self.progress.pack(side=tk.RIGHT, padx=5)

        # Результаты
        result_frame = ttk.LabelFrame(self.body, text="Результаты")
        result_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        self.result_listbox = tk.Listbox(result_frame, bg=self.entry_bg, fg=self.fg)
        self.result_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        scroll = ttk.Scrollbar(result_frame, orient=tk.VERTICAL, command=self.result_listbox.yview)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.result_listbox.config(yscrollcommand=scroll.set)

        self.result_listbox.bind("<Double-Button-1>", self.open_selected)
        self.result_listbox.bind("<Button-3>", self.show_context_menu)

        self.status = ttk.Label(self.body, text="Готов к поиску")
        self.status.pack(fill=tk.X)

        # Контекстное меню
        self.context_menu = tk.Menu(self.win, tearoff=0, bg=self.bg, fg=self.fg)
        self.context_menu.add_command(label="Открыть", command=self.open_selected)
        self.context_menu.add_command(label="Открыть папку", command=self.open_containing_folder)
        self.context_menu.add_command(label="Копировать путь", command=self.copy_path)

    def browse_folder(self):
        path = filedialog.askdirectory(initialdir=self.search_root, title="Выберите папку для поиска")
        if path:
            self.path_var.set(path)

    def start_search(self):
        self.clear_results()
        root_dir = self.path_var.get().strip()
        if not os.path.isdir(root_dir):
            messagebox.showerror("Ошибка", "Указанная папка не существует")
            return
        self.stop_search = threading.Event()
        self.progress.start()
        self.status.config(text="Поиск...")
        args = (root_dir, self.name_pattern.get().strip(), self.include_subdirs.get(),
                self.search_folders.get(), self.stop_search)
        self.search_thread = threading.Thread(target=self.search_files, args=args, daemon=True)
        self.search_thread.start()

    def stop_searching(self):
        if self.stop_search:
            self.stop_search.set()
        self.progress.stop()
        self.status.config(text="Поиск остановлен пользователем")

    def close(self):
        if self.stop_search:
            self.stop_search.set()
        super().close()

    def clear_results(self):
        if self.stop_search:
            self.stop_search.set()
        self.progress.stop()
        self.result_listbox.delete(0, tk.END)
        self.results.clear()
        self.status.config(text="Результаты очищены")

    def search_files(self, root_dir, name_pattern, subdirs, search_folders, cancel):
        if not name_pattern or name_pattern == "*":
            name_pattern = None

        count = 0
        for root, dirs, files in os.walk(root_dir):
            if cancel.is_set():
                return
            if not subdirs:
                # Обрабатываем текущую папку, но не спускаемся ниже.
                subfolders = dirs[:]
                dirs.clear()
            else:
                subfolders = dirs

            # Поиск папок
            if search_folders:
                for dir_name in subfolders:
                    if cancel.is_set():
                        return
                    dir_path = os.path.join(root, dir_name)
                    if name_pattern is None or self.match_pattern(dir_name, name_pattern, False):
                        count += 1
                        display = f"📁 {dir_name}  [{dir_path}]"
                        self.post_ui(self._search_result, cancel, dir_path, display, True)

            # Поиск файлов
            for file in files:
                if cancel.is_set():
                    return
                file_path = os.path.join(root, file)
                if name_pattern is None or self.match_pattern(file, name_pattern, False):
                    try:
                        size = os.path.getsize(file_path)
                    except OSError:
                        continue
                    count += 1
                    display = f"📄 {file}  [{self.format_size(size)}]  {file_path}"
                    self.post_ui(self._search_result, cancel, file_path, display, False)
        if not cancel.is_set():
            self.post_ui(self.search_finished, count, cancel)

    def _search_result(self, cancel, path, display, is_dir):
        if not cancel.is_set():
            self.add_result(path, display, is_dir)

    def format_size(self, size):
        for unit in ['Б', 'КБ', 'МБ', 'ГБ']:
            if size < 1024.0:
                return f"{size:.1f} {unit}"
            size /= 1024.0
        return f"{size:.1f} ТБ"

    def match_pattern(self, filename, pattern, case_sensitive):
        import fnmatch
        if case_sensitive:
            return fnmatch.fnmatch(filename, pattern)
        else:
            return fnmatch.fnmatch(filename.lower(), pattern.lower())

    def add_result(self, path, display, is_dir=False):
        index = len(self.results)
        self.results.append((display, path, is_dir))
        self.result_listbox.insert(tk.END, display)

    def search_finished(self, count, cancel):
        if cancel.is_set():
            return
        self.progress.stop()
        self.status.config(text=f"Поиск завершён. Найдено элементов: {count}")

    def get_selected_path(self):
        sel = self.result_listbox.curselection()
        if not sel:
            return None
        index = sel[0]
        if 0 <= index < len(self.results):
            return self.results[index][1]
        return None

    def get_selected_is_dir(self):
        sel = self.result_listbox.curselection()
        if not sel:
            return False
        index = sel[0]
        if 0 <= index < len(self.results):
            return self.results[index][2]
        return False

    def open_selected(self, event=None):
        path = self.get_selected_path()
        if path:
            self.parent.file_association_manager.open_file(path)

    def open_containing_folder(self):
        path = self.get_selected_path()
        if not path:
            return
        self.parent.open_file_manager(os.path.dirname(path))

    def copy_path(self):
        path = self.get_selected_path()
        if not path:
            return
        self.win.clipboard_clear()
        self.win.clipboard_append(path)
        self.status.config(text="Путь скопирован в буфер обмена")

    def show_context_menu(self, event):
        sel = self.result_listbox.curselection()
        if not sel:
            return
        self.context_menu.post(event.x_root, event.y_root)

# ==================== Антивирус ====================
class AntivirusApp(AppWindow):
    def __init__(self, parent):
        super().__init__(parent, "Антивирус SkyShield", 700, 500)
        self.create_widgets()
        self.load_exclusions()

    def create_widgets(self):
        # Панель инструментов
        toolbar = ttk.Frame(self.body)
        toolbar.pack(fill=tk.X, padx=5, pady=5)

        ttk.Button(toolbar, text="Сканировать загрузки", command=self.scan_downloads).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Сканировать всю ОС", command=self.scan_all).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Добавить в исключения", command=self.add_exclusion).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Удалить из исключений", command=self.remove_exclusion).pack(side=tk.LEFT, padx=2)

        # Список исключений
        ttk.Label(self.body, text="Исключения:").pack(anchor=tk.W, padx=5)
        self.exclusions_listbox = tk.Listbox(self.body, bg=self.entry_bg, fg=self.fg)
        self.exclusions_listbox.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        self.refresh_exclusions_list()

    def load_exclusions(self):
        self.exclusions = self.parent.exclusions

    def refresh_exclusions_list(self):
        self.exclusions_listbox.delete(0, tk.END)
        for path in sorted(self.exclusions):
            self.exclusions_listbox.insert(tk.END, path)

    def add_exclusion(self):
        path = filedialog.askopenfilename(initialdir=self.parent.SKYOS_ROOT, title="Выберите файл для исключения")
        if path:
            self.exclusions.add(path)
            self.parent.save_exclusions()
            self.refresh_exclusions_list()
            play_sound("success")

    def remove_exclusion(self):
        sel = self.exclusions_listbox.curselection()
        if sel:
            path = self.exclusions_listbox.get(sel[0])
            self.exclusions.discard(path)
            self.parent.save_exclusions()
            self.refresh_exclusions_list()
            play_sound("success")

    def scan_downloads(self):
        self.scan_folder(self.parent.DOWNLOADS_DIR)

    def scan_all(self):
        self.scan_folder(self.parent.SKYOS_ROOT)

    def scan_folder(self, folder):
        # Вредоносные расширения (пример)
        dangerous_ext = {'.exe', '.bat', '.cmd', '.vbs', '.ps1', '.js', '.jar', '.dll'}
        found = []

        for root, _dirs, files in os.walk(folder):
            for file in files:
                ext = os.path.splitext(file)[1].lower()
                if ext in dangerous_ext:
                    full_path = os.path.join(root, file)
                    if full_path not in self.exclusions:
                        found.append(full_path)

        if not found:
            messagebox.showinfo("Антивирус", "Угроз не обнаружено.")
            return

        # Показываем список найденных файлов
        result = "\n".join(found)
        if messagebox.askyesno("Антивирус", f"Найдены потенциально опасные файлы:\n{result}\n\nУдалить их?"):
            for f in found:
                try:
                    os.remove(f)
                    play_sound("success")
                except:
                    play_sound("error")
            messagebox.showinfo("Антивирус", "Выбранные файлы удалены.")
        else:
            # Если пользователь отказался, предлагаем добавить в исключения
            if messagebox.askyesno("Антивирус", "Добавить эти файлы в исключения?"):
                for f in found:
                    self.exclusions.add(f)
                self.parent.save_exclusions()
                self.refresh_exclusions_list()
                play_sound("success")


# ==================== Диспетчер задач ====================
class TaskManagerApp(AppWindow):
    def __init__(self, parent):
        super().__init__(parent, "Диспетчер задач", 600, 400)
        self.create_widgets()
        self.update_list()

    def create_widgets(self):
        self.nb = ttk.Notebook(self.body); self.nb.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        t1 = ttk.Frame(self.nb); self.nb.add(t1, text="Окна SkyOS")
        self.tree = ttk.Treeview(t1, columns=("type",), show="tree"); self.tree.pack(fill=tk.BOTH, expand=True)
        t2 = ttk.Frame(self.nb); self.nb.add(t2, text="Процессы ОС")
        self.ptree = ttk.Treeview(t2, columns=("pid", "mem", "name"), show="headings")
        for c, w in (("pid", 70), ("mem", 100), ("name", 350)): self.ptree.heading(c, text=c.upper()); self.ptree.column(c, width=w)
        self.ptree.pack(fill=tk.BOTH, expand=True)

        btn_frame = ttk.Frame(self.body)
        btn_frame.pack(fill=tk.X)

        ttk.Button(btn_frame, text="Обновить", command=self.update_list).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text="Завершить выбранное", command=self.kill_selected).pack(side=tk.LEFT, padx=2)

    def update_list(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        # Потоки Python
        python_threads = threading.enumerate()
        main_thread = threading.main_thread()
        self.tree.insert("", tk.END, text=f"Главный поток: {main_thread.name}", values=("thread",))

        for t in python_threads:
            if t is not main_thread:
                self.tree.insert("", tk.END, text=f"Поток: {t.name}", values=("thread",))

        self.window_rows = {}
        for win, _ in self.parent.open_windows:
            title = win.title() if isinstance(win, tk.Toplevel) else "Firefox"
            row = self.tree.insert("", tk.END, text=f"Окно: {title}", values=("window",))
            self.window_rows[row] = win

        if hasattr(self, "ptree") and psutil:
            self.ptree.delete(*self.ptree.get_children())
            ps = sorted([(p.info["memory_info"].rss/1048576, p.info["pid"], p.info["name"])
                         for p in psutil.process_iter(["pid","name","memory_info"])
                         if p.info["memory_info"]], reverse=True)
            for m, pid, nm in ps[:35]: self.ptree.insert("", tk.END, values=(pid, f"{m:.1f} МБ", nm))
    def kill_selected(self):
        if hasattr(self, "nb") and self.nb.index("current") == 1 and self.ptree.selection() and psutil:
            try:
                psutil.Process(int(self.ptree.item(self.ptree.selection()[0])["values"][0])).terminate()
            except psutil.Error as error:
                messagebox.showerror("Процессы", str(error))
            self.win.after(300, self.update_list)
            return
        selected = self.tree.selection()
        if not selected:
            return
        win = self.window_rows.get(selected[0])
        if win is None:
            messagebox.showinfo("Диспетчер задач", "Завершение потоков не поддерживается.")
        elif win is self.win:
            self.close()
        else:
            if isinstance(win, tk.Toplevel):
                win.skyos_app.close()
            elif "browser_app" in win:
                win["browser_app"].close()
            self.update_list()


# ==================== Часы с секундомером, таймером и будильником ====================
class ClockApp(AppWindow):
    def __init__(self, parent):
        super().__init__(parent, "Часы", 500, 400)
        self.parent = parent
        self.alarms = []          # список будильников (словари)
        self.stopwatch_running = False
        self.stopwatch_time = 0.0
        self.timer_running = False
        self.timer_remaining = 0
        self.create_widgets()
        self.load_alarms()
        self.update_clock()
        self.start_alarm_checker()

    def create_widgets(self):
        # Основной блокнот с вкладками
        self.notebook = ttk.Notebook(self.body)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # Вкладка "Часы"
        self.clock_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.clock_frame, text="⏰ Часы")
        self.create_clock_tab()

        # Вкладка "Секундомер"
        self.stopwatch_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.stopwatch_frame, text="⏱️ Секундомер")
        self.create_stopwatch_tab()

        # Вкладка "Таймер"
        self.timer_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.timer_frame, text="⏳ Таймер")
        self.create_timer_tab()

        # Вкладка "Будильник"
        self.alarm_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.alarm_frame, text="🔔 Будильник")
        self.create_alarm_tab()

        # Статусная строка
        self.status = ttk.Label(self.body, text="", anchor=tk.W)
        self.status.pack(fill=tk.X, padx=5, pady=2)

    # ---------- Вкладка "Часы" ----------
    def create_clock_tab(self):
        self.time_lbl = tk.Label(self.clock_frame, font=("Arial", 32), bg=self.bg, fg=self.fg)
        self.time_lbl.pack(expand=True, pady=20)
        self.date_lbl = tk.Label(self.clock_frame, font=("Arial", 16), bg=self.bg, fg=self.fg)
        self.date_lbl.pack(expand=True)

    def update_clock(self):
        now = datetime.now()
        self.time_lbl.config(text=now.strftime("%H:%M:%S"))
        self.date_lbl.config(text=now.strftime("%d.%m.%Y"))
        self.win.after(1000, self.update_clock)

    # ---------- Вкладка "Секундомер" ----------
    def create_stopwatch_tab(self):
        # Дисплей
        self.stopwatch_display = tk.Label(self.stopwatch_frame, font=("Arial", 28), bg=self.bg, fg=self.fg)
        self.stopwatch_display.pack(expand=True, pady=20)

        # Кнопки
        btn_frame = ttk.Frame(self.stopwatch_frame)
        btn_frame.pack(pady=10)

        self.stopwatch_start_btn = ttk.Button(btn_frame, text="Старт", command=self.stopwatch_start)
        self.stopwatch_start_btn.pack(side=tk.LEFT, padx=5)

        self.stopwatch_pause_btn = ttk.Button(btn_frame, text="Пауза", command=self.stopwatch_pause, state=tk.DISABLED)
        self.stopwatch_pause_btn.pack(side=tk.LEFT, padx=5)

        self.stopwatch_reset_btn = ttk.Button(btn_frame, text="Сброс", command=self.stopwatch_reset)
        self.stopwatch_reset_btn.pack(side=tk.LEFT, padx=5)

        self.stopwatch_display.config(text=self.format_time(0))

    def format_time(self, seconds):
        """Форматирует секунды в ЧЧ:ММ:СС.сотые."""
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        hundredths = int((seconds - int(seconds)) * 100)
        if hours > 0:
            return f"{hours:02d}:{minutes:02d}:{secs:02d}.{hundredths:02d}"
        else:
            return f"{minutes:02d}:{secs:02d}.{hundredths:02d}"

    def stopwatch_start(self):
        self.stopwatch_running = True
        self.stopwatch_start_btn.config(state=tk.DISABLED)
        self.stopwatch_pause_btn.config(state=tk.NORMAL)
        self.stopwatch_reset_btn.config(state=tk.NORMAL)
        self.stopwatch_start_time = time.monotonic() - self.stopwatch_time
        self.update_stopwatch()

    def stopwatch_pause(self):
        self.stopwatch_running = False
        if getattr(self, "stopwatch_job", None):
            self.win.after_cancel(self.stopwatch_job)
            self.stopwatch_job = None
        self.stopwatch_start_btn.config(state=tk.NORMAL)
        self.stopwatch_pause_btn.config(state=tk.DISABLED)

    def stopwatch_reset(self):
        self.stopwatch_pause()
        self.stopwatch_time = 0.0
        self.stopwatch_display.config(text=self.format_time(0))
        self.stopwatch_start_btn.config(state=tk.NORMAL)
        self.stopwatch_pause_btn.config(state=tk.DISABLED)

    def update_stopwatch(self):
        if self.stopwatch_running:
            self.stopwatch_time = time.monotonic() - self.stopwatch_start_time
            self.stopwatch_display.config(text=self.format_time(self.stopwatch_time))
            self.stopwatch_job = self.win.after(50, self.update_stopwatch)

    # ---------- Вкладка "Таймер" ----------
    def create_timer_tab(self):
        # Поле для ввода времени
        input_frame = ttk.Frame(self.timer_frame)
        input_frame.pack(pady=20)

        ttk.Label(input_frame, text="Минуты:").pack(side=tk.LEFT)
        self.timer_minutes = ttk.Spinbox(input_frame, from_=0, to=999, width=5)
        self.timer_minutes.pack(side=tk.LEFT, padx=5)
        self.timer_minutes.set(0)

        ttk.Label(input_frame, text="Секунды:").pack(side=tk.LEFT)
        self.timer_seconds = ttk.Spinbox(input_frame, from_=0, to=59, width=5)
        self.timer_seconds.pack(side=tk.LEFT, padx=5)
        self.timer_seconds.set(0)

        # Дисплей обратного отсчёта
        self.timer_display = tk.Label(self.timer_frame, font=("Arial", 28), bg=self.bg, fg=self.fg)
        self.timer_display.pack(expand=True, pady=20)
        self.timer_display.config(text="00:00")

        # Кнопки
        btn_frame = ttk.Frame(self.timer_frame)
        btn_frame.pack(pady=10)

        self.timer_start_btn = ttk.Button(btn_frame, text="Старт", command=self.timer_start)
        self.timer_start_btn.pack(side=tk.LEFT, padx=5)

        self.timer_reset_btn = ttk.Button(btn_frame, text="Сброс", command=self.timer_reset)
        self.timer_reset_btn.pack(side=tk.LEFT, padx=5)

    def timer_start(self):
        if self.timer_running:
            return
        try:
            mins = int(self.timer_minutes.get())
            secs = int(self.timer_seconds.get())
        except ValueError:
            messagebox.showerror("Таймер", "Введите минуты и секунды числами.")
            return
        self.timer_remaining = mins * 60 + secs
        if self.timer_remaining <= 0:
            return
        self.timer_running = True
        self.timer_start_btn.config(state=tk.DISABLED)
        self.update_timer()

    def timer_reset(self):
        self.timer_running = False
        if getattr(self, "timer_job", None):
            self.win.after_cancel(self.timer_job)
            self.timer_job = None
        self.timer_remaining = 0
        self.timer_display.config(text="00:00")
        self.timer_start_btn.config(state=tk.NORMAL)

    def update_timer(self):
        if not self.timer_running:
            return
        if self.timer_remaining <= 0:
            self.timer_running = False
            self.timer_display.config(text="00:00")
            self.timer_start_btn.config(state=tk.NORMAL)
            play_sound("success")
            messagebox.showinfo("Таймер", "Время вышло!")
            return
        mins = self.timer_remaining // 60
        secs = self.timer_remaining % 60
        self.timer_display.config(text=f"{mins:02d}:{secs:02d}")
        self.timer_remaining -= 1
        self.timer_job = self.win.after(1000, self.update_timer)

    # ---------- Вкладка "Будильник" ----------
    def create_alarm_tab(self):
        # Список будильников
        list_frame = ttk.Frame(self.alarm_frame)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        self.alarm_listbox = tk.Listbox(list_frame, bg=self.entry_bg, fg=self.fg)
        self.alarm_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        scroll = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.alarm_listbox.yview)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.alarm_listbox.config(yscrollcommand=scroll.set)

        # Панель добавления
        add_frame = ttk.Frame(self.alarm_frame)
        add_frame.pack(fill=tk.X, padx=5, pady=5)

        ttk.Label(add_frame, text="Часы:").pack(side=tk.LEFT)
        self.alarm_hour = ttk.Spinbox(add_frame, from_=0, to=23, width=3)
        self.alarm_hour.pack(side=tk.LEFT, padx=2)
        self.alarm_hour.set(0)

        ttk.Label(add_frame, text="Минуты:").pack(side=tk.LEFT)
        self.alarm_minute = ttk.Spinbox(add_frame, from_=0, to=59, width=3)
        self.alarm_minute.pack(side=tk.LEFT, padx=2)
        self.alarm_minute.set(0)

        ttk.Button(add_frame, text="Добавить", command=self.add_alarm).pack(side=tk.LEFT, padx=5)

        # Кнопки управления
        ctrl_frame = ttk.Frame(self.alarm_frame)
        ctrl_frame.pack(fill=tk.X, padx=5, pady=5)

        ttk.Button(ctrl_frame, text="Удалить выбранный", command=self.delete_alarm).pack(side=tk.LEFT, padx=2)
        ttk.Button(ctrl_frame, text="Удалить все", command=self.delete_all_alarms).pack(side=tk.LEFT, padx=2)

        # Загружаем сохранённые будильники
        self.load_alarms()

    def add_alarm(self):
        hour = int(self.alarm_hour.get())
        minute = int(self.alarm_minute.get())
        alarm = {"hour": hour, "minute": minute, "enabled": True}
        self.alarms.append(alarm)
        self.save_alarms()
        self.update_alarm_listbox()

    def delete_alarm(self):
        sel = self.alarm_listbox.curselection()
        if sel:
            index = sel[0]
            del self.alarms[index]
            self.save_alarms()
            self.update_alarm_listbox()

    def delete_all_alarms(self):
        self.alarms = []
        self.save_alarms()
        self.update_alarm_listbox()

    def update_alarm_listbox(self):
        self.alarm_listbox.delete(0, tk.END)
        for a in self.alarms:
            status = "🔔" if a['enabled'] else "🔕"
            self.alarm_listbox.insert(tk.END, f"{status} {a['hour']:02d}:{a['minute']:02d}")

    def save_alarms(self):
        # Сохраняем в файл настроек (можно расширить, пока просто в атрибуте родителя)
        # Для простоты будем сохранять в JSON рядом с настройками
        alarms_file = os.path.join(self.parent.SKYOS_ROOT, "alarms.json")
        try:
            with open(alarms_file, "w") as f:
                json.dump(self.alarms, f, indent=2)
        except:
            pass

    def load_alarms(self):
        alarms_file = os.path.join(self.parent.SKYOS_ROOT, "alarms.json")
        if os.path.exists(alarms_file):
            try:
                with open(alarms_file, "r") as f:
                    self.alarms = json.load(f)
            except:
                self.alarms = []
        else:
            self.alarms = []
        self.update_alarm_listbox()

    def start_alarm_checker(self):
        now = datetime.now()
        triggered = []
        for alarm in self.alarms:
            if alarm["enabled"] and (alarm["hour"], alarm["minute"]) == (now.hour, now.minute):
                alarm["enabled"] = False
                triggered.append(alarm)
        if triggered:
            self.save_alarms()
            self.update_alarm_listbox()
            for alarm in triggered:
                self.trigger_alarm(alarm)
        if self.win.winfo_exists():
            self.win.after(10000, self.start_alarm_checker)

    def trigger_alarm(self, alarm):
        play_sound("success")
        messagebox.showinfo("Будильник", f"⏰ Будильник {alarm['hour']:02d}:{alarm['minute']:02d} сработал!")


# ==================== Камера ====================
class CameraApp(AppWindow):
    def __init__(self, parent):
        super().__init__(parent, "Камера", 720, 580)
        self.stop_event = threading.Event()
        self.controls = queue.Queue()
        self.frames = queue.Queue(maxsize=1)
        self.recording = False
        self.started = None
        self.preview = tk.Label(self.body, bg="#080e18")
        self.preview.pack(fill=tk.BOTH, expand=True)
        bar = ttk.Frame(self.body)
        bar.pack(fill=tk.X, padx=8, pady=8)
        self.snap = ttk.Button(bar, text="Снимок", command=lambda: self.controls.put("photo"), state="disabled")
        self.snap.pack(side=tk.LEFT)
        self.record = ttk.Button(bar, text="● Записать видео", command=self.toggle_record, state="disabled")
        self.record.pack(side=tk.LEFT, padx=6)
        self.status = ttk.Label(bar, text="Открываю камеру…")
        self.status.pack(side=tk.LEFT, padx=4)
        ttk.Button(bar, text="Видео", command=lambda: parent.open_file_manager(parent.VIDEOS_DIR)).pack(side=tk.RIGHT)
        if not CV2_AVAILABLE or not PIL_AVAILABLE:
            self.status.config(text="Установите OpenCV и Pillow.")
            return
        self.worker = threading.Thread(target=self.capture, daemon=True)
        self.worker.start()
        self.win.after(60, self.update_preview)

    def toggle_record(self):
        self.record.config(state="disabled")
        self.controls.put("stop" if self.recording else "start")

    def record_state(self, active, status):
        self.recording = active
        self.started = time.monotonic() if active else None
        self.status.config(text=status, foreground=self.fg)
        self.record.config(text="■ Остановить" if active else "● Записать видео", state="normal")

    def update_preview(self):
        if self.stop_event.is_set():
            return
        if self.started is not None:
            seconds = int(time.monotonic() - self.started)
            self.status.config(text=f"● {seconds // 60:02}:{seconds % 60:02} · Без звука", foreground="#ff665b")
        try:
            frame = self.frames.get_nowait()
        except queue.Empty:
            frame = None
        if frame is not None and not self.minimized:
            image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            image.thumbnail((max(1, self.preview.winfo_width()), max(1, self.preview.winfo_height())),
                            Image.Resampling.BILINEAR)
            self.preview.imgtk = ImageTk.PhotoImage(image)
            self.preview.config(image=self.preview.imgtk)
        self.win.after(60, self.update_preview)

    def capture(self):
        camera = None
        writer = None
        video_path = None
        try:
            camera = cv2.VideoCapture(0)
            if not camera.isOpened():
                raise OSError("Камера недоступна.")
            fps = camera.get(cv2.CAP_PROP_FPS)
            fps = fps if 5 <= fps <= 60 else 25
            ready = False
            while not self.stop_event.is_set():
                ok, frame = camera.read()
                if not ok:
                    raise OSError("Камера отключена.")
                if not ready:
                    self.post_ui(self.snap.config, {"state": "normal"})
                    self.post_ui(self.record_state, False, "Готово")
                    ready = True
                try:
                    self.frames.put_nowait(frame)
                except queue.Full:
                    pass
                try:
                    action = self.controls.get_nowait()
                except queue.Empty:
                    action = None
                if action == "photo":
                    path = Path(self.parent.PICTURES_DIR) / datetime.now().strftime("Фото_%Y%m%d_%H%M%S_%f.jpg")
                    if cv2.imwrite(str(path), frame):
                        self.parent.post_ui(self.parent.notify, "Снимок сохранён", path.name, "Камера")
                    else:
                        self.post_ui(self.status.config, {"text": "Ошибка сохранения снимка"})
                elif action == "start" and writer is None:
                    video_path = Path(self.parent.VIDEOS_DIR) / datetime.now().strftime("Видео_%Y%m%d_%H%M%S_%f.avi")
                    writer = cv2.VideoWriter(str(video_path), cv2.VideoWriter_fourcc(*"MJPG"),
                                             fps, (frame.shape[1], frame.shape[0]))
                    if not writer.isOpened():
                        writer.release()
                        writer = None
                        self.post_ui(self.record_state, False, "Ошибка записи. Проверьте кодек MJPEG.")
                    else:
                        start = time.monotonic()
                        count = 0
                        self.post_ui(self.record_state, True, "Запись")
                elif action == "stop" and writer is not None:
                    self.finish_video(writer, video_path)
                    writer = None
                    self.post_ui(self.record_state, False, "Готово")
                if writer is not None:
                    # Привязываем длительность к часам, даже если камера отдаёт кадры с переменной частотой.
                    expected = 1 + round((time.monotonic() - start) * fps)
                    for _ in range(min(expected - count, int(fps))):
                        writer.write(frame)
                        count += 1
        except (OSError, cv2.error) as error:
            self.post_ui(self.record_state, False, str(error))
            self.post_ui(self.record.config, {"state": "disabled"})
            self.post_ui(self.snap.config, {"state": "disabled"})
        finally:
            if writer is not None:
                self.finish_video(writer, video_path)
            if camera is not None:
                camera.release()
            self.stop_event.set()

    def finish_video(self, writer, path):
        writer.release()
        if path.is_file() and path.stat().st_size:
            self.parent.post_ui(self.parent.notify, "Видео сохранено", path.name, "Камера")
        else:
            self.parent.post_ui(self.parent.notify, "Ошибка записи", path.name, "Камера")

    def close(self):
        self.stop_event.set()
        super().close()


# ==================== Диктофон ====================
class RecorderApp(AppWindow):
    def __init__(self, parent):
        super().__init__(parent, "Диктофон", 400, 200)
        if not PYAUDIO_AVAILABLE:
            messagebox.showerror("Ошибка", "PyAudio не установлен. Диктофон недоступен.")
            super().close()
            return
        self.recording = False
        self.frames = []
        self.stream = None
        try:
            self.audio = pyaudio.PyAudio()
        except OSError as error:
            messagebox.showerror("Диктофон", str(error))
            super().close()
            return
        self.create_widgets()

    def create_widgets(self):
        self.status = tk.Label(self.body, text="Готов к записи", bg=self.bg, fg=self.fg)
        self.status.pack(pady=20)
        frm = ttk.Frame(self.body)
        frm.pack(pady=10)
        self.rec_btn = ttk.Button(frm, text="Начать запись", command=self.toggle)
        self.rec_btn.pack(side=tk.LEFT, padx=5)
        ttk.Button(frm, text="Сохранить", command=self.save).pack(side=tk.LEFT, padx=5)
        ttk.Button(frm, text="Закрыть", command=self.close).pack(side=tk.RIGHT, padx=5)

    def toggle(self):
        if not self.recording:
            self.start()
        else:
            self.stop()

    def start(self):
        self.recording = True
        self.frames = []
        self.rec_btn.config(text="Остановить запись")
        self.status.config(text="Запись...")
        try:
            self.stream = self.audio.open(format=pyaudio.paInt16, channels=1, rate=44100, input=True,
                                          frames_per_buffer=1024, stream_callback=self.callback)
            self.stream.start_stream()
        except OSError as error:
            self.stop()
            messagebox.showerror("Диктофон", str(error))

    def callback(self, in_data, frame_count, time_info, status):
        if self.recording:
            self.frames.append(in_data)
        return (in_data, pyaudio.paContinue)

    def stop(self):
        self.recording = False
        if self.stream:
            self.stream.stop_stream()
            self.stream.close()
            self.stream = None
        self.rec_btn.config(text="Начать запись")
        self.status.config(text="Запись остановлена")

    def save(self):
        if not self.frames:
            messagebox.showwarning("Предупреждение", "Нет записи для сохранения.")
            return
        fname = filedialog.asksaveasfilename(initialdir=self.parent.DESKTOP_DIR, defaultextension=".wav", filetypes=[("WAV files","*.wav")])
        if fname:
            wf = wave.open(fname, 'wb')
            wf.setnchannels(1)
            wf.setsampwidth(self.audio.get_sample_size(pyaudio.paInt16))
            wf.setframerate(44100)
            wf.writeframes(b''.join(self.frames))
            wf.close()
            play_sound("success")
            messagebox.showinfo("Сохранено", f"Запись сохранена: {fname}")

    def close(self):
        if self.recording:
            self.stop()
        self.audio.terminate()
        super().close()



# ==================== Корзина ====================
class TrashManagerApp(AppWindow):
    def __init__(self, parent):
        super().__init__(parent, "Корзина", 700, 500)
        self.create_widgets()
        self.refresh_list()

    def create_widgets(self):
        frm = ttk.Frame(self.body)
        frm.pack(fill=tk.X, padx=5, pady=5)
        ttk.Button(frm, text="Очистить", command=self.empty).pack(side=tk.LEFT, padx=2)
        ttk.Button(frm, text="Восстановить", command=self.restore).pack(side=tk.LEFT, padx=2)
        ttk.Button(frm, text="Удалить навсегда", command=self.delete_perm).pack(side=tk.LEFT, padx=2)
        self.listbox = tk.Listbox(self.body, bg=self.entry_bg, fg=self.fg)
        self.listbox.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

    def refresh_list(self):
        self.listbox.delete(0, tk.END)
        if os.path.exists(self.parent.TRASH_DIR):
            for f in os.listdir(self.parent.TRASH_DIR):
                self.listbox.insert(tk.END, f)

    def empty(self):
        if messagebox.askyesno("Очистка", "Удалить всё из корзины?"):
            try:
                for f in os.listdir(self.parent.TRASH_DIR):
                    p = os.path.join(self.parent.TRASH_DIR, f)
                    if os.path.isfile(p):
                        os.remove(p)
                    else:
                        shutil.rmtree(p)
                self.refresh_list()
                play_sound("success")
            except Exception as e:
                play_sound("error")
                messagebox.showerror("Ошибка", f"Не удалось очистить: {e}")

    def restore(self):
        sel = self.listbox.curselection()
        if not sel:
            return
        name = self.listbox.get(sel[0])
        src = os.path.join(self.parent.TRASH_DIR, name)
        dst = os.path.join(self.parent.SKYOS_ROOT, name)
        cnt = 1
        while os.path.exists(dst):
            base, ext = os.path.splitext(name)
            dst = os.path.join(self.parent.SKYOS_ROOT, f"{base}_{cnt}{ext}")
            cnt += 1
        try:
            shutil.move(src, dst)
            self.refresh_list()
            play_sound("success")
            messagebox.showinfo("Восстановлено", f"Файл восстановлен в {dst}")
        except Exception as e:
            play_sound("error")
            messagebox.showerror("Ошибка", f"Не удалось восстановить: {e}")

    def delete_perm(self):
        sel = self.listbox.curselection()
        if not sel:
            return
        name = self.listbox.get(sel[0])
        path = os.path.join(self.parent.TRASH_DIR, name)
        if messagebox.askyesno("Удаление", f"Навсегда удалить {name}?"):
            try:
                if os.path.isfile(path):
                    os.remove(path)
                else:
                    shutil.rmtree(path)
                self.refresh_list()
                play_sound("success")
            except Exception as e:
                play_sound("error")
                messagebox.showerror("Ошибка", f"Не удалось удалить: {e}")


# ==================== Календарь ====================
class CalendarApp(AppWindow):
    def __init__(self, parent):
        super().__init__(parent, "Календарь", 500, 400)
        self.now = datetime.now()
        self.create_widgets()

    def create_widgets(self):
        frm = ttk.Frame(self.body)
        frm.pack(pady=10)
        ttk.Button(frm, text="<", command=self.prev_month).pack(side=tk.LEFT, padx=5)
        self.month_year = ttk.Label(frm, text=self.now.strftime("%B %Y"), font=("Arial", 14))
        self.month_year.pack(side=tk.LEFT, padx=5)
        ttk.Button(frm, text=">", command=self.next_month).pack(side=tk.LEFT, padx=5)
        self.cal_frame = ttk.Frame(self.body)
        self.cal_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        self.draw_calendar()

    def draw_calendar(self):
        for w in self.cal_frame.winfo_children():
            w.destroy()
        days = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
        for i, d in enumerate(days):
            ttk.Label(self.cal_frame, text=d, font=("Arial", 10, "bold")).grid(row=0, column=i, padx=2, pady=2)
        first = self.now.replace(day=1)
        start_day = first.weekday()
        days_in_month = (first.replace(year=first.year + (1 if first.month == 12 else 0), month=(first.month % 12) + 1, day=1) - timedelta(days=1)).day
        row = 1
        col = start_day
        for d in range(1, days_in_month + 1):
            lbl = ttk.Label(self.cal_frame, text=str(d), font=("Arial", 10))
            lbl.grid(row=row, column=col, padx=2, pady=2)
            col += 1
            if col > 6:
                col = 0
                row += 1

    def prev_month(self):
        self.now = self.now.replace(month=self.now.month - 1 if self.now.month > 1 else 12,
                                    year=self.now.year - 1 if self.now.month == 1 else self.now.year)
        self.month_year.config(text=self.now.strftime("%B %Y"))
        self.draw_calendar()

    def next_month(self):
        self.now = self.now.replace(month=self.now.month + 1 if self.now.month < 12 else 1,
                                    year=self.now.year + 1 if self.now.month == 12 else self.now.year)
        self.month_year.config(text=self.now.strftime("%B %Y"))
        self.draw_calendar()


# ==================== Простой Paint ====================
class PaintApp(AppWindow):
    def __init__(self, parent):
        super().__init__(parent, "Простой Paint", 700, 500)
        self.color = "#000000"
        self.brush_size = 5
        self.create_widgets()

    def create_widgets(self):
        toolbar = ttk.Frame(self.body)
        toolbar.pack(fill=tk.X)
        ttk.Button(toolbar, text="Цвет", command=self.choose_color).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Очистить", command=self.clear).pack(side=tk.LEFT, padx=2)
        ttk.Label(toolbar, text="Размер:").pack(side=tk.LEFT, padx=5)
        self.size_var = tk.IntVar(value=5)
        ttk.Scale(toolbar, from_=1, to=20, orient=tk.HORIZONTAL, variable=self.size_var).pack(side=tk.LEFT, padx=2)
        self.canvas = tk.Canvas(self.body, bg="#ffffff", highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind("<B1-Motion>", self.paint)
        self.canvas.bind("<Button-1>", self.paint)

    def paint(self, e):
        x, y = e.x, e.y
        r = self.size_var.get()
        self.canvas.create_oval(x - r, y - r, x + r, y + r, fill=self.color, outline=self.color)

    def choose_color(self):
        c = colorchooser.askcolor(title="Выберите цвет")[1]
        if c:
            self.color = c

    def clear(self):
        self.canvas.delete("all")

    
# ==================== Менеджер ассоциаций файлов ====================
class FileAssociationManager:
    """Управляет открытием файлов в приложениях SkyOS."""
    
    def __init__(self, skyos):
        self.skyos = skyos
        self.associations = self.get_default_associations()
    
    def get_default_associations(self):
        """Возвращает словарь расширение -> (имя приложения, метод для открытия)."""
        return {
            # Текстовые файлы
            '.txt': ('Текстовый редактор', self.open_in_editor),
            '.py': ('Текстовый редактор', self.open_in_editor),
            '.md': ('Текстовый редактор', self.open_in_editor),
            '.log': ('Текстовый редактор', self.open_in_editor),
            '.json': ('Текстовый редактор', self.open_in_editor),
            '.xml': ('Текстовый редактор', self.open_in_editor),
            '.html': ('Текстовый редактор', self.open_in_editor),
            '.css': ('Текстовый редактор', self.open_in_editor),
            '.js': ('Текстовый редактор', self.open_in_editor),
            
            # Изображения
            '.jpg': ('Просмотр изображений', self.open_in_viewer),
            '.jpeg': ('Просмотр изображений', self.open_in_viewer),
            '.png': ('Просмотр изображений', self.open_in_viewer),
            '.gif': ('Просмотр изображений', self.open_in_viewer),
            '.bmp': ('Просмотр изображений', self.open_in_viewer),
            '.ico': ('Просмотр изображений', self.open_in_viewer),
            '.pdf': ('Просмотр PDF', self.open_pdf),
            
            '.mp3': ('Медиаплеер', self.open_in_mediaplayer),
            '.wav': ('Медиаплеер', self.open_in_mediaplayer),
            '.ogg': ('Медиаплеер', self.open_in_mediaplayer),
            '.flac': ('Медиаплеер', self.open_in_mediaplayer),
            '.m4a': ('Медиаплеер', self.open_in_mediaplayer),
            
            # Видео
            '.mp4': ('Медиаплеер', self.open_in_mediaplayer),
            '.avi': ('Медиаплеер', self.open_in_mediaplayer),
            '.mkv': ('Медиаплеер', self.open_in_mediaplayer),
            '.mov': ('Медиаплеер', self.open_in_mediaplayer),
            '.wmv': ('Медиаплеер', self.open_in_mediaplayer),
            '.webm': ('Медиаплеер', self.open_in_mediaplayer),
            '.flv': ('Медиаплеер', self.open_in_mediaplayer),
            
            # Исполняемые файлы SkyOS и SkyForge
            '.skf': ('SkyForge', self.open_skf_script),

            '.exe': ('Запуск .exe', self.open_in_launcher),
            '.sklnk': ('Ярлык SkyOS', self.skyos.shortcut_manager.open_shortcut),
            
            # Видео (если добавим позже)
            # '.mp4': ('Видеоплеер', self.open_in_video),
            # '.avi': ('Видеоплеер', self.open_in_video),
        }

    def open_in_mediaplayer(self, filepath):
        self.skyos.open_media_player(filepath)

    def open_in_launcher(self, filepath):
        """Открывает .exe файл в лаунчере."""
        self.skyos.open_exe_launcher(filepath)
    
    def open_file(self, filepath):
        """Открывает файл в соответствующем приложении SkyOS."""
        if not os.path.exists(filepath):
            messagebox.showerror("Ошибка", f"Файл не найден:\n{filepath}")
            return False
        
        if os.path.isdir(filepath):
            self.skyos.open_file_manager(filepath)
            return True
        if Path(filepath).name == SKYLAUNCHER_PACKAGE:
            self.skyos.open_skylauncher(filepath)
            return True
        ext = os.path.splitext(filepath)[1].lower()
        
        if ext in self.associations:
            app_name, open_func = self.associations[ext]
            try:
                open_func(filepath)
                return True
            except Exception as e:
                messagebox.showerror("Ошибка", f"Не удалось открыть файл в {app_name}:\n{e}")
                return False
        else:
            # Если расширение не ассоциировано, спрашиваем пользователя
            return self.ask_for_association(filepath, ext)
    
    def ask_for_association(self, filepath, ext):
        """Спрашивает пользователя, как открыть файл с неизвестным расширением."""
        filename = os.path.basename(filepath)
        result = messagebox.askyesnocancel(
            "Неизвестный тип файла",
            f"Файл '{filename}' имеет неизвестное расширение '{ext}'.\n\n"
            "Открыть в системном приложении?\n"
            "Да - открыть в системном приложении\n"
            "Нет - открыть в текстовом редакторе SkyOS\n"
            "Отмена - ничего не делать"
        )
        
        if result is None:  # Отмена
            return False
        elif result:  # Да - открыть в Windows
            try:
                os.startfile(filepath) if os.name == 'nt' else subprocess.Popen(['xdg-open', filepath])
                return True
            except Exception as e:
                messagebox.showerror("Ошибка", f"Не удалось открыть файл в Windows:\n{e}")
                return False
        else:  # Нет - открыть в текстовом редакторе SkyOS
            self.open_in_editor(filepath)
            return True
    
    def open_in_editor(self, filepath):
        """Открывает файл в текстовом редакторе."""
        self.skyos.open_editor(filepath)
    
    def open_pdf(self, filepath):
        self.skyos.open_browser(Path(filepath).resolve().as_uri())

    def show_pdf(self, image):
        viewer = ImageViewerApp(self.skyos)
        viewer.img = image
        viewer.orig = image.copy()
        viewer.display()
    def open_in_viewer(self, filepath):
        """Открывает изображение в просмотрщике."""
        self.skyos.open_image_viewer(filepath)
    
    def open_in_music(self, filepath):
        """Открывает аудиофайл в музыкальном плеере."""
        self.skyos.open_media_player(filepath)
    
    def open_skf_script(self, filepath):
        """Запускает .skf скрипт через SkyForge в терминале."""
        term = TerminalApp(self.skyos)
        term.current_dir = os.path.dirname(filepath)
        term.prompt_label.config(text=term.prompt())
        term.run_external([term.get_python_cmd()[0], "-m", "skyforge", filepath])
    
    def open_in_video(self, filepath):
        """Открывает видео в видеоплеере (заглушка)."""
        messagebox.showinfo("Инфо", "Видеоплеер пока не реализован")


# ==================== Расширенные настройки ====================
STASYA = Path("/usr/bin/stasyavpn")


class StasyaWindow(AppWindow):
    def __init__(self, desktop):
        super().__init__(desktop, "StasyaVPN", 460, 270)
        self.status = tk.Label(self.body, text="Проверяю подключение…", bg=self.bg, fg=self.fg,
                               font=("Arial", 12, "bold"), wraplength=410)
        self.status.pack(pady=(20, 6))
        self.server = ttk.Label(self.body)
        self.server.pack()
        if not STASYA.is_file():
            self.status.config(text="Установите пакет StasyaVPN для Debian.")
            return
        self.busy = False
        self.timer = None
        self.controls = ttk.Frame(self.body)
        self.controls.pack(side=tk.BOTTOM, pady=14)
        self.connect = ttk.Button(self.controls, text="Подключить", command=lambda: self.request("connect"))
        self.disconnect = ttk.Button(self.controls, text="Отключить", command=lambda: self.request("disconnect"))
        self.profile = ttk.Button(self.controls, text="Импорт JSON", command=self.import_profile)
        for button in (self.connect, self.disconnect, self.profile):
            button.pack(side=tk.LEFT, padx=4)
        self.request()

    def import_profile(self):
        path = filedialog.askopenfilename(parent=self.win, initialdir=self.parent.DOWNLOADS_DIR,
                                          filetypes=[("Профиль Stasya", "*.json")])
        if path:
            self.request("import", path)

    def request(self, *args):
        if self.busy or self.closing:
            return
        if self.timer:
            self.win.after_cancel(self.timer)
            self.timer = None
        self.busy = True
        for button in (self.connect, self.disconnect, self.profile):
            button.config(state="disabled")

        def worker():
            try:
                if args:
                    result = subprocess.run([str(STASYA), *args], capture_output=True, timeout=90)
                    if result.returncode:
                        message = {2: "Проверьте профиль JSON", 3: "Доступ отклонён",
                                   5: "Дождитесь завершения операции"}.get(result.returncode, "Ошибка службы")
                        self.parent.post_ui(self.parent.notify, "StasyaVPN", message)
                result = subprocess.run([str(STASYA), "status", "--json"], capture_output=True, timeout=2)
                data = json.loads(result.stdout)
                state, server, message = data["state"], data["server"], data["message"]
                if state not in ("connected", "disconnected", "connecting", "disconnecting", "error"):
                    raise ValueError("Неизвестный статус")
                self.post_ui(self.display, state, str(server), str(message))
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                self.post_ui(self.display, "error", "", "Служба StasyaVPN недоступна")

        threading.Thread(target=worker, daemon=True).start()

    def display(self, state, server, message):
        self.busy = False
        connected = state == "connected"
        idle = state in ("disconnected", "error")
        color = "#62dcb2" if connected else self.fg
        self.status.config(text=message[:200], fg=color)
        self.server.config(text=server[:80])
        self.parent.stasya_btn.config(text="● VPN" if connected else "VPN", fg=color)
        for button, enabled in ((self.connect, idle), (self.disconnect, connected or state == "connecting"),
                                (self.profile, idle)):
            button.config(state="normal" if enabled else "disabled")
        self.timer = self.win.after(1500 if not self.minimized else 10000, self.request)

    def close(self):
        if getattr(self, "timer", None):
            self.win.after_cancel(self.timer)
        super().close()


def bluetooth_devices():
    """BlueZ хранит адрес и имя раздельно. Alias учитывает пользовательское название."""
    import dbus
    bus = dbus.SystemBus()
    manager = dbus.Interface(bus.get_object("org.bluez", "/"), "org.freedesktop.DBus.ObjectManager")
    devices = []
    for interfaces in manager.GetManagedObjects(timeout=5).values():
        properties = interfaces.get("org.bluez.Device1")
        if not properties:
            continue
        address = str(properties["Address"])
        if not re.fullmatch(r"(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}", address):
            continue
        name = "Без имени"
        for field in ("Alias", "Name"):
            value = str(properties.get(field, "")).strip()
            if value and value.upper().replace("-", ":") != address.upper():
                name = value
                break
        devices.append((name, address, bool(properties.get("Paired")), bool(properties.get("Connected"))))
    return sorted(devices, key=lambda item: (not item[3], not item[2], item[0].casefold()))


class BluetoothWindow(AppWindow):
    def __init__(self, desktop):
        super().__init__(desktop, "Bluetooth", 540, 380)
        self.devices = []
        self.list = tk.Listbox(self.body, bg=self.entry_bg, fg=self.fg, font=("Arial", 11), bd=0,
                               highlightthickness=0, selectbackground=desktop.COLORS["select_bg"])
        self.list.pack(fill=tk.BOTH, expand=True, padx=14, pady=12)
        self.list.bind("<Double-Button-1>", lambda e: self.action("connect"))
        self.status = ttk.Label(self.body)
        self.status.pack(fill=tk.X, padx=14)
        bar = ttk.Frame(self.body)
        bar.pack(pady=12)
        self.buttons = []
        for label, action in [("Сканировать", "scan"), ("Подключить", "connect"), ("Отключить", "disconnect")]:
            button = ttk.Button(bar, text=label, command=lambda cmd=action: self.action(cmd))
            button.pack(side=tk.LEFT, padx=4)
            self.buttons.append(button)
        self.action("scan")

    def action(self, command):
        if self.buttons[0].instate(["disabled"]):
            return
        address = None
        paired = False
        if command != "scan":
            if not self.list.curselection():
                self.status.config(text="Выберите устройство.")
                return
            name, address, paired, _ = self.devices[self.list.curselection()[0]]
            self.status.config(text=f"{name} · {address}")
        else:
            self.status.config(text="Ищу устройства…")
        for button in self.buttons:
            button.config(state="disabled")

        def worker():
            try:
                if command == "scan":
                    subprocess.run(["bluetoothctl", "--timeout", "5", "scan", "on"],
                                   capture_output=True, timeout=9, check=True)
                else:
                    if command == "connect" and not paired:
                        subprocess.run(["bluetoothctl", "pair", address],
                                       capture_output=True, timeout=30, check=True)
                    subprocess.run(["bluetoothctl", command, address],
                                   capture_output=True, timeout=20, check=True)
                self.post_ui(self.display, bluetooth_devices(), address)
            except Exception as error:
                self.post_ui(self.display, self.devices, address, str(error))

        threading.Thread(target=worker, daemon=True).start()

    def display(self, devices, selected, error=None):
        self.devices = devices
        self.list.delete(0, tk.END)
        for i, (name, address, paired, connected) in enumerate(devices):
            state = "Подключено" if connected else "Сопряжено" if paired else "Доступно"
            self.list.insert(tk.END, f"{name}  ·  {address}  ·  {state}")
            if selected == address:
                self.list.selection_set(i)
        self.status.config(text=error or f"Устройств в BlueZ: {len(devices)}")
        for button in self.buttons:
            button.config(state="normal")


class SettingsApp(AppWindow):
    def __init__(self, parent):
        super().__init__(parent, "Настройки", 700, 550)
        self.create_widgets()

    def create_widgets(self):
        self.notebook = ttk.Notebook(self.body)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        # ---- Система ----
        self.system_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.system_frame, text="Система")

        ttk.Label(self.system_frame, text="Имя компьютера:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.comp_var = tk.StringVar(value=self.parent.computer_name)
        ttk.Entry(self.system_frame, textvariable=self.comp_var, width=30).grid(row=0, column=1, padx=5)
        ttk.Button(self.system_frame, text="Сохранить", command=self.save_comp).grid(row=0, column=2, padx=5)

        ttk.Label(self.system_frame, text="Рабочая группа:").grid(row=1, column=0, sticky=tk.W, pady=5)
        self.workgroup_var = tk.StringVar(value="WORKGROUP")
        ttk.Entry(self.system_frame, textvariable=self.workgroup_var, width=30).grid(row=1, column=1, padx=5)

        ttk.Label(self.system_frame, text="Автоматический вход:").grid(row=2, column=0, sticky=tk.W, pady=5)
        self.auto_login_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(self.system_frame, variable=self.auto_login_var).grid(row=2, column=1, sticky=tk.W)

        ttk.Label(self.system_frame, text="Производительность:").grid(row=3, column=0, sticky=tk.W, pady=5)
        ttk.Combobox(self.system_frame, values=["Максимальная", "Сбалансированная", "Экономия энергии"]).grid(row=3, column=1)
        ttk.Button(self.system_frame, text="💾 Сохранять файлы на диск/флешку...", command=self.setup_persist).grid(row=4, column=0, columnspan=2, sticky=tk.W, pady=8)

        # ---- Устройства ----
        self.devices_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.devices_frame, text="Устройства")

        ttk.Label(self.devices_frame, text="Bluetooth:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.bluetooth_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(self.devices_frame, text="Включён", variable=self.bluetooth_var, command=self.toggle_bluetooth).grid(row=0, column=1, sticky=tk.W)
        ttk.Button(self.devices_frame, text="📡 Менеджер Bluetooth...", command=self.open_bt_manager).grid(row=0, column=2, padx=5)

        ttk.Label(self.devices_frame, text="Мышь:").grid(row=1, column=0, sticky=tk.W, pady=5)
        ttk.Button(self.devices_frame, text="Настройки мыши", command=self.open_mouse_settings).grid(row=1, column=1)

        ttk.Label(self.devices_frame, text="Клавиатура:").grid(row=2, column=0, sticky=tk.W, pady=5)
        ttk.Button(self.devices_frame, text="Настройки клавиатуры", command=self.open_keyboard_settings).grid(row=2, column=1)

        ttk.Label(self.devices_frame, text="Принтеры:").grid(row=3, column=0, sticky=tk.W, pady=5)
        ttk.Button(self.devices_frame, text="Добавить принтер", command=self.add_printer).grid(row=3, column=1)

        # В методе create_widgets класса SettingsApp добавьте новую вкладку:
        self.assoc_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.assoc_frame, text="Ассоциации файлов")

        # Список расширений и приложений
        assoc_list = ttk.Treeview(self.assoc_frame, columns=('ext', 'app'), show='headings', height=15)
        assoc_list.heading('ext', text='Расширение')
        assoc_list.heading('app', text='Приложение')
        assoc_list.column('ext', width=100)
        assoc_list.column('app', width=200)

        # Заполняем данными из ассоциаций
        for ext, (app_name, _) in self.parent.file_association_manager.associations.items():
            assoc_list.insert('', tk.END, values=(ext, app_name))

        assoc_list.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        # ---- Сеть и Интернет (настоящие настройки) ----
        self.network_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.network_frame, text="Сеть и Интернет")

        # Кнопка обновления
        refresh_btn = ttk.Button(self.network_frame, text="Обновить", command=self.refresh_network)
        refresh_btn.pack(anchor=tk.W, padx=5, pady=5)

        # Таблица адаптеров
        columns = ('name', 'status', 'ip', 'speed', 'mac')
        self.network_tree = ttk.Treeview(self.network_frame, columns=columns, show='headings', height=8)
        self.network_tree.heading('name', text='Адаптер')
        self.network_tree.heading('status', text='Состояние')
        self.network_tree.heading('ip', text='IP-адрес')
        self.network_tree.heading('speed', text='Скорость (Мбит/с)')
        self.network_tree.heading('mac', text='MAC-адрес')

        self.network_tree.column('name', width=200)
        self.network_tree.column('status', width=100)
        self.network_tree.column('ip', width=150)
        self.network_tree.column('speed', width=100)
        self.network_tree.column('mac', width=150)

        scroll = ttk.Scrollbar(self.network_frame, orient=tk.VERTICAL, command=self.network_tree.yview)
        self.network_tree.configure(yscrollcommand=scroll.set)

        self.network_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5, pady=5)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

        # Кнопки управления адаптером
        btn_frame = ttk.Frame(self.network_frame)
        btn_frame.pack(fill=tk.X, padx=5, pady=5)

        ttk.Button(btn_frame, text="Включить выбранный", command=self.enable_selected_adapter).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text="Отключить выбранный", command=self.disable_selected_adapter).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text="Обновить IP", command=self.renew_ip).pack(side=tk.LEFT, padx=2)

        # Информация о Wi-Fi (если есть)
        self.wifi_frame = ttk.LabelFrame(self.network_frame, text="Доступные Wi-Fi сети")
        self.wifi_frame.pack(fill=tk.X, padx=5, pady=5)

        self.wifi_listbox = tk.Listbox(self.wifi_frame, bg=self.entry_bg, fg=self.fg, height=5)
        self.wifi_listbox.pack(fill=tk.X, padx=5, pady=5)

        wifi_btn_frame = ttk.Frame(self.wifi_frame)
        wifi_btn_frame.pack(fill=tk.X, padx=5, pady=5)

        ttk.Button(wifi_btn_frame, text="Сканировать", command=self.scan_wifi).pack(side=tk.LEFT, padx=2)
        ttk.Button(wifi_btn_frame, text="Подключиться", command=self.connect_wifi).pack(side=tk.LEFT, padx=2)

        # Загружаем данные при создании
        self.refresh_network()
        self.scan_wifi()

        # ---- Персонализация ----
        self.personal_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.personal_frame, text="Персонализация")

        ttk.Label(self.personal_frame, text="Тема:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.theme_var = tk.StringVar(value=self.parent.CURRENT_THEME)
        ttk.Combobox(self.personal_frame, textvariable=self.theme_var, values=("dark", "light")).grid(row=0, column=1)

        ttk.Label(self.personal_frame, text="Обои:").grid(row=1, column=0, sticky=tk.W, pady=5)
        self.wp_var = tk.StringVar(value=self.parent.DEFAULT_WALLPAPER or "")
        ttk.Entry(self.personal_frame, textvariable=self.wp_var, width=25).grid(row=1, column=1)

        ttk.Button(self.personal_frame, text="Обзор...", command=self.browse_wallpaper).grid(row=1, column=2)
        ttk.Button(self.personal_frame, text="По умолчанию", command=lambda: self.wp_var.set("")).grid(row=1, column=3)

        ttk.Label(self.personal_frame, text="Цвет акцента:").grid(row=2, column=0, sticky=tk.W, pady=5)
        self.accent_color = tk.StringVar(value="#ff594d")
        ttk.Button(self.personal_frame, text="Выбрать", command=self.choose_accent).grid(row=2, column=1)

        ttk.Label(self.personal_frame, text="Экран блокировки:").grid(row=3, column=0, sticky=tk.W, pady=5)
        ttk.Button(self.personal_frame, text="Настроить", command=self.lockscreen_settings).grid(row=3, column=1)

        self.motion_var = tk.BooleanVar(value=self.parent.animations_enabled)
        self.stats_var = tk.BooleanVar(value=self.parent.show_stats)
        ttk.Checkbutton(self.personal_frame, text="Анимации окон", variable=self.motion_var).grid(
            row=4, column=1, sticky=tk.W)
        ttk.Checkbutton(self.personal_frame, text="Показать CPU и ОЗУ", variable=self.stats_var).grid(
            row=5, column=1, sticky=tk.W)
        ttk.Button(self.personal_frame, text="Применить", command=self.apply_appearance).grid(row=6, column=1, pady=10)

        # ---- Приложения ----
        self.apps_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.apps_frame, text="Приложения")

        ttk.Label(self.apps_frame, text="Автозагрузка:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.autostart_listbox = tk.Listbox(self.apps_frame, bg=self.entry_bg, fg=self.fg, height=5)
        self.autostart_listbox.grid(row=1, column=0, columnspan=2, sticky=tk.W+tk.E, padx=5)
        for app_p in self.parent.autostart_apps:
            self.autostart_listbox.insert(tk.END, app_p)
        ttk.Button(self.apps_frame, text="Добавить", command=self.add_to_autostart).grid(row=2, column=0)
        ttk.Button(self.apps_frame, text="Удалить", command=self.remove_from_autostart).grid(row=2, column=1)

        ttk.Label(self.apps_frame, text="Браузер по умолчанию").grid(row=3, column=0, sticky=tk.W, pady=5)
        ttk.Button(self.apps_frame, text="Firefox", command=self.parent.open_browser).grid(row=3, column=1)
        ttk.Label(self.apps_frame, text="Папка загрузок").grid(row=4, column=0, sticky=tk.W, pady=5)
        ttk.Button(self.apps_frame, text="Открыть", command=lambda: self.parent.open_file_manager(
            self.parent.DOWNLOADS_DIR)).grid(row=4, column=1)

        # ---- Учётные записи ----
        self.accounts_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.accounts_frame, text="Учётные записи")

        ttk.Label(self.accounts_frame, text=f"Текущий пользователь: {self.parent.current_user}").pack(pady=10)
        ttk.Button(self.accounts_frame, text="Сменить пароль", command=self.chpass).pack(pady=5)
        ttk.Button(self.accounts_frame, text="Новый пользователь", command=self.new_user).pack(pady=5)
        ttk.Button(self.accounts_frame, text="Семейная безопасность", command=self.family_safety).pack(pady=5)

        # ---- Время и язык ----
        self.time_lang_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.time_lang_frame, text="Время и язык")

        ttk.Label(self.time_lang_frame, text="Часовой пояс:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.timezone_var = tk.StringVar(value="Europe/Moscow")
        ttk.Combobox(self.time_lang_frame, textvariable=self.timezone_var, values=["Europe/Moscow", "Europe/London", "America/New_York"]).grid(row=0, column=1)

        ttk.Label(self.time_lang_frame, text="Формат даты:").grid(row=1, column=0, sticky=tk.W, pady=5)
        self.date_format_var = tk.StringVar(value="DD.MM.YYYY")
        ttk.Entry(self.time_lang_frame, textvariable=self.date_format_var).grid(row=1, column=1)

        ttk.Label(self.time_lang_frame, text="Формат времени:").grid(row=2, column=0, sticky=tk.W, pady=5)
        self.time_format_var = tk.StringVar(value="24H")
        ttk.Combobox(self.time_lang_frame, textvariable=self.time_format_var, values=["24H", "12H"]).grid(row=2, column=1)

        ttk.Label(self.time_lang_frame, text="Язык интерфейса:").grid(row=3, column=0, sticky=tk.W, pady=5)
        self.lang_var = tk.StringVar(value="Русский")
        ttk.Combobox(self.time_lang_frame, textvariable=self.lang_var, values=["Русский", "English", "Deutsch"]).grid(row=3, column=1)

        # ---- Игровой режим ----
        self.gaming_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.gaming_frame, text="Игровой режим")

        self.game_mode_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(self.gaming_frame, text="Включить игровой режим", variable=self.game_mode_var).pack(anchor=tk.W, pady=5)

        ttk.Label(self.gaming_frame, text="Максимальная производительность:").pack(anchor=tk.W)
        self.max_perf_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(self.gaming_frame, variable=self.max_perf_var).pack(anchor=tk.W)

        ttk.Label(self.gaming_frame, text="Блокировка уведомлений:").pack(anchor=tk.W)
        self.block_notif_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(self.gaming_frame, variable=self.block_notif_var).pack(anchor=tk.W)

       # ---- Обновление и безопасность ----
        self.security_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.security_frame, text="Обновление и безопасность")

        # === БЕЗОПАСНОСТЬ ===
        security_notebook = ttk.Notebook(self.security_frame)
        security_notebook.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        # ---- Вкладка "Антивирус и брандмауэр" ----
        self.antivirus_frame = ttk.Frame(security_notebook)
        security_notebook.add(self.antivirus_frame, text="Антивирус и брандмауэр")

        # Антивирус
        antivirus_frame = ttk.LabelFrame(self.antivirus_frame, text="Антивирус SkyShield")
        antivirus_frame.pack(fill=tk.X, padx=5, pady=5)

        status_frame = ttk.Frame(antivirus_frame)
        status_frame.pack(fill=tk.X, padx=5, pady=5)
        ttk.Label(status_frame, text="Статус:").pack(side=tk.LEFT)
        ttk.Label(status_frame, text="🛡️ Активен", foreground="green", font=("Arial", 10, "bold")).pack(side=tk.LEFT, padx=5)

        ttk.Button(antivirus_frame, text="Открыть антивирус", command=self.parent.open_antivirus).pack(anchor=tk.W, padx=5, pady=5)

        # Брандмауэр
        firewall_frame = ttk.LabelFrame(self.antivirus_frame, text="Брандмауэр Windows")
        firewall_frame.pack(fill=tk.X, padx=5, pady=5)

        fw_status_frame = ttk.Frame(firewall_frame)
        fw_status_frame.pack(fill=tk.X, padx=5, pady=5)
        ttk.Label(fw_status_frame, text="Состояние:").pack(side=tk.LEFT)
        self.firewall_var = tk.BooleanVar(value=True)
        self.firewall_status_label = ttk.Label(fw_status_frame, text="Включён", foreground="green")
        self.firewall_status_label.pack(side=tk.LEFT, padx=5)

        ttk.Checkbutton(firewall_frame, text="Включить брандмауэр", variable=self.firewall_var, 
                        command=self.toggle_firewall).pack(anchor=tk.W, padx=5, pady=5)

        # ---- Вкладка "Обновления" ----
        self.updates_frame = ttk.Frame(security_notebook)
        security_notebook.add(self.updates_frame, text="Обновления")

        # Информация о текущей версии
        current_frame = ttk.LabelFrame(self.updates_frame, text="Текущая версия")
        current_frame.pack(fill=tk.X, padx=5, pady=5)

        ver_frame = ttk.Frame(current_frame)
        ver_frame.pack(fill=tk.X, padx=5, pady=5)
        ttk.Label(ver_frame, text="SkyOS:").pack(side=tk.LEFT)
        self.current_version_label = ttk.Label(ver_frame, text=self.parent.VERSION, 
                                            font=("Arial", 10, "bold"))
        self.current_version_label.pack(side=tk.LEFT, padx=5)

        # Информация о последней версии
        latest_frame = ttk.LabelFrame(self.updates_frame, text="Последняя версия")
        latest_frame.pack(fill=tk.X, padx=5, pady=5)

        latest_ver_frame = ttk.Frame(latest_frame)
        latest_ver_frame.pack(fill=tk.X, padx=5, pady=5)
        ttk.Label(latest_ver_frame, text="Версия:").pack(side=tk.LEFT)
        self.latest_version_label = ttk.Label(latest_ver_frame, text="неизвестно", 
                                            font=("Arial", 10, "bold"))
        self.latest_version_label.pack(side=tk.LEFT, padx=5)

        ttk.Label(latest_ver_frame, text="Дата:").pack(side=tk.LEFT, padx=(20,0))
        self.latest_date_label = ttk.Label(latest_ver_frame, text="")
        self.latest_date_label.pack(side=tk.LEFT, padx=5)

        # Кнопки управления
        btn_frame = ttk.Frame(self.updates_frame)
        btn_frame.pack(fill=tk.X, padx=5, pady=5)

        ttk.Button(btn_frame, text="Проверить обновления", command=self.check_for_updates).pack(side=tk.LEFT, padx=2)
        self.update_btn = ttk.Button(btn_frame, text="Скачать обновление", command=self.download_update, state=tk.DISABLED)
        self.update_btn.pack(side=tk.LEFT, padx=2)

        # Прогресс
        self.update_progress = ttk.Progressbar(self.updates_frame, mode='determinate')
        self.update_progress.pack(fill=tk.X, padx=5, pady=5)

        # Статус обновления
        self.update_status = ttk.Label(self.updates_frame, text="")
        self.update_status.pack(fill=tk.X, padx=5, pady=2)

        # Что нового
        changelog_frame = ttk.LabelFrame(self.updates_frame, text="Что нового")
        changelog_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        self.changelog_text = scrolledtext.ScrolledText(
            changelog_frame, 
            bg=self.entry_bg, 
            fg=self.fg, 
            height=8,
            wrap=tk.WORD
        )
        self.changelog_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        # Загружаем историю текущей версии
        self.load_current_changelog()

        # ---- Вкладка "Восстановление системы" ----
        self.restore_frame = ttk.Frame(security_notebook)
        security_notebook.add(self.restore_frame, text="Восстановление системы")

        restore_info = ttk.LabelFrame(self.restore_frame, text="Точки восстановления")
        restore_info.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        ttk.Label(restore_info, text="Защита системы включена").pack(anchor=tk.W, padx=5, pady=5)

        self.restore_listbox = tk.Listbox(restore_info, bg=self.entry_bg, fg=self.fg, height=5)
        self.restore_listbox.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.restore_listbox.insert(tk.END, "Автоматическая точка 28.02.2026")
        self.restore_listbox.insert(tk.END, "Перед установкой обновления 27.02.2026")

        btn_restore_frame = ttk.Frame(restore_info)
        btn_restore_frame.pack(fill=tk.X, padx=5, pady=5)

        ttk.Button(btn_restore_frame, text="Создать точку", command=self.create_restore_point).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_restore_frame, text="Восстановить", command=self.restore_system).pack(side=tk.LEFT, padx=2)

        # ---- Специальные возможности ----
        self.access_frame = ttk.Frame(self.notebook)
        self.notebook.add(self.access_frame, text="Специальные возможности")

        self.narrator_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(self.access_frame, text="Экранный диктор", variable=self.narrator_var).pack(anchor=tk.W, pady=2)

        self.magnifier_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(self.access_frame, text="Экранная лупа", variable=self.magnifier_var).pack(anchor=tk.W, pady=2)

        self.high_contrast_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(self.access_frame, text="Высокая контрастность", variable=self.high_contrast_var).pack(anchor=tk.W, pady=2)

        ttk.Button(self.access_frame, text="Калибровка цветов", command=self.color_calibration).pack(pady=5)

    # Методы-заглушки (можно реализовать реальную логику)
    def setup_persist(self):
        t = filedialog.askdirectory(title="Выберите диск или флешку (/media/... или /mnt/...)")
        if not t:
            return
        if os.name == "nt":
            messagebox.showinfo("Хранилище", "Для переноса профиля нужна Linux-версия SkyOS.")
            return
        p = os.path.join(t, "SkyOS_Persistent_Data")
        if Path(p).resolve().is_relative_to(Path(self.parent.SKYOS_ROOT).resolve()):
            messagebox.showerror("Хранилище", "Выберите папку вне SkyOS_User.")
            return
        if os.path.islink(self.parent.SKYOS_ROOT):
            messagebox.showinfo("Хранилище", "Профиль уже перенесён.")
            return
        if os.path.exists(p) and os.listdir(p):
            messagebox.showerror("Хранилище", "Выберите пустое хранилище, чтобы не смешать профили.")
            return
        os.makedirs(p, exist_ok=True)
        if os.name != "nt":
            if not os.path.islink(self.parent.SKYOS_ROOT):
                for root, _dirs, files in os.walk(self.parent.SKYOS_ROOT):
                    rel = os.path.relpath(root, self.parent.SKYOS_ROOT)
                    dst_root = os.path.join(p, rel) if rel != "." else p
                    os.makedirs(dst_root, exist_ok=True)
                    for f in files:
                        dst_f = os.path.join(dst_root, f)
                        if not os.path.exists(dst_f):
                            shutil.copy2(os.path.join(root, f), dst_f)
                # Никогда не удаляем старый каталог при переносе профиля.
                original = Path(self.parent.SKYOS_ROOT)
                backup = original.with_name(f"SkyOS_User.backup-{time.time_ns()}")
                original.rename(backup)
                try:
                    original.symlink_to(Path(p).resolve(), target_is_directory=True)
                except OSError:
                    backup.rename(original)
                    raise
                messagebox.showinfo("Готово", f"Профиль перенесён в {p}. Резервная копия: {backup}")
    def save_comp(self):
        n = self.comp_var.get().strip()
        if n:
            self.parent.computer_name = n
            self.parent.root.title(f"{self.parent.APP_NAME} {self.parent.VERSION} - {self.parent.computer_name} - Пользователь: {self.parent.current_user}")
            self.parent.save_settings()
            play_sound("success")
            messagebox.showinfo("Успех", "Имя компьютера сохранено.")

    def get_network_info(self):
        """Возвращает информацию о сетевых адаптерах."""
        info = []
        try:
            import psutil
            # Используем psutil для получения статистики
            stats = psutil.net_if_stats()
            addrs = psutil.net_if_addrs()
            
            for iface, addr_list in addrs.items():
                if iface in stats:
                    stat = stats[iface]
                    status = "Подключено" if stat.isup else "Отключено"
                    speed = stat.speed if stat.speed > 0 else "N/A"
                    
                    # Ищем IPv4 адрес
                    ipv4 = "Нет IP"
                    for addr in addr_list:
                        if addr.family == 2:  # AF_INET
                            ipv4 = addr.address
                            break
                    
                    info.append({
                        'name': iface,
                        'status': status,
                        'ip': ipv4,
                        'speed': speed,
                        'mac': next((a.address for a in addr_list if a.family == 17), "N/A")  # AF_PACKET
                    })
        except ImportError:
            # Если psutil нет, используем netsh
            try:
                result = subprocess.run(['netsh', 'interface', 'show', 'interface'], 
                                    capture_output=True, text=True, encoding='cp866')
                lines = result.stdout.split('\n')
                for line in lines[3:]:  # пропускаем заголовки
                    if '---' in line:
                        continue
                    parts = line.split()
                    if len(parts) >= 4:
                        status = "Подключено" if "Подключен" in line else "Отключено"
                        name = ' '.join(parts[3:]) if len(parts) > 3 else parts[3]
                        info.append({
                            'name': name,
                            'status': status,
                            'ip': self.get_ip_for_adapter(name),
                            'speed': 'N/A',
                            'mac': self.get_mac_for_adapter(name)
                        })
            except:
                info.append({'name': 'Не удалось получить информацию', 'status': '', 'ip': '', 'speed': '', 'mac': ''})
        
        return info

    def get_ip_for_adapter(self, adapter_name):
        """Получает IP-адрес для адаптера через ipconfig."""
        try:
            result = subprocess.run(['ipconfig'], capture_output=True, text=True, encoding='cp866')
            lines = result.stdout.split('\n')
            in_adapter = False
            for line in lines:
                if adapter_name in line:
                    in_adapter = True
                if in_adapter and 'IPv4' in line:
                    return line.split(':')[-1].strip()
            return "Нет IP"
        except:
            return "?"

    def get_mac_for_adapter(self, adapter_name):
        """Получает MAC-адрес для адаптера."""
        try:
            result = subprocess.run(['getmac', '/v'], capture_output=True, text=True, encoding='cp866')
            lines = result.stdout.split('\n')
            for line in lines:
                if adapter_name in line:
                    parts = line.split()
                    if len(parts) >= 2:
                        return parts[1]
            return "N/A"
        except:
            return "N/A"

    def toggle_adapter(self, adapter_name, enable):
        """Включает или отключает сетевой адаптер."""
        state = "enable" if enable else "disable"
        try:
            subprocess.run(['netsh', 'interface', 'set', 'interface', f'name={adapter_name}', f'admin={state}'], 
                        capture_output=True, check=True)
            play_sound("success")
            return True
        except:
            play_sound("error")
            return False

    def open_bt_manager(self):
        self.parent.open_bt_manager()

    def toggle_bluetooth(self):
        if os.name != "nt":
            os.system(f"bluetoothctl power {'on' if self.bluetooth_var.get() else 'off'} >/dev/null 2>&1 &")
        play_sound("success")

    def open_mouse_settings(self):
        if os.name == "nt":
            subprocess.Popen(["main.cpl"])
        else:
            messagebox.showinfo("Мышь", "Настройки мыши доступны в системе через xinput.")

    def open_keyboard_settings(self):
        if os.name == "nt":
            subprocess.Popen(["main.cpl", "keyboard"])
        else:
            messagebox.showinfo("Клавиатура", "Смена раскладки: Alt+Shift или Ctrl+Shift.")

    def add_printer(self):
        if os.name == "nt":
            subprocess.Popen(["control", "printers"])
        elif shutil.which("system-config-printer"):
            subprocess.Popen(["system-config-printer"])
        else:
            messagebox.showinfo("Принтеры", "Установите пакет system-config-printer.")

    def toggle_wifi(self):
        play_sound("success")

    def open_vpn(self):
        self.parent.open_vpn()

    def refresh_network(self):
        """Обновляет список сетевых адаптеров."""
        # Очищаем старые данные
        for item in self.network_tree.get_children():
            self.network_tree.delete(item)
        
        # Получаем информацию в отдельном потоке
        threading.Thread(target=self._refresh_network_thread, daemon=True).start()

    def _refresh_network_thread(self):
        info = self.get_network_info()
        self.post_ui(lambda: self._update_network_tree(info))

    def _update_network_tree(self, info):
        for adapter in info:
            self.network_tree.insert('', tk.END, values=(
                adapter['name'],
                adapter['status'],
                adapter['ip'],
                str(adapter['speed']),
                adapter['mac']
            ))

    def enable_selected_adapter(self):
        selected = self.network_tree.selection()
        if not selected:
            messagebox.showinfo("Инфо", "Выберите адаптер")
            return
        item = self.network_tree.item(selected[0])
        name = item['values'][0]
        if self.toggle_adapter(name, True):
            self.refresh_network()

    def disable_selected_adapter(self):
        selected = self.network_tree.selection()
        if not selected:
            messagebox.showinfo("Инфо", "Выберите адаптер")
            return
        item = self.network_tree.item(selected[0])
        name = item['values'][0]
        if self.toggle_adapter(name, False):
            self.refresh_network()

    def renew_ip(self):
        """Обновляет IP-адрес для выбранного адаптера (ipconfig /renew)."""
        if os.name != "nt":
            self.refresh_network()
            return
        selected = self.network_tree.selection()
        if not selected:
            messagebox.showinfo("Инфо", "Выберите адаптер")
            return
        
        if messagebox.askyesno("Подтверждение", "Это может занять некоторое время. Продолжить?"):
            threading.Thread(target=self._renew_ip_thread, daemon=True).start()

    def _renew_ip_thread(self):
        try:
            subprocess.run(['ipconfig', '/renew'], capture_output=True, timeout=30)
            self.post_ui(lambda: messagebox.showinfo("Успех", "IP-адрес обновлён"))
            self.post_ui(self.refresh_network)
        except Exception as e:
            self.post_ui(messagebox.showerror, "Ошибка", f"Не удалось обновить IP:\n{e}")

    def scan_wifi(self):
        """Сканирует доступные Wi-Fi сети (требует прав администратора)."""
        self.wifi_listbox.delete(0, tk.END)
        self.wifi_listbox.insert(tk.END, "Сканирование...")
        
        def scan():
            try:
                if os.name != "nt":
                    out = subprocess.check_output(["nmcli", "-t", "-f", "SSID,SIGNAL", "dev", "wifi", "list",
                                                   "--rescan", "yes"], text=True, timeout=20)
                    nets = []
                    for line in out.splitlines():
                        name, _, signal_strength = line.rpartition(":")
                        name = name.replace(r"\:", ":")
                        if name and signal_strength.isdigit():
                            nets.append(f"{name} ({signal_strength}%)")
                    nets = list(dict.fromkeys(nets))
                    self.post_ui(lambda: self._update_wifi_list(nets)); return
                # Пытаемся получить список через netsh
                result = subprocess.run(['netsh', 'wlan', 'show', 'networks'], 
                                    capture_output=True, text=True, encoding='cp866')
                lines = result.stdout.split('\n')
                networks = []
                ssid = None
                for line in lines:
                    if 'SSID' in line and ':' in line:
                        ssid = line.split(':')[1].strip()
                    elif 'Сигнал' in line and ssid:
                        signal = line.split(':')[1].strip()
                        networks.append(f"{ssid} ({signal})")
                        ssid = None
                
                self.post_ui(lambda: self._update_wifi_list(networks))
            except Exception as e:
                self.post_ui(lambda: self.wifi_listbox.delete(0, tk.END))
                self.post_ui(self.wifi_listbox.insert, tk.END, f"Ошибка: {e}")
        
        threading.Thread(target=scan, daemon=True).start()

    def _update_wifi_list(self, networks):
        self.wifi_listbox.delete(0, tk.END)
        if networks:
            for net in networks:
                self.wifi_listbox.insert(tk.END, net)
        else:
            self.wifi_listbox.insert(tk.END, "Wi-Fi сети не найдены")

    def connect_wifi(self):
        """Подключается к выбранной Wi-Fi сети."""
        selected = self.wifi_listbox.curselection()
        if not selected:
            messagebox.showinfo("Инфо", "Выберите сеть")
            return
        
        net_text = self.wifi_listbox.get(selected[0])
        if net_text == "Сканирование..." or net_text.startswith(("Ошибка:", "Wi-Fi сети не найдены")):
            return
        ssid = net_text.rsplit(" (", 1)[0]
        
        # Запрашиваем пароль
        password = simpledialog.askstring("Подключение к Wi-Fi", 
                                        f"Введите пароль для сети {ssid}:",
                                        show='*')
        if not password:
            return
        
        def connect():
            try:
                if os.name != "nt":
                    r = subprocess.run(["nmcli", "dev", "wifi", "connect", ssid, "password", password],
                                       capture_output=True, text=True, timeout=45)
                    self.post_ui(lambda: messagebox.showinfo("Wi-Fi", r.stdout or r.stderr)); return
                # Создаем профиль временно
                profile = f"""<?xml version="1.0"?>
    <WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">
        <name>{ssid}</name>
        <SSIDConfig>
            <SSID>
                <name>{ssid}</name>
            </SSID>
        </SSIDConfig>
        <connectionType>ESS</connectionType>
        <connectionMode>auto</connectionMode>
        <MSM>
            <security>
                <authEncryption>
                    <authentication>WPA2PSK</authentication>
                    <encryption>AES</encryption>
                    <useOneX>false</useOneX>
                </authEncryption>
                <sharedKey>
                    <keyType>passPhrase</keyType>
                    <protected>false</protected>
                    <keyMaterial>{password}</keyMaterial>
                </sharedKey>
            </security>
        </MSM>
    </WLANProfile>"""
                
                # Сохраняем временный файл
                temp_file = os.path.join(tempfile.gettempdir(), "wifi_profile.xml")
                with open(temp_file, "w", encoding="utf-8") as f:
                    f.write(profile)
                
                # Добавляем профиль
                subprocess.run(['netsh', 'wlan', 'add', 'profile', f'filename={temp_file}'], check=True)
                # Подключаемся
                subprocess.run(['netsh', 'wlan', 'connect', f'name={ssid}'], check=True)
                
                self.post_ui(messagebox.showinfo, "Успех", f"Подключение к {ssid} выполнено")
            except Exception as e:
                self.post_ui(messagebox.showerror, "Ошибка", f"Не удалось подключиться:\n{e}")
        
        threading.Thread(target=connect, daemon=True).start()

    def browse_wallpaper(self):
        p = filedialog.askopenfilename(initialdir=self.parent.WALLPAPER_DIR, filetypes=[("Изображения","*.jpg *.jpeg *.png *.bmp")])
        if p:
            self.wp_var.set(p)

    def choose_accent(self):
        c = colorchooser.askcolor(title="Выберите цвет акцента")[1]
        if c:
            self.accent_color.set(c)

    def lockscreen_settings(self):
        if os.name == "nt":
            subprocess.Popen(["control", "/name Microsoft.LockScreen"])
        else:
            self.parent.lock_screen()

    def apply_appearance(self):
        self.parent.CURRENT_THEME = self.theme_var.get()
        self.parent.animations_enabled = self.motion_var.get()
        self.parent.show_stats = self.stats_var.get()
        if self.parent.CURRENT_THEME == "light":
            self.parent.COLORS.update(self.parent.LIGHT_THEME)
        else:
            self.parent.COLORS.update(self.parent.DARK_THEME)
        wp = self.wp_var.get()
        if wp and os.path.isfile(wp):
            self.parent.DEFAULT_WALLPAPER = wp
            self.parent.set_wallpaper(wp)
        else:
            self.parent.DEFAULT_WALLPAPER = None
            self.parent.set_wallpaper(None)
        self.parent.draw_stats()
        self.parent.save_settings()
        play_sound("success")
        messagebox.showinfo("Настройки", "Изменения применены. Некоторые требуют перезапуска.")

    def add_to_autostart(self):
        p = filedialog.askopenfilename(initialdir=self.parent.SKYOS_ROOT, title="Выберите программу или файл")
        if p and p not in self.parent.autostart_apps:
            self.parent.autostart_apps.append(p)
            self.autostart_listbox.insert(tk.END, p)
            self.parent.save_settings()
            play_sound("success")

    def remove_from_autostart(self):
        sel = self.autostart_listbox.curselection()
        if sel:
            idx = sel[0]
            self.parent.autostart_apps.pop(idx)
            self.autostart_listbox.delete(idx)
            self.parent.save_settings()
            play_sound("success")


    def chpass(self):
        old = simpledialog.askstring("Смена пароля", "Старый пароль:", show="*")
        if not old:
            return
        if self.parent.users[self.parent.current_user] != hash_password(old):
            play_sound("error")
            messagebox.showerror("Ошибка", "Неверный пароль")
            return
        n1 = simpledialog.askstring("Смена пароля", "Новый пароль:", show="*")
        if not n1:
            return
        n2 = simpledialog.askstring("Смена пароля", "Повторите:", show="*")
        if n1 != n2:
            play_sound("error")
            messagebox.showerror("Ошибка", "Пароли не совпадают")
            return
        self.parent.users[self.parent.current_user] = hash_password(n1)
        self.parent.save_users()
        play_sound("success")
        messagebox.showinfo("Успех", "Пароль изменён")

    def new_user(self):
        dlg = tk.Toplevel(self.win)
        dlg.title("Новый пользователь")
        dlg.geometry("300x200")
        dlg.configure(bg=self.bg)
        tk.Label(dlg, text="Имя:", bg=self.bg, fg=self.fg).pack(pady=5)
        e1 = tk.Entry(dlg, bg=self.entry_bg, fg=self.fg)
        e1.pack(pady=5)
        tk.Label(dlg, text="Пароль:", bg=self.bg, fg=self.fg).pack(pady=5)
        e2 = tk.Entry(dlg, show="*", bg=self.entry_bg, fg=self.fg)
        e2.pack(pady=5)
        def create():
            u = e1.get().strip()
            p = e2.get().strip()
            if not u or Path(u).name != u or u in (".", ".."):
                play_sound("error")
                messagebox.showerror("Ошибка", "Имя не может быть пустым")
                return
            if u in self.parent.users:
                play_sound("error")
                messagebox.showerror("Ошибка", "Пользователь уже существует")
                return
            self.parent.users[u] = hash_password(p)
            self.parent.save_users()
            play_sound("success")
            messagebox.showinfo("Успех", f"Пользователь {u} создан")
            dlg.destroy()
        tk.Button(dlg, text="Создать", command=create, bg=self.button_bg, fg=self.button_fg).pack(pady=10)

    def family_safety(self):
        messagebox.showinfo("Инфо", "Семейная безопасность пока не реализована.")

    def load_current_changelog(self):
        """Загружает историю изменений текущей версии."""
        changelog = [
            "Полноценный рабочий стол с перетаскиванием иконок",
            "Встроенный браузер на Chromium (через VLC)",
            "Медиаплеер с поддержкой всех популярных форматов",
            "Магазин приложений с установкой в один клик",
            "VPN-менеджер с поддержкой L2TP и OpenVPN",
            "Встроенный антивирус с защитой в реальном времени",
            "Системный монитор с графиками ресурсов",
            "Терминал для разработчиков с автодополнением",
            "Две темы оформления (тёмная/светлая)",
            "Автоматическое обновление через этот сайт"
        ]
        
        self.changelog_text.config(state=tk.NORMAL)
        self.changelog_text.delete(1.0, tk.END)
        self.changelog_text.insert(tk.END, f"Версия {self.parent.VERSION} (28.02.2026)\n")
        for item in changelog:
            self.changelog_text.insert(tk.END, f"• {item}\n")
        self.changelog_text.config(state=tk.DISABLED)

    def toggle_firewall(self):
        """Включает/отключает брандмауэр Windows."""
        state = "enable" if self.firewall_var.get() else "disable"
        try:
            subprocess.run(['netsh', 'advfirewall', 'set', 'allprofiles', 'state', state], 
                        capture_output=True, check=True)
            if self.firewall_var.get():
                self.firewall_status_label.config(text="Включён", foreground="green")
            else:
                self.firewall_status_label.config(text="Отключён", foreground="red")
            play_sound("success")
        except:
            play_sound("error")
            messagebox.showerror("Ошибка", "Не удалось изменить состояние брандмауэра")

    def create_restore_point(self):
        t = datetime.now().strftime("%d.%m.%Y %H:%M")
        self.restore_listbox.insert(tk.END, f"Точка {t}")
        messagebox.showinfo("Готово", "Точка создана")

    def restore_system(self):
        """Заглушка для восстановления системы."""
        messagebox.showinfo("Восстановление", "Функция восстановления системы будет доступна в следующей версии.")

    def check_for_updates(self):
        """Проверяет наличие обновлений на сайте."""
        self.update_status.config(text="Проверка обновлений...")
        self.update_progress.start(10)
        
        def check():
            try:
                import urllib.request
                import json
                
                url = "https://skyos-yw3s.onrender.com/version.json"
                
                req = urllib.request.Request(url, headers={'User-Agent': 'SkyOS Update Checker'})
                with urllib.request.urlopen(req, timeout=10) as response:
                    data = json.loads(response.read().decode('utf-8'))
                
                latest_version = data['version']
                self.download_url = data['download_url']
                self.latest_file_size = data.get('file_size', '265 МБ')
                changelog = data.get('changelog', [])
                release_date = data.get('release_date', 'Неизвестно')
                
                self.post_ui(lambda: self.update_check_result(
                    latest_version, release_date, changelog))
                
            except Exception as e:
                self.post_ui(self.update_status.config, {"text": f"Ошибка проверки: {e}"})
            finally:
                self.post_ui(self.update_progress.stop)
        
        threading.Thread(target=check, daemon=True).start()

    def update_check_result(self, latest_version, release_date, changelog):
        """Обрабатывает результат проверки обновлений."""
        self.latest_version_label.config(text=latest_version)
        self.latest_date_label.config(text=release_date)
        
        if self.compare_versions(latest_version, self.parent.VERSION) > 0:
            self.update_status.config(
                text=f"✨ Доступна новая версия от {release_date}!",
                foreground="green"
            )
            self.update_btn.config(state=tk.NORMAL)
            
            # Обновляем список изменений
            self.changelog_text.config(state=tk.NORMAL)
            self.changelog_text.delete(1.0, tk.END)
            self.changelog_text.insert(tk.END, f"Версия {latest_version} ({release_date})\n")
            for item in changelog:
                self.changelog_text.insert(tk.END, f"• {item}\n")
            self.changelog_text.config(state=tk.DISABLED)
        else:
            self.update_status.config(text="✓ У вас актуальная версия", foreground="blue")
            self.update_btn.config(state=tk.DISABLED)

    def compare_versions(self, v1, v2):
        """Сравнивает версии вида X.X.X.X."""
        v1_parts = [int(x) for x in v1.split('.')]
        v2_parts = [int(x) for x in v2.split('.')]
        
        for i in range(max(len(v1_parts), len(v2_parts))):
            p1 = v1_parts[i] if i < len(v1_parts) else 0
            p2 = v2_parts[i] if i < len(v2_parts) else 0
            if p1 > p2:
                return 1
            elif p1 < p2:
                return -1
        return 0

    def download_update(self):
        if os.name != "nt":
            self.update_status.config(text="Загрузка обновления…")
            def update():
                try:
                    url = "https://raw.githubusercontent.com/skytech-alt/SkyOS_source/main/SkyOS.py"
                    with urllib.request.urlopen(url, timeout=15) as response:
                        source = response.read(2 * 1024 * 1024 + 1)
                    if len(source) > 2 * 1024 * 1024 or b"class SkyOS:" not in source:
                        raise ValueError("Неверный файл обновления.")
                    compile(source, "SkyOS.py", "exec")
                    self.post_ui(self.apply_linux_update, source)
                except Exception as error:
                    self.post_ui(self.update_status.config, {"text": f"Ошибка обновления: {error}"})
            threading.Thread(target=update, daemon=True).start()
            return
        """Скачивает обновление с Google Drive."""
        if not hasattr(self, 'download_url') or not self.download_url:
            messagebox.showerror("Ошибка", "Ссылка для скачивания не найдена")
            return
        
        result = messagebox.askyesno(
            "Обновление",
            f"Доступна новая версия {self.latest_version_label.cget('text')}.\n\n"
            f"Размер файла: {self.latest_file_size}\n\n"
            "Скачать и установить?"
        )
        
        if not result:
            return
        
        self.update_status.config(text="Подготовка к скачиванию...")
        self.update_progress['value'] = 0
        self.update_progress['maximum'] = 100
        
        def download():
            try:
                import urllib.request
                import tempfile
                import subprocess
                import os
                
                temp_dir = tempfile.gettempdir()
                exe_path = os.path.join(temp_dir, "SkyOS_Update.exe")
                
                def progress_callback(block_num, block_size, total_size):
                    if total_size > 0:
                        percent = min(100, int(block_num * block_size * 100 / total_size))
                        self.post_ui(lambda: self.update_progress.configure(value=percent))
                        self.post_ui(lambda: self.update_status.config(
                            text=f"Скачивание: {percent}%"))
                
                req = urllib.request.Request(
                    self.download_url,
                    headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
                )
                
                with urllib.request.urlopen(req) as response:
                    total_size = int(response.headers.get('Content-Length', 0))
                    downloaded = 0
                    
                    with open(exe_path, 'wb') as out_file:
                        while True:
                            chunk = response.read(8192)
                            if not chunk:
                                break
                            out_file.write(chunk)
                            downloaded += len(chunk)
                            if total_size > 0:
                                percent = int(downloaded * 100 / total_size)
                                self.post_ui(lambda p=percent: self.update_progress.configure(value=p))
                                self.post_ui(lambda p=percent: self.update_status.config(
                                    text=f"Скачивание: {p}%"))
                
                self.post_ui(lambda: self.update_status.config(text="Запуск установщика..."))
                subprocess.Popen([exe_path])
                self.post_ui(self.parent.shutdown)
                
            except Exception as e:
                self.post_ui(messagebox.showerror, "Ошибка", f"Не удалось скачать обновление:\n{e}")
                self.post_ui(lambda: self.update_status.config(text="Ошибка скачивания"))
                self.post_ui(self.update_progress.stop)
        
        threading.Thread(target=download, daemon=True).start()

    def apply_linux_update(self, source):
        path = Path(__file__).resolve()
        if not messagebox.askyesno("Обновление", "Установить официальную версию SkyOS? "
                                   "Локальные изменения могут быть заменены.", parent=self.win):
            self.update_status.config(text="Обновление отменено")
            return
        try:
            backup = path.with_suffix(".py.bak")
            shutil.copy2(path, backup)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
                output.write(source)
            temp = Path(output.name)
            temp.chmod(path.stat().st_mode & 0o777)
            temp.replace(path)
        except OSError as error:
            messagebox.showerror("Обновление", str(error))
            return
        self.parent.restart()

    def color_calibration(self):

        if os.name == "nt":
            subprocess.Popen(["dccw"])
        else:
            messagebox.showinfo("Калибровка", "Калибровка цвета через dccw доступна только в Windows.")

# ==================== О программе ====================
class AboutApp(AppWindow):
    def __init__(self, parent):
        super().__init__(parent, "О программе", 400, 300)
        txt = f"{parent.APP_NAME} {parent.VERSION}\n\nРазработчик: {parent.DEVELOPER}\n\nЛучшая ОС на Python!\n\n© 2026 SkyTechnology"
        lbl = tk.Label(self.body, text=txt, bg=self.bg, fg=self.fg, font=("Arial", 14), justify=tk.CENTER)
        lbl.pack(expand=True)


# ==================== Запуск ====================
if __name__ == "__main__":
    if os.name != "nt":
        import fcntl
        _lock_fp = open(log_dir / "skyos.lock", "a")
        try:
            fcntl.flock(_lock_fp, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if "--restarted" not in sys.argv:
                sys.exit(0)
            fcntl.flock(_lock_fp, fcntl.LOCK_EX)
    if os.name != 'nt':
        multiprocessing.set_start_method('spawn', force=True)
    multiprocessing.freeze_support()  # обязательно для PyInstaller
    SkyOS()
