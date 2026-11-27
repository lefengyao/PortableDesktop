"""跟随系统深色探针：验证「谁都没手动选过时跟系统走，手动选过就听用户的」。

本机当前是深色还是浅色不可控（也不该为了测一次就去改系统设置），
所以程序接受 `--system-dark=true|false` 把"系统判定"固定成指定值；
只有最后一项才不传，用来核对"真读注册表"这条路和本机实际设置一致。

用例：
  1 深 + 无 state + 旧版默认 Light   → Dark，来源「跟随系统（深色）」
  2 浅 + 无 state                    → Light，来源「跟随系统（浅色）」
  3 深 + state=Pink                  → Pink，来源「本版 state.json」，跟随未生效
  4 深 + 旧版 Theme=Green            → Green，来源「旧版 settings.json」
  5 深 + --no-follow-system          → Light，来源「旧版 settings.json」
  6 深 + --theme=Acrylic             → Acrylic，来源「--theme」
  7 不传 --system-dark               → 日志里的系统主题与本机注册表一致
  8 真鼠标点弹层「跟随系统」行       → 清掉记住的主题 → 重启仍在跟随

不碰真实数据：临时 data 目录 + 临时 state 文件（PORTABLE_DESKTOP_CUBIT_STATE）。
用法：python system-theme-probe.py [--shot 目录]
退出码：0 全过；1 有断言失败。
"""

import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import winreg
from ctypes import wintypes

from PIL import Image

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
u = ctypes.windll.user32
g = ctypes.windll.gdi32

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.join(HERE, "..", "PortableDesktop.Cubit", "bin", "Debug", "net9.0-windows",
                   "PortableDesktop.Cubit.exe")
LOG = os.path.join(os.path.dirname(EXE), "cubit-port.log")
TITLE = "便携桌面 · Cubit 实践"

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

failures = []


def check(name, condition, detail=""):
    print(("PASS " if condition else "FAIL ") + name + ("" if not detail else "  " + detail))
    if not condition:
        failures.append(name)


# ---------- 临时数据 ----------

def make_data(theme):
    data = tempfile.mkdtemp(prefix="cubit-sys-")
    payloads = {
        "items.json": [],
        "zones.json": [],
        "settings.json": {
            "MainWindowLeft": 80, "MainWindowTop": 80,
            "MainWindowWidth": 620, "MainWindowHeight": 620,
            "Theme": theme, "ZonesEnabled": False,
        },
    }
    for name, payload in payloads.items():
        with open(os.path.join(data, name), "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
    return data


def read_state(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def write_state(path, payload):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)


# ---------- 窗口与鼠标 ----------

u.GetForegroundWindow.restype = wintypes.HWND
u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
u.GetWindowThreadProcessId.restype = wintypes.DWORD
u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
u.SetForegroundWindow.argtypes = [wintypes.HWND]
u.BringWindowToTop.argtypes = [wintypes.HWND]
u.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
u.mouse_event.argtypes = [wintypes.DWORD, ctypes.c_int, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p]
u.IsIconic.argtypes = [wintypes.HWND]
u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
u.GetDC.argtypes = [wintypes.HWND]
u.GetDC.restype = wintypes.HDC
u.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
u.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]

g.CreateCompatibleDC.argtypes = [wintypes.HDC]
g.CreateCompatibleDC.restype = wintypes.HDC
g.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
g.CreateCompatibleBitmap.restype = wintypes.HBITMAP
g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
g.SelectObject.restype = wintypes.HGDIOBJ
g.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                     wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
g.BitBlt.restype = wintypes.BOOL
g.DeleteObject.argtypes = [wintypes.HGDIOBJ]
g.DeleteDC.argtypes = [wintypes.HDC]
g.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, ctypes.c_uint32, ctypes.c_uint32,
                        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
g.GetDIBits.restype = ctypes.c_int


class BMI(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32), ("biHeight", ctypes.c_int32),
        ("biPlanes", ctypes.c_uint16), ("biBitCount", ctypes.c_uint16),
        ("biCompression", ctypes.c_uint32), ("biSizeImage", ctypes.c_uint32),
        ("biXPelsPerMeter", ctypes.c_int32), ("biYPelsPerMeter", ctypes.c_int32),
        ("biClrUsed", ctypes.c_uint32), ("biClrImportant", ctypes.c_uint32),
    ]


def find_window(timeout=20):
    buf = ctypes.create_unicode_buffer(256)
    found = []

    def callback(hwnd, _):
        u.GetWindowTextW(hwnd, buf, 256)
        if buf.value == TITLE and u.IsWindowVisible(hwnd):
            found.append(hwnd)
            return False
        return True

    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    deadline = time.time() + timeout
    while time.time() < deadline:
        found.clear()
        u.EnumWindows(proto(callback), 0)
        if found:
            return found[0]
        time.sleep(0.2)
    return None


