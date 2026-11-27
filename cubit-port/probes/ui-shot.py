"""界面抓图：起一个只读实例，等窗口稳定后按窗口截图，再收掉。文档里的图都出自这里。

用法：python ui-shot.py <输出png> [--hover-card|--right-click-card|--click-edit|--click-theme]
                      [--scroll|--drag|--zone-drag]
                      [--data 目录] [更多启动参数...]
坐标取自日志里的 [hit-card]（ImGui 客户区坐标），加上 ClientToScreen 的原点才是屏幕坐标。
"""
import ctypes
import os
import re
import subprocess
import sys
import time
from ctypes import wintypes

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.normpath(os.path.join(
    HERE, "..", "PortableDesktop.Cubit", "bin", "Debug", "net9.0-windows", "PortableDesktop.Cubit.exe"))
LOG = os.path.join(os.path.dirname(EXE), "cubit-port.log")
DATA = os.path.join(os.environ.get("LOCALAPPDATA", ""), "PortableDesktop")
TITLE = "便携桌面 · Cubit 实践"

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
u = ctypes.windll.user32


def find_window(timeout=8.0):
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


out = sys.argv[1]
rest = sys.argv[2:]
mode = None
for flag in ("--hover-card", "--right-click-card", "--click-edit", "--click-theme",
             "--scroll", "--drag", "--zone-drag"):
    if flag in rest:
        mode = flag
        rest.remove(flag)

data = DATA
if "--data" in rest:
    index = rest.index("--data")
    data = rest[index + 1]
    del rest[index:index + 2]

if mode in ("--drag", "--zone-drag") and data == DATA:
    # 拖动会写 items.json。抓图绝不能在真实数据上动刀：复制一份到临时目录再拖
    import shutil, tempfile
    scratch = tempfile.mkdtemp(prefix="cubit-shot-")
    for name in ("items.json", "zones.json", "settings.json"):
        source = os.path.join(DATA, name)
        if os.path.exists(source):
            shutil.copy2(source, os.path.join(scratch, name))
    data = scratch

if mode == "--zone-drag" and "--zones" not in rest:
    rest.append("--zones")

