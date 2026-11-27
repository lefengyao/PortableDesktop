"""深色主题的客观判定：不靠肉眼，直接量窗口像素。

为什么不用"看一眼截图"：深色主题最容易出的问题就是"某块还是白的"或
"文字没跟着变亮"，肉眼看缩略图看不出来，量化最快。

判定：
  1. 深色实例：窗口内平均亮度 < 80（明亮背景占大头的话这里会飙到 150+）
  2. 深色实例：仍有足够多的高亮像素（文字与图标真的画出来了，不是一块黑板）
  3. 浅色实例：平均亮度 > 150，且与深色相差 > 80（证明第 1 条不是恒真）
  4. 两张截图留档

数据用临时目录里的 24 个条目（从真实 items.json 只读复制），不碰真实数据。

用法：python dark-probe.py [--shot 目录]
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
from ctypes import wintypes

from PIL import Image

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
u = ctypes.windll.user32
g = ctypes.windll.gdi32

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.join(HERE, "..", "PortableDesktop.Cubit", "bin", "Debug", "net9.0-windows",
                   "PortableDesktop.Cubit.exe")
LOG = os.path.join(os.path.dirname(EXE), "cubit-port.log")
REAL_DATA = os.path.join(os.environ["LOCALAPPDATA"], "PortableDesktop")
TITLE = "便携桌面 · Cubit 实践"

failures = []


def check(name, condition, detail=""):
    print(("PASS " if condition else "FAIL ") + name + ("" if not detail else "  " + detail))
    if not condition:
        failures.append(name)


def make_data_dir():
    data = tempfile.mkdtemp(prefix="cubit-dark-")
    with open(os.path.join(REAL_DATA, "items.json"), encoding="utf-8") as handle:
        items = json.load(handle)[:24]
    settings = {
        "MainWindowLeft": 120, "MainWindowTop": 80,
        "MainWindowWidth": 780, "MainWindowHeight": 660,
        "Theme": "Light", "ZonesEnabled": False,
    }
    for name, payload in (("items.json", items), ("zones.json", []), ("settings.json", settings)):
        with open(os.path.join(data, name), "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
    return data


# ---------- 窗口 ----------

u.GetForegroundWindow.restype = wintypes.HWND
u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
u.GetWindowThreadProcessId.restype = wintypes.DWORD
u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
u.SetForegroundWindow.argtypes = [wintypes.HWND]
u.BringWindowToTop.argtypes = [wintypes.HWND]
u.IsIconic.argtypes = [wintypes.HWND]
u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
u.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
u.GetDC.argtypes = [wintypes.HWND]
u.GetDC.restype = wintypes.HDC
u.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]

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


def focus(hwnd):
    if u.GetForegroundWindow() == hwnd:
        return
    foreground = u.GetForegroundWindow()
    fg_thread = u.GetWindowThreadProcessId(foreground, None)
    our_thread = u.GetWindowThreadProcessId(hwnd, None)
    u.AttachThreadInput(fg_thread, our_thread, True)
    u.SetForegroundWindow(hwnd)
    u.BringWindowToTop(hwnd)
    u.AttachThreadInput(fg_thread, our_thread, False)
    time.sleep(0.3)


def capture(hwnd):
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)
        time.sleep(0.6)
    point = wintypes.POINT(0, 0)
    u.ClientToScreen(hwnd, ctypes.byref(point))
    rect = wintypes.RECT()
    u.GetClientRect(hwnd, ctypes.byref(rect))
    w, h = rect.right, rect.bottom
    screen = u.GetDC(None)
    mdc = g.CreateCompatibleDC(screen)
    bmp = g.CreateCompatibleBitmap(screen, w, h)
    g.SelectObject(mdc, bmp)
    g.BitBlt(mdc, 0, 0, w, h, screen, point.x, point.y, 0x00CC0020)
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


def luminance(img):
    """平均亮度 + 高亮像素占比。用整数灰度近似（Rec.601），只做相对判断。"""
    pixels = img.convert("L").load()
    total = 0
    bright = 0
    for y in range(img.height):
        for x in range(img.width):
            value = pixels[x, y]
            total += value
            if value >= 190:
                bright += 1
    count = img.width * img.height
    return total / count, bright / count


def read_log():
    try:
        with open(LOG, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except FileNotFoundError:
        return ""


def wait_pattern(pattern, timeout=25):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if re.search(pattern, read_log()):
            return True
        time.sleep(0.2)
    return False


def launch(data, theme, state_path):
    env = dict(os.environ)
    env["PORTABLE_DESKTOP_CUBIT_STATE"] = state_path
    return subprocess.Popen(
        [EXE, f"--theme={theme}", "--no-launch", "--topmost", "--data-dir", data],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)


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


def shoot(theme, data, state_path, shot_dir, name):
    if os.path.exists(LOG):
        os.remove(LOG)
    process = launch(data, theme, state_path)
    try:
        if not wait_pattern(r"\[hit\] theme="):
            check(f"{theme} 实例画出工具栏", False, "没等到 [hit]")
            return None
        hwnd = find_window()
        if hwnd is None:
            check(f"{theme} 实例找到窗口", False)
            return None
        focus(hwnd)
        time.sleep(0.8)
        img = capture(hwnd)
        if shot_dir:
            img.save(os.path.join(shot_dir, name))
        mean, bright_ratio = luminance(img)
        print(f"[{theme}] 平均亮度 {mean:.1f}，高亮像素 {bright_ratio * 100:.1f}%")
        return mean, bright_ratio
    finally:
        stop(process)


def main():
    shot_dir = None
    if "--shot" in sys.argv:
        shot_dir = sys.argv[sys.argv.index("--shot") + 1]
        os.makedirs(shot_dir, exist_ok=True)

    if not os.path.exists(EXE):
        print(f"FAIL exe-missing {EXE}")
        return 1
    if find_window(timeout=0.5):
        print("FAIL 已有实例在跑，先关掉再测")
        return 1

    data = make_data_dir()
    work = tempfile.mkdtemp(prefix="cubit-dark-state-")
    state_path = os.path.join(work, "state.json")
    print(f"[probe] 临时数据 {data}")

    try:
        # --all 时顺手把五套主题都抓一遍（同一份数据，对比图才不会被条目数干扰）
        themes = ["Light", "Dark", "Pink", "Acrylic", "Green"] if "--all" in sys.argv else ["Dark", "Light"]
        shots = {}
        for theme in themes:
            shots[theme] = shoot(theme, data, state_path, shot_dir,
                                 f"cubit-theme-{theme.lower()}.png")
        if any(value is None for value in shots.values()):
            return 1

        dark = shots["Dark"]
        light = shots["Light"]

        check("深色主题确实是深底", dark[0] < 80, f"平均亮度 {dark[0]:.1f} < 80")
        # 文字是细笔画、带抗锯齿，高亮像素本来就很少；实测约 0.4%，留一倍余量
        check("深色主题仍然画出了文字/图标", dark[1] > 0.002, f"高亮像素 {dark[1] * 100:.1f}% > 0.2%")
        check("浅色主题确实是亮底", light[0] > 150, f"平均亮度 {light[0]:.1f} > 150")
        check("两者差异足够大（判定不是恒真）",
              light[0] - dark[0] > 80, f"差 {light[0] - dark[0]:.1f}")

        print(f"\n[probe] 结论：{'全部通过' if not failures else str(len(failures)) + ' 项失败'}")
        return 1 if failures else 0
    finally:
        shutil.rmtree(data, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
