"""单独诊断标题栏三个按钮与右下角拉伸：一次只做一件事，避免上一步的鼠标状态影响下一步。

运行前先启动 PortableDesktop.Cubit.exe。
"""

import ctypes
import sys
import time
from ctypes import wintypes

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

u = ctypes.windll.user32
TITLE = "便携桌面 · Cubit 实践"
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

buf = ctypes.create_unicode_buffer(256)
target = []


def _enum(h, l):
    u.GetWindowTextW(h, buf, 256)
    if buf.value == TITLE:
        target.append(h)
        return False
    return True


u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(_enum), 0)
if not target:
    print("FAIL no-window")
    sys.exit(1)

hwnd = target[0]

# 三个窗口按钮的尺寸这一版改成 32×32，位置不能再按 46 宽倒推：
# 从日志的 [hit] 里读中心点，加上客户区原点即可。
import re


def hit_point(name):
    text = open("../PortableDesktop.Cubit/bin/Debug/net9.0-windows/cubit-port.log",
                encoding="utf-8", errors="replace").read()
    found = re.findall(r"\[hit\][^\n]*" + name + r"=(\d+),(\d+)", text)
    if not found:
        print("FAIL no-hit-" + name)
        sys.exit(1)
    point = wintypes.POINT(0, 0)
    u.ClientToScreen(hwnd, ctypes.byref(point))
    return point.x + int(found[-1][0]), point.y + int(found[-1][1])


def rect():
    r = wintypes.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def focus():
    fg = u.GetForegroundWindow()
    if fg == hwnd:
        return
    fgt = u.GetWindowThreadProcessId(fg, None)
    ourt = u.GetWindowThreadProcessId(hwnd, None)
    u.AttachThreadInput(fgt, ourt, True)
    u.SetForegroundWindow(hwnd)
    u.BringWindowToTop(hwnd)
    u.AttachThreadInput(fgt, ourt, False)


def click(x, y):
    u.SetCursorPos(int(x), int(y))
    time.sleep(0.2)
    u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.09)
    u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.5)


def dblclick(x, y):
    """双击标题栏：还原要靠它，单击标题栏本来就不该改变窗口状态。"""
    u.SetCursorPos(int(x), int(y))
    time.sleep(0.2)
    for _ in range(2):
        u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.04)
        u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(0.06)
    time.sleep(0.7)


def drag(x1, y1, x2, y2, steps=18):
    u.SetCursorPos(int(x1), int(y1))
    time.sleep(0.25)
    u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.2)
    for i in range(1, steps + 1):
        u.SetCursorPos(int(x1 + (x2 - x1) * i / steps), int(y1 + (y2 - y1) * i / steps))
        time.sleep(0.025)
    time.sleep(0.2)
    u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.5)


focus()
time.sleep(0.5)

# 归一化：最小化/最大化都会让后续坐标失真，先回到普通状态
if u.IsIconic(hwnd):
    u.ShowWindow(hwnd, 9)
    time.sleep(0.8)
    focus()
    time.sleep(0.3)
if u.IsZoomed(hwnd):
    r0 = rect()
    dblclick(r0[0] + 300, r0[1] + 40)
    print("normalize -> zoomed", bool(u.IsZoomed(hwnd)))

# 1) 最小化按钮：中心 = 右边界 - 230物理，标题栏中部
r = rect()
print("rect", r, "size", r[2] - r[0], r[3] - r[1], "dpi", u.GetDpiForWindow(hwnd))
min_x, min_y = hit_point("min")
print("click min at", min_x, min_y, "-> hit", end=" ")
u.SetCursorPos(min_x, min_y)
time.sleep(0.2)
print(u.WindowFromPoint(wintypes.POINT(min_x, min_y)) == hwnd)
click(min_x, min_y)
print("minimize -> iconic", bool(u.IsIconic(hwnd)), "window-alive", bool(u.IsWindow(hwnd)))

if u.IsIconic(hwnd):
    u.ShowWindow(hwnd, 9)
    time.sleep(0.8)
    focus()
    time.sleep(0.4)

# 2) 最大化按钮
r = rect()
max_x, max_y = hit_point("max")
click(max_x, max_y)
print("maximize -> zoomed", bool(u.IsZoomed(hwnd)))
if u.IsZoomed(hwnd):
    r = rect()
    dblclick(r[0] + 300, r[1] + 40)
    print("restore  -> zoomed", bool(u.IsZoomed(hwnd)))

# 3) 右下角拉伸：起点离角 10 物理像素，避开 Win11 圆角（半径约 8 逻辑像素）
r0 = rect()
sx, sy = r0[2] - 10, r0[3] - 10
print("resize start size", (r0[2] - r0[0], r0[3] - r0[1]), "at", sx, sy,
      "-> hit", u.WindowFromPoint(wintypes.POINT(sx, sy)) == hwnd)
drag(sx, sy, sx - 120, sy - 100)
r1 = rect()
print("resize br -> size", (r1[2] - r1[0], r1[3] - r1[1]),
      "delta", (r1[2] - r1[0]) - (r0[2] - r0[0]), (r1[3] - r1[1]) - (r0[3] - r0[1]))
