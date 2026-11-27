"""状态落盘探针：切主题 / 切视图 → 写进本版 state.json → 重启后原样回来。

三条要证的事：
  1. 界面上切主题、切视图，真的写进了本版状态文件（不是只改内存）；
  2. 重启后主题与视图从本版状态恢复，而不是被旧版 settings.json 拉回去；
  3. 旧版数据目录一个字节都没被改（settings.json 前后哈希相同），
     而且没设环境变量时不会凭空在 %LOCALAPPDATA% 下建目录。

不碰真实数据：临时目录里造 settings.json + 空 items.json，用
`--data-dir` 指过去；状态文件用环境变量 PORTABLE_DESKTOP_CUBIT_STATE 挪到临时目录。

用法：python state-probe.py [--shot 目录]
退出码：0 全过；1 有断言失败。
"""

import ctypes
import hashlib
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
REAL_STATE_DIR = os.path.join(os.environ["LOCALAPPDATA"], "PortableDesktop.Cubit")

TITLE = "便携桌面 · Cubit 实践"
PINK = (0xEC, 0x48, 0x99)
TOLERANCE = 14

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

failures = []


def check(name, condition, detail=""):
    print(("PASS " if condition else "FAIL ") + name + ("" if not detail else "  " + detail))
    if not condition:
        failures.append(name)


# ---------- 临时数据 ----------

def make_data_dir():
    data = tempfile.mkdtemp(prefix="cubit-state-")
    # 条目留空：这条探针只测工具栏，卡片渲染另有探针覆盖
    payloads = {
        "items.json": [],
        "zones.json": [],
        "settings.json": {
            "MainWindowLeft": 80, "MainWindowTop": 80,
            "MainWindowWidth": 620, "MainWindowHeight": 620,
            "Theme": "Light", "ZonesEnabled": False,
        },
    }
    for name, payload in payloads.items():
        with open(os.path.join(data, name), "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
    return data


def sha256(path):
    if not os.path.exists(path):
        return None
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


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
        return
    foreground = u.GetForegroundWindow()
    fg_thread = u.GetWindowThreadProcessId(foreground, None)
    our_thread = u.GetWindowThreadProcessId(hwnd, None)
    u.AttachThreadInput(fg_thread, our_thread, True)
    u.SetForegroundWindow(hwnd)
    u.BringWindowToTop(hwnd)
    u.AttachThreadInput(fg_thread, our_thread, False)
    time.sleep(0.3)


def click(x, y):
    u.SetCursorPos(int(x), int(y))
    time.sleep(0.15)
    u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.05)
    u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.5)


def capture(hwnd):
    u.IsIconic.argtypes = [wintypes.HWND]
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)
        time.sleep(0.6)
    rect = wintypes.RECT()
    u.GetClientRect(hwnd, ctypes.byref(rect))
    ox, oy = client_origin(hwnd)
    w, h = rect.right, rect.bottom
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


