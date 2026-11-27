"""真鼠标验证主题切换：点主题按钮 → 弹层里点「浅色」→ 看日志和截图是否真的变了。

自己起进程、自己收尾，不需要手动前置：临时数据目录 + 临时状态文件，
并固定 `--theme=Pink` 作为起点。为什么要固定：点在"当前主题"那一行是**无操作**的，
不固定起点的话，本机是浅色时点第一行什么都不会发生，看起来像功能坏了。

判定依据：
  - 程序日志出现 `[theme] id=Light ... switched=ui`（说明点击真的走进了 Selectable）
  - theme-popup.png 里能看到选单、theme-after.png 里窗口配色变了

为什么要找色块而不是按坐标算：弹层位置取决于鼠标落点，行高取决于字号，
硬编码坐标一换 DPI 就全错。选单每行右侧画的是该主题的强调色，
在截图里找那个颜色就能拿到行的实际位置。

用法：python theme-probe.py
退出码：0 通过；1/2/3 失败（分别是启动、弹层、切换）。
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

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.join(HERE, "..", "PortableDesktop.Cubit", "bin", "Debug", "net9.0-windows",
                   "PortableDesktop.Cubit.exe")
LOG = os.path.join(os.path.dirname(EXE), "cubit-port.log")
TITLE = "便携桌面 · Cubit 实践"

# 浅色主题的 AccentBrush #6C5CE7 —— 弹层第一行右侧的色点，也是主题按钮左上角那个点
TARGET = (0x6C, 0x5C, 0xE7)
TOLERANCE = 16

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
u = ctypes.windll.user32
g = ctypes.windll.gdi32

u.GetForegroundWindow.restype = wintypes.HWND
u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
u.GetWindowThreadProcessId.restype = wintypes.DWORD
u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
u.SetForegroundWindow.argtypes = [wintypes.HWND]
u.BringWindowToTop.argtypes = [wintypes.HWND]
u.SetWindowPos.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                           ctypes.c_int, ctypes.c_int, ctypes.c_uint]
u.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
u.mouse_event.argtypes = [wintypes.DWORD, ctypes.c_int, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p]
u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
u.IsIconic.argtypes = [wintypes.HWND]
u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]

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
u.GetDC.argtypes = [wintypes.HWND]
u.GetDC.restype = wintypes.HDC
u.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]


class BMI(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32), ("biHeight", ctypes.c_int32),
        ("biPlanes", ctypes.c_uint16), ("biBitCount", ctypes.c_uint16),
        ("biCompression", ctypes.c_uint32), ("biSizeImage", ctypes.c_uint32),
        ("biXPelsPerMeter", ctypes.c_int32), ("biYPelsPerMeter", ctypes.c_int32),
        ("biClrUsed", ctypes.c_uint32), ("biClrImportant", ctypes.c_uint32),
    ]


g.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, ctypes.c_uint32, ctypes.c_uint32,
                        ctypes.c_void_p, ctypes.POINTER(BMI), ctypes.c_uint32]
g.GetDIBits.restype = ctypes.c_int


def read_log():
    with open(LOG, "r", encoding="utf-8", errors="replace") as handle:
        return handle.read()


def make_data():
    """空 items（这条探针只测工具栏） + 固定的窗口尺寸与起始主题。"""
    data = tempfile.mkdtemp(prefix="cubit-theme-")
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


def start(data, state_path):
    env = dict(os.environ)
    env["PORTABLE_DESKTOP_CUBIT_STATE"] = state_path
    args = [EXE, "--no-launch", "--topmost", "--data-dir", data,
            "--theme=Pink", "--no-follow-system"]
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
    time.sleep(0.8)


def wait_log(pattern, timeout=25):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if re.search(pattern, read_log()):
                return True
        except FileNotFoundError:
            pass
        time.sleep(0.2)
    return False


def parse_state():
    text = read_log()
    hwnd_hit = re.findall(r"\[cubit-port\] hwnd=0x([0-9A-Fa-f]+)", text)
    rect_hit = re.findall(r"\[WindowRect\][^\n]*?rect=(-?\d+),(-?\d+) (\d+)x(\d+)", text)
    hit_hit = re.findall(r"\[hit\] theme=(\d+),(\d+)", text)
    if not hwnd_hit:
        return None
    rect = tuple(int(v) for v in rect_hit[-1]) if rect_hit else (0, 0, 0, 0)
    theme = (int(hit_hit[-1][0]), int(hit_hit[-1][1])) if hit_hit else None
    return int(hwnd_hit[-1], 16), rect, theme


def normalize(hwnd):
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)
        time.sleep(0.6)


def raise_window(hwnd):
    fg = u.GetForegroundWindow()
    fg_tid = u.GetWindowThreadProcessId(fg, None)
    our_tid = u.GetWindowThreadProcessId(hwnd, None)
    u.AttachThreadInput(fg_tid, our_tid, True)
    u.SetWindowPos(hwnd, ctypes.c_void_p(-1), 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0010)
    u.SetForegroundWindow(hwnd)
    u.BringWindowToTop(hwnd)
    u.AttachThreadInput(fg_tid, our_tid, False)
    time.sleep(0.4)


def click(x, y):
    u.SetCursorPos(x, y)
    time.sleep(0.2)
    u.mouse_event(0x0002, 0, 0, 0, None)
    time.sleep(0.06)
    u.mouse_event(0x0004, 0, 0, 0, None)
    time.sleep(0.5)


def capture(x, y, w, h):
    screen = u.GetDC(None)
    mdc = g.CreateCompatibleDC(screen)
    bmp = g.CreateCompatibleBitmap(screen, w, h)
    g.SelectObject(mdc, bmp)
    g.BitBlt(mdc, 0, 0, w, h, screen, x, y, 0x00CC0020)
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


def find_rows(img, min_y):
    """在图像里找 TARGET 颜色的点，按 y 聚成行，返回每行中心坐标（客户端像素）。"""
    pixels = img.load()
    rows = {}
    for y in range(min_y, img.height):
        for x in range(img.width):
            r, gr, b = pixels[x, y]
            if abs(r - TARGET[0]) <= TOLERANCE and abs(gr - TARGET[1]) <= TOLERANCE and abs(b - TARGET[2]) <= TOLERANCE:
                rows.setdefault(y, []).append(x)

    centers = []
    for y in sorted(rows):
        xs = rows[y]
        if centers and y - centers[-1][1] <= 3:
            # 同一个圆点跨多行，合并
            cx, cy, cw = centers[-1]
            centers[-1] = ((cx * cw + sum(xs) // len(xs)) // (cw + 1), y, cw + 1)
        else:
            centers.append((sum(xs) // len(xs), y, 1))
    return [(x, y) for x, y, _ in centers]


def main():
    if not os.path.exists(EXE):
        print(f"没有可执行文件：{EXE}")
        return 1

    data = make_data()
    work = tempfile.mkdtemp(prefix="cubit-theme-out-")
    state_path = os.path.join(work, "state.json")
    process = None
    try:
        if os.path.exists(LOG):
            os.remove(LOG)
        process = start(data, state_path)
        if not wait_log(r"\[hit\] theme="):
            print("等不到 [hit]：程序没起来，或工具栏没画出来")
            return 1

        parsed = parse_state()
        if not parsed or parsed[2] is None:
            print(f"日志里没有启动行或 [hit]：{LOG}")
            return 1
        hwnd, (wx, wy, ww, wh), theme = parsed

        # 起点必须是粉色，否则"点第一行浅色"可能本来就是当前主题 → 无操作 → 误判失败
        if not re.search(r"\[theme\] id=Pink", read_log()):
            print("起点不是粉色（--theme=Pink 没生效？）")
            return 1

        normalize(hwnd)
        raise_window(hwnd)

        rect = wintypes.RECT()
        u.GetWindowRect(hwnd, ctypes.byref(rect))
        left, top = rect.left, rect.top
        w, h = rect.right - rect.left, rect.bottom - rect.top
        if (left, top, w, h) != (wx, wy, ww, wh):
            print(f"窗口挪过：{(wx, wy, ww, wh)} -> {(left, top, w, h)}，按新位置点")
        if (w, h) != (ww, wh) and (ww, wh) != (0, 0):
            print("提示：[hit] 用的是上一轮窗口尺寸，尺寸变了就要重启程序再测")

        bx, by = left + theme[0], top + theme[1]
        print(f"窗口 {left},{top} {w}x{h}；主题按钮中心 {bx},{by}")

        before = read_log().count("[theme]")
        click(bx, by)
        # 弹层第一帧还在用上一帧的 DisplaySize 定位（会被放到窗口外），第二帧才修正；
        # 等它稳定再截图，否则截到的是错位的那一帧
        time.sleep(0.5)

        popup = capture(left, top, w, h)
        popup.save("theme-popup.png")

        # 弹层里第一行右侧的色点，y 一定在按钮下方；按钮自己那个点要排除掉
        candidates = [p for p in find_rows(popup, theme[1] + 10)]
        if not candidates:
            print("弹层没找着（截图 theme-popup.png）；可能没弹出来，或行首色点被裁掉")
            return 2

        dot_x, dot_y = candidates[0]
        print(f"弹层第一行色点 {dot_x},{dot_y}（共 {len(candidates)} 个）")
        # 点在色点左侧的行文字区（Selectable 整行都可点）
        click(left + max(dot_x - 80, 40), top + dot_y)

        after = read_log()
        switched = [line for line in after.splitlines() if "switched=ui" in line]
        shot = capture(left, top, w, h)
        shot.save("theme-after.png")
        print(f"[theme] 行数 {before} -> {after.count('[theme]')}")
        if not switched:
            print("没切成功：日志里没有 switched=ui")
            return 3

        print("切换成功：" + switched[-1])
        return 0
    finally:
        stop(process)
        shutil.rmtree(data, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