def client_origin(hwnd):
    point = wintypes.POINT(0, 0)
    u.ClientToScreen(hwnd, ctypes.byref(point))
    return point.x, point.y


def focus(hwnd):
    if u.GetForegroundWindow() == hwnd:
        return True
    foreground = u.GetForegroundWindow()
    fg_thread = u.GetWindowThreadProcessId(foreground, None)
    our_thread = u.GetWindowThreadProcessId(hwnd, None)
    u.AttachThreadInput(fg_thread, our_thread, True)
    u.SetForegroundWindow(hwnd)
    u.BringWindowToTop(hwnd)
    u.AttachThreadInput(fg_thread, our_thread, False)
    time.sleep(0.3)
    return u.GetForegroundWindow() == hwnd


def click(x, y):
    u.SetCursorPos(int(x), int(y))
    time.sleep(0.15)
    u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.05)
    u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.5)


def capture(hwnd):
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)
        time.sleep(0.6)
    rect = wintypes.RECT()
    u.GetClientRect(hwnd, ctypes.byref(rect))
    ox, oy = client_origin(hwnd)
    w, h = rect.right, rect.bottom
    if w <= 0 or h <= 0:
        return None
    screen = u.GetDC(None)
    mdc = g.CreateCompatibleDC(screen)
    bmp = g.CreateCompatibleBitmap(screen, w, h)
    g.SelectObject(mdc, bmp)
    g.BitBlt(mdc, 0, 0, w, h, screen, ox, oy, 0x00CC0020)
    bmi = BMI()
    bmi.biSize = ctypes.sizeof(BMI)
    bmi.biWidth = w
    bmi.biHeight = -h
    bmi.biPlanes = 1
    bmi.biBitCount = 32
    buf = ctypes.create_string_buffer(w * h * 4)
    g.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
    img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
    g.DeleteObject(bmp)
    g.DeleteDC(mdc)
    u.ReleaseDC(None, screen)
    return img


# ---------- 日志与进程 ----------

def read_log():
    try:
        with open(LOG, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except FileNotFoundError:
        return ""


def wait_log(pattern, timeout=25):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if re.search(pattern, read_log()):
            return True
        time.sleep(0.2)
    return False


def launch(data, state_path, extra=None):
    env = dict(os.environ)
    if state_path:
        env["PORTABLE_DESKTOP_CUBIT_STATE"] = state_path
    else:
        env.pop("PORTABLE_DESKTOP_CUBIT_STATE", None)
    args = [EXE, "--no-launch", "--topmost", "--data-dir", data] + (extra or [])
    return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)


def stop(process):
    if process is None:
        return
    process.terminate()
    try:
        process.wait(timeout=6)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=6)
    time.sleep(1.0)


def case(name, data, state_path, extra, expect_source, expect_theme):
    """起一次、读一行日志、停掉。只看启动时那一行判定，不涉及鼠标。"""
    if os.path.exists(LOG):
        os.remove(LOG)
    process = launch(data, state_path, extra)
    try:
        ok = wait_log(r"主题来源 " + expect_source, timeout=25)
        detail = ""
        if not ok:
            match = re.search(r"主题来源 [^\n]*", read_log())
            detail = match.group(0) if match else "(日志里没有主题来源行)"
        check(name, ok, detail)
        check(f"  └ 用的是 {expect_theme}", wait_log(r"\[theme\] id=" + expect_theme + r" ", timeout=10))
    finally:
        stop(process)


def registry_dark():
    try:
        with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            light, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return light == 0
    except OSError:
        return None