def find_color_rows(img, color, min_y=0):
    """把同色的点按 y 聚成行，返回各行中心（客户端像素）。"""
    pixels = img.load()
    rows = {}
    for y in range(min_y, img.height):
        for x in range(img.width):
            r, gr, b = pixels[x, y]
            if abs(r - color[0]) <= TOLERANCE and abs(gr - color[1]) <= TOLERANCE and abs(b - color[2]) <= TOLERANCE:
                rows.setdefault(y, []).append(x)

    centers = []
    for y in sorted(rows):
        xs = rows[y]
        if centers and y - centers[-1][1] <= 3:
            cx, cy, cw = centers[-1]
            centers[-1] = ((cx * cw + sum(xs) // len(xs)) // (cw + 1), y, cw + 1)
        else:
            centers.append((sum(xs) // len(xs), y, 1))
    return [(x, y) for x, y, _ in centers]


# ---------- 日志 ----------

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
    # --no-follow-system：这条探针只测"状态文件优先级"，系统深浅色不该掺进来，
    # 否则本机切到深色时第三轮的"回落到旧版 Light"会被跟随系统改写成 Dark
    args = [EXE, "--no-launch", "--topmost", "--no-follow-system", "--data-dir", data] + (extra or [])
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


def hit_coordinates():
    text = read_log()
    match = re.search(r"\[hit\] theme=(\d+),(\d+) add=(\d+),(\d+) zones=(\d+),(\d+)", text)
    if not match:
        return None
    return {
        "theme": (int(match.group(1)), int(match.group(2))),
        "zones": (int(match.group(5)), int(match.group(6))),
    }


def read_state(state_path):
    try:
        with open(state_path, encoding="utf-8") as handle:
            return json.load(handle)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def main():
    shot_dir = None
    if "--shot" in sys.argv:
        shot_dir = sys.argv[sys.argv.index("--shot") + 1]
        os.makedirs(shot_dir, exist_ok=True)

    if not os.path.exists(EXE):
        print(f"FAIL exe-missing {EXE}")
        return 1

    settings_path = os.path.join(REAL_DATA, "settings.json")
    before_settings = sha256(settings_path)
    state_dir_existed = os.path.isdir(REAL_STATE_DIR)

    # 已经有实例在跑就停手：否则点的是别人的窗口，断言全乱（也不去杀用户正在用的窗口）
    stale = find_window(timeout=0.5)
    if stale:
        print("FAIL 已有「便携桌面 · Cubit 实践」实例在跑，先关掉再测")
        return 1

    data = make_data_dir()
    work = tempfile.mkdtemp(prefix="cubit-state-out-")
    state_path = os.path.join(work, "state.json")
    print(f"[probe] 临时数据 {data}")
    print(f"[probe] 临时状态 {state_path}")

    if os.path.exists(LOG):
        os.remove(LOG)

    first = second = third = None
    try:
        # ---- 第一轮：点主题按钮 → 选「粉色」→ 点视图按钮 ----
        first = launch(data, state_path)
        if not wait_log(r"\[hit\] theme="):
            check("第一轮启动并画出工具栏", False, "没等到 [hit]")
            return 1
        check("第一轮启动并画出工具栏", True)

        hwnd = find_window()
        check("找到窗口", hwnd is not None)
        if hwnd is None:
            return 1
        ox, oy = client_origin(hwnd)
        focus(hwnd)

        hits = hit_coordinates()
        check("读到按钮坐标", hits is not None, str(hits))

        # 打开主题选单
        click(ox + hits["theme"][0], oy + hits["theme"][1])
        popup = capture(hwnd)
        if shot_dir:
            popup.save(os.path.join(shot_dir, "state-popup.png"))

        # 选单每行右侧画的是该主题的强调色：找到粉色那一行，点它左侧的文字区
        rows = find_color_rows(popup, PINK, min_y=hits["theme"][1] + 8)
        check("在弹层里找到粉色行", bool(rows), f"{len(rows)} 处粉色")
        if not rows:
            return 1
        dot_x, dot_y = rows[0]
        click(ox + max(dot_x - 60, 40), oy + dot_y)
        check("日志确认主题已切换", wait_log(r"\[theme\] id=Pink .*switched=ui", timeout=5))
        check("日志确认状态已写盘", wait_log(r"\[state\] saved theme=Pink", timeout=5))

        saved = read_state(state_path)
        check("state.json 里 Theme=Pink",
              saved is not None and saved.get("Theme") == "Pink", str(saved))

        # 点视图按钮切到分区
        click(ox + hits["zones"][0], oy + hits["zones"][1])
        check("日志确认切到分区视图", wait_log(r"\[zones\] mode=zones", timeout=5))
        check("日志确认视图已写盘", wait_log(r"\[state\] saved zones=True", timeout=5))
        saved = read_state(state_path)
        check("state.json 里 ZoneMode=true 且 Theme 仍是 Pink",
              saved is not None and saved.get("ZoneMode") is True and saved.get("Theme") == "Pink",
              str(saved))

        if shot_dir:
            capture(hwnd).save(os.path.join(shot_dir, "state-after-switch.png"))

        stop(first)
        first = None

        # ---- 第二轮：同一份状态文件重启，应恢复粉色 + 分区 ----
        if os.path.exists(LOG):
            os.remove(LOG)
        second = launch(data, state_path)
        check("第二轮恢复主题（来源本版 state.json）",
              wait_log(r"主题来源 本版 state\.json：Pink", timeout=25))
        check("第二轮恢复视图（来源本版 state.json）",
              wait_log(r"视图 分区（来源 本版 state\.json）", timeout=25))
        check("第二轮实际加载 Pink 调色板", wait_log(r"\[theme\] id=Pink", timeout=10))
        time.sleep(0.5)
        hwnd2 = find_window()
        if shot_dir and hwnd2:
            focus(hwnd2)
            time.sleep(0.4)
            capture(hwnd2).save(os.path.join(shot_dir, "state-restarted.png"))
        stop(second)
        second = None

        # ---- 第三轮：--no-state 应当无视状态文件，回到旧版设置 ----
        if os.path.exists(LOG):
            os.remove(LOG)
        third = launch(data, state_path, ["--no-state"])
        check("--no-state 回到旧版设置的主题",
              wait_log(r"主题来源 旧版 settings\.json：Light", timeout=25))
        check("--no-state 回到旧版设置的视图",
              wait_log(r"视图 经典网格（来源 旧版 settings\.ZonesEnabled）", timeout=25))
        stop(third)
        third = None

        # ---- 旧版数据与真实环境未被动过 ----
        check("旧版 settings.json 未被改动", sha256(settings_path) == before_settings)
        if not state_dir_existed:
            check("没有在真实 LOCALAPPDATA 下建本版状态目录",
                  not os.path.isdir(REAL_STATE_DIR), REAL_STATE_DIR)
        else:
            print("SKIP 真实 LOCALAPPDATA 下已有本版状态目录（之前手动跑过），不判定")

        print(f"\n[probe] 结论：{'全部通过' if not failures else str(len(failures)) + ' 项失败'}")
        return 1 if failures else 0
    finally:
        stop(first)
        stop(second)
        stop(third)
        shutil.rmtree(data, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
