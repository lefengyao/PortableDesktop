"""无边框外壳的实机探针：拖动标题栏、双击最大化、边缘拉伸、三个窗口按钮。

只发真实鼠标事件，不依赖任何内部状态，所以能证明"系统真的认为这是可拖动/可拉伸窗口"。
运行前请先启动 PortableDesktop.Cubit.exe。
"""

import ctypes
import os
import re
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


# 标题栏按钮的位置按布局算：右侧留 8，三个 32×32 紧挨着（旧版从右到左：关闭/最大化/最小化），
# 圆心在标题栏 48 高的一半处。全部乘 scale——这些偏移写死在逻辑像素里，200% 缩放下不乘会点空。
# scale 从日志里读，和界面自己用的是同一个值。
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                   "PortableDesktop.Cubit", "bin", "Debug", "net9.0-windows", "cubit-port.log")


def ui_scale():
    try:
        with open(LOG, encoding="utf-8", errors="replace") as handle:
            found = re.findall(r"\[hit\][^\n]*scale=([\d.]+)", handle.read())
        return float(found[-1]) if found else 1.0
    except FileNotFoundError:
        return 1.0


CB = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
u.EnumWindows(CB(_enum), 0)
if not target:
    print("FAIL no-window")
    sys.exit(1)

hwnd = target[0]


def rect():
    r = wintypes.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def client():
    r = wintypes.RECT()
    u.GetClientRect(hwnd, ctypes.byref(r))
    p = wintypes.POINT(0, 0)
    u.ClientToScreen(hwnd, ctypes.byref(p))
    return p.x, p.y, r.right, r.bottom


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


def move_to(x, y):
    u.SetCursorPos(int(x), int(y))


def click(x, y, count=1):
    move_to(x, y)
    time.sleep(0.12)
    for _ in range(count):
        u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.04)
        u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(0.06)


def drag(x1, y1, x2, y2, steps=14):
    move_to(x1, y1)
    time.sleep(0.15)
    u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.15)
    for i in range(1, steps + 1):
        move_to(x1 + (x2 - x1) * i / steps, y1 + (y2 - y1) * i / steps)
        time.sleep(0.02)
    time.sleep(0.15)
    u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.45)


focus()
time.sleep(0.4)

# 归一化：上一步的探针可能把窗口留在最小化/最大化，坐标会整体失真
if u.IsIconic(hwnd):
    u.ShowWindow(hwnd, 9)
    time.sleep(0.8)
    focus()
    time.sleep(0.3)
if u.IsZoomed(hwnd):
    r0 = rect()
    click(r0[0] + 300, r0[1] + 40, count=2)
    time.sleep(0.5)
    print("normalize -> zoomed", bool(u.IsZoomed(hwnd)))

start = rect()
print("start", start, "size", start[2] - start[0], start[3] - start[1])

# 1) 拖标题栏
drag(start[0] + 300, start[1] + 30, start[0] + 400, start[1] + 110)
moved = rect()
dx, dy = moved[0] - start[0], moved[1] - start[1]
print("drag-titlebar -> moved", moved, "delta", dx, dy, "OK" if (dx, dy) == (100, 80) else "MISMATCH")

# 2) 双击标题栏 → 最大化
base = rect()
click(base[0] + 300, base[1] + 40, count=2)
time.sleep(0.7)
zoomed = bool(u.IsZoomed(hwnd))
cx, cy, cw, ch = client()
print("dblclick maximize -> zoomed", zoomed, "client", (cx, cy, cw, ch),
      "OK" if zoomed else "FAIL")

# 3) 再双击 → 还原。必须重新取矩形：最大化后窗口左上角在负坐标，
#    沿用最大化前的坐标会点到客户区里，双击自然不生效（第一版探针就错在这里）
zr = rect()
click(zr[0] + 300, zr[1] + 40, count=2)
time.sleep(0.7)
zoomed = bool(u.IsZoomed(hwnd))
restored = rect()
print("dblclick restore -> zoomed", zoomed, "rect", restored,
      "OK" if not zoomed and restored == base else "MISMATCH")

# 4) 右下角拉伸：往内缩 120x100。
#    起点离角 10 物理像素：既在拉伸边框（16px）内，又在 Win11 圆角（半径约 16px）的弧内。
#    贴边 4px 处按下去落的是圆角缺口，消息发给桌面而不是窗口，表现为"拖了没反应"。
#    双击还原后系统还要收一下状态，第一次拖动偶尔不响应，故允许重试一次。
def resize_br():
    r0 = rect()
    sx, sy = r0[2] - 10, r0[3] - 10
    inside = u.WindowFromPoint(wintypes.POINT(sx, sy)) == hwnd
    before = (r0[2] - r0[0], r0[3] - r0[1])
    drag(sx, sy, sx - 120, sy - 100)
    r1 = rect()
    after = (r1[2] - r1[0], r1[3] - r1[1])
    return before, after, inside


before, after, inside = resize_br()
print("resize br ->", before, "->", after,
      "delta", after[0] - before[0], after[1] - before[1], "point-in-window", inside)
if after == before:
    time.sleep(0.8)
    before, after, inside = resize_br()
    print("resize br retry ->", before, "->", after,
          "delta", after[0] - before[0], after[1] - before[1], "point-in-window", inside)

# 5) 左边框拉伸：往外 80
r2 = rect()
w2 = r2[2] - r2[0]
drag(r2[0] + 3, r2[1] + 200, r2[0] - 77, r2[1] + 200)
r3 = rect()
print("resize left ->", w2, "->", r3[2] - r3[0], "delta", (r3[2] - r3[0]) - w2)

# 6) 最小尺寸下限：把右下角狠狠往里拖
r4 = rect()
drag(r4[2] - 10, r4[3] - 10, r4[2] - 900, r4[3] - 900)
r5 = rect()
print("min-size clamp -> size", (r5[2] - r5[0], r5[3] - r5[1]), "(下限应为 640x800 物理像素)")

# 7) 最小化按钮：圆心距右边 8+32+32+16 = 88 逻辑像素
scale = ui_scale()
r6 = rect()
click(int(r6[2] - 88 * scale), int(r6[1] + 24 * scale))
time.sleep(0.6)
print("minimize-button -> iconic", bool(u.IsIconic(hwnd)))
u.ShowWindow(hwnd, 9)
time.sleep(0.5)

# 8) 关闭按钮：圆心距右边 8+16 = 24 逻辑像素
r7 = rect()
print("close-button at", int(r7[2] - 24 * scale), int(r7[1] + 24 * scale))
click(int(r7[2] - 24 * scale), int(r7[1] + 24 * scale))
time.sleep(1.0)
alive = any(True for h in [hwnd] if u.IsWindow(h))
print("close-button -> window-alive", alive, "OK" if not alive else "FAIL")