def main():
    shot_dir = None
    if "--shot" in sys.argv:
        shot_dir = sys.argv[sys.argv.index("--shot") + 1]
        os.makedirs(shot_dir, exist_ok=True)

    if not os.path.exists(EXE):
        print(f"FAIL exe-missing {EXE}")
        return 1

    stale = find_window(timeout=0.5)
    if stale:
        print("FAIL 已有「便携桌面 · Cubit 实践」实例在跑，先关掉再测")
        return 1

    work = tempfile.mkdtemp(prefix="cubit-sys-out-")
    state_path = os.path.join(work, "state.json")
    light_data = make_data("Light")
    green_data = make_data("Green")
    print(f"[probe] 临时状态 {state_path}")

    try:
        # 1) 深色 + 谁都没选过 → 跟系统
        case("深色 + 未选过 → 跟随系统用深色", light_data, state_path,
             ["--system-dark=true"], r"跟随系统（深色）：Dark", "Dark")

        # 2) 浅色 + 谁都没选过 → 跟系统
        case("浅色 + 未选过 → 跟随系统用浅色", light_data, state_path,
             ["--system-dark=false"], r"跟随系统（浅色）：Light", "Light")

        # 3) 本版手动选过 → 压过系统深色
        write_state(state_path, {"Theme": "Pink", "ZoneMode": None})
        case("state=Pink + 系统深色 → 听用户的", light_data, state_path,
             ["--system-dark=true"], r"本版 state\.json：Pink", "Pink")

        # 4) 旧版选过 → 也压过系统深色（正式版设了护眼绿，实验版不该擅自变深色）
        #    先清掉上一条用例留下的 state，否则测到的是"本版优先"而不是"旧版优先"
        os.remove(state_path)
        case("旧版 Green + 系统深色 → 听旧版的", green_data, state_path,
             ["--system-dark=true"], r"旧版 settings\.json：Green", "Green")

        # 5) 关掉跟随 → 回落到旧版默认
        if os.path.exists(state_path):
            os.remove(state_path)
        case("--no-follow-system 关掉跟随", light_data, state_path,
             ["--system-dark=true", "--no-follow-system"], r"旧版 settings\.json：Light", "Light")

        # 6) --theme 也是手动选，不跟系统
        case("--theme 优先于跟随系统", light_data, state_path,
             ["--system-dark=true", "--theme=Acrylic"], r"--theme：Acrylic", "Acrylic")

        # 7) 不固定输入时，读的确实是本机注册表
        expected_dark = registry_dark()
        if expected_dark is None:
            print("SKIP 读不到注册表，跳过'真读注册表'这一项")
        else:
            if os.path.exists(LOG):
                os.remove(LOG)
            process = launch(light_data, state_path, [])
            try:
                word = "深色" if expected_dark else "浅色"
                ok = wait_log(r"系统主题 " + word + r"（来源 注册表", timeout=25)
                check(f"未固定输入时读注册表（本机={word}）", ok)
            finally:
                stop(process)

    finally:
        for path in (light_data, green_data):
            shutil.rmtree(path, ignore_errors=True)

    # 8) 界面上的"跟随系统"入口：手动选过之后还能回到自动
    ui_data = make_data("Light")
    if os.path.exists(LOG):
        os.remove(LOG)
    write_state(state_path, {"Theme": "Pink", "ZoneMode": False})
    process = launch(ui_data, state_path, ["--system-dark=true"])
    try:
        if not wait_log(r"\[hit\] theme=", timeout=25):
            check("点弹层里的「跟随系统」", False, "没等到 [hit]")
        else:
            hwnd = find_window()
            check("找到窗口", hwnd is not None)
            if hwnd:
                ox, oy = client_origin(hwnd)
                check("窗口在前台", focus(hwnd))
                time.sleep(0.8)

                match = re.search(r"\[hit\] theme=(\d+),(\d+)", read_log())
                click(ox + int(match.group(1)), oy + int(match.group(2)))
                if shot_dir:
                    image = capture(hwnd)
                    if image:
                        image.save(os.path.join(shot_dir, "system-theme-popup.png"))

                follow = wait_log(r"\[hit-follow\] center=", timeout=6)
                check("弹层里定位到「跟随系统」行", follow)
                if follow:
                    # 必须取**最后一条**：弹层第一帧还在用上一帧的 DisplaySize 定位，
                    # 会被放到窗口外（实测 1317 vs 真实的 1077），第二帧才修正 —-
                    # 读第一条就会点到弹层外，把弹层关掉、什么都不发生。
                    centers = re.findall(r"\[hit-follow\] center=(\d+),(\d+)", read_log())
                    fx, fy = (int(centers[-1][0]), int(centers[-1][1]))
                    click(ox + fx, oy + fy)
                    if not wait_log(r"\[theme\] follow=system", timeout=4):
                        # 位置又动过一次（弹层被窗口边界夹取），按最新一条再点
                        centers = re.findall(r"\[hit-follow\] center=(\d+),(\d+)", read_log())
                        fx, fy = (int(centers[-1][0]), int(centers[-1][1]))
                        click(ox + fx, oy + fy)
                    check("日志确认切到跟随系统",
                          wait_log(r"\[theme\] follow=system dark=True id=Dark", timeout=6))
                    saved = read_state(state_path)
                    check("state.json 里 Theme 被清空",
                          saved is not None and saved.get("Theme") is None, str(saved))
                    if shot_dir:
                        image = capture(hwnd)
                        if image:
                            image.save(os.path.join(shot_dir, "system-theme-followed.png"))
    finally:
        stop(process)
        shutil.rmtree(ui_data, ignore_errors=True)

    # 9) 重启：记忆被清掉，仍然跟系统走
    restart_data = make_data("Light")
    if os.path.exists(LOG):
        os.remove(LOG)
    restarted = launch(restart_data, state_path, ["--system-dark=true"])
    try:
        check("重启仍在跟随系统",
              wait_log(r"主题来源 跟随系统（深色）：Dark", timeout=25))
        saved = read_state(state_path)
        check("重启没有把 Theme 写回去",
              saved is not None and saved.get("Theme") is None, str(saved))
    finally:
        stop(restarted)
        shutil.rmtree(restart_data, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)

    print(f"\n[probe] 结论：{'全部通过' if not failures else str(len(failures)) + ' 项失败'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