args = [EXE, "--no-launch", "--topmost", "--no-state", "--data-dir", data] + rest
process = subprocess.Popen(args, cwd=os.path.dirname(EXE))
try:
    time.sleep(4.5)
    if mode:
        hwnd = find_window()
        text = open(LOG, encoding="utf-8", errors="replace").read()
        centers = re.findall(r"\[hit-card\][^\n]*center=(\d+),(\d+)", text)
        if mode == "--click-theme":
            hwnd = hwnd or find_window()
            hit = re.findall(r"\[hit\][^\n]*theme=(\d+),(\d+)", text)
            if hwnd and hit:
                origin = client_origin(hwnd)
                x = origin[0] + int(hit[-1][0])
                y = origin[1] + int(hit[-1][1])
                u.SetCursorPos(x, y)
                u.mouse_event(0x0002, 0, 0, 0, 0)
                u.mouse_event(0x0004, 0, 0, 0, 0)
                time.sleep(0.6)
                # 弹层第一帧位置会随上一帧 DisplaySize 修正，第二帧才稳
                time.sleep(0.4)
                print("click-theme", x, y)
        elif mode == "--click-edit":
            hwnd = hwnd or find_window()
            hit = re.findall(r"\[hit\][^\n]*edit=(\d+),(\d+)", text)
            if hwnd and hit:
                origin = client_origin(hwnd)
                x = origin[0] + int(hit[-1][0])
                y = origin[1] + int(hit[-1][1])
                u.SetCursorPos(x, y)
                u.mouse_event(0x0002, 0, 0, 0, 0)
                u.mouse_event(0x0004, 0, 0, 0, 0)
                time.sleep(0.6)
                print("click-edit", x, y)
        elif mode == "--drag":
            hwnd = hwnd or find_window()
            hit_card = re.findall(r"\[hit-card\][^\n]*center=(\d+),(\d+)", text)
            scale = re.findall(r"\[hit\][^\n]*scale=([\d.]+)", text)
            if hwnd and hit_card and scale:
                origin = client_origin(hwnd)
                x = origin[0] + int(hit_card[-1][0])
                y = origin[1] + int(hit_card[-1][1])
                slot = 108 * float(scale[-1])
                u.SetCursorPos(x, y)
                time.sleep(0.2)
                u.mouse_event(0x0002, 0, 0, 0, 0)  # 按住
                time.sleep(0.15)
                # 停在半格处：浮层在两格之间，幽灵已经落到下一格，一张图能同时看到两个状态
                for step in range(1, 15):
                    u.SetCursorPos(int(x + slot * 0.5 * step / 14), y)
                    time.sleep(0.03)
                time.sleep(0.25)  # 让让位动画落定（180ms）再拍
                print("dragging", x, y)
            else:
                print("drag-skipped", bool(hwnd), len(hit_card), len(scale))
        elif mode == "--zone-drag":
            hwnd = hwnd or find_window()
            zones = re.findall(r"\[zone-screen\][^\n]*rect=(\d+),(\d+),(\d+),(\d+)", text)
            scale = re.findall(r"\[hit\][^\n]*scale=([\d.]+)", text)
            if hwnd and zones and scale:
                origin = client_origin(hwnd)
                s = float(scale[-1])
                # 第一格卡片的中心：分区左上 + (图标区内边距 4 + 半格 54, 标题栏 32 + 内边距 4 + 半格 60)
                x = origin[0] + int(zones[0][0]) + int(58 * s)
                y = origin[1] + int(zones[0][1]) + int(96 * s)
                slot = 108 * s
                u.SetCursorPos(x, y)
                time.sleep(0.25)
                u.mouse_event(0x0002, 0, 0, 0, 0)  # 按住
                time.sleep(0.15)
                # 停在 1.4 格：浮层压在两格之间，虚线落点在第 2 格，幽灵留在第 1 格
                for step in range(1, 15):
                    u.SetCursorPos(int(x + slot * 1.4 * step / 14), y)
                    time.sleep(0.03)
                time.sleep(0.3)
                print("zone-dragging", x, y)
            else:
                print("zone-drag-skipped", bool(hwnd), len(zones), len(scale))
        elif mode == "--scroll":
            hwnd = hwnd or find_window()
            if hwnd:
                rect = wintypes.RECT()
                u.GetWindowRect(hwnd, ctypes.byref(rect))
                cx = (rect.left + rect.right) // 2
                cy = (rect.top + rect.bottom) // 2
                u.SetCursorPos(cx, cy)
                time.sleep(0.4)
                for _ in range(5):
                    u.mouse_event(0x0800, 0, 0, -120, 0)  # MOUSEEVENTF_WHEEL 向下滚
                    time.sleep(0.15)
                time.sleep(0.9)
                print("scroll-at", cx, cy)
        elif hwnd and centers:
            origin = client_origin(hwnd)
            x = origin[0] + int(centers[-1][0])
            y = origin[1] + int(centers[-1][1])
            u.SetCursorPos(x, y)
            time.sleep(0.5)
            if mode == "--right-click-card":
                u.mouse_event(0x0008, 0, 0, 0, 0)
                u.mouse_event(0x0010, 0, 0, 0, 0)
            time.sleep(1.0)
            print("hover-at", x, y)
        else:
            print("hover-skipped", bool(hwnd), len(centers))

    if mode in ("--drag", "--zone-drag"):
        # 拖动中的画面直接抓屏幕：PrintWindow 会触发一次窗口重绘，实测把拖动状态打断（浮层提前落位）
        from PIL import ImageGrab

        rect = wintypes.RECT()
        u.GetWindowRect(hwnd or find_window(), ctypes.byref(rect))
        ImageGrab.grab(bbox=(rect.left, rect.top, rect.right, rect.bottom)).save(out)
        print("saved", out)
        u.mouse_event(0x0004, 0, 0, 0, 0)  # 拍完再松手
        time.sleep(0.6)
    else:
        script = os.path.join(HERE, "shot.py")
        # 悬停/菜单态：光标得留在原地
        extra = ["--keep-cursor"] if mode else []
        result = subprocess.run([sys.executable, script, out] + extra, capture_output=True, text=True)
        print(result.stdout.strip().splitlines()[-1] if result.stdout.strip() else result.stderr.strip()[-300:])
finally:
    process.kill()
    process.wait(timeout=5)
    time.sleep(0.5)
