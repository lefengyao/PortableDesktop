"""测量圆角对窗口可命中区域的影响：从右下角往里逐点探测。

结论决定 ResizeBorder 该设多大：如果圆角切掉的角落比拉伸边框还宽，
用户就无法从角上拉伸，只能从四条边拉。
"""

import ctypes
import sys
import time
from ctypes import wintypes

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

u = ctypes.windll.user32
g = ctypes.windll.gdi32
TITLE = "便携桌面 · Cubit 实践"
WM_NCHITTEST = 0x0084

HITS = {
    1: "HTCLIENT", 2: "HTCAPTION", 10: "HTLEFT", 11: "HTRIGHT",
    12: "HTTOP", 13: "HTTOPLEFT", 14: "HTTOPRIGHT",
    15: "HTBOTTOM", 16: "HTBOTTOMLEFT", 17: "HTBOTTOMRIGHT",
}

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
r = wintypes.RECT()
u.GetWindowRect(hwnd, ctypes.byref(r))
print("rect", (r.left, r.top, r.right, r.bottom), "dpi", u.GetDpiForWindow(hwnd))

# 窗口区域：0=ERROR, 1=NULLREGION, 2=SIMPLEREGION, 3=COMPLEXREGION
rgn = g.CreateRectRgn(0, 0, 0, 0)
kind = u.GetWindowRgn(hwnd, rgn)
print("window-rgn kind", kind, "(2=简单矩形, 3=复杂/圆角)")

for d in (2, 4, 6, 8, 10, 12, 16, 20, 24, 30, 40):
    x, y = r.right - d, r.bottom - d
    pt = wintypes.POINT(x, y)
    in_rgn = g.PtInRegion(rgn, x, y)
    hit = u.SendMessageW(hwnd, WM_NCHITTEST, 0, (y << 16) | (x & 0xFFFF))
    print(f"d={d:2}  point=({x},{y})  in-window={u.WindowFromPoint(pt) == hwnd}  PtInRegion={bool(in_rgn)}  hit={HITS.get(hit, hit)}")

g.DeleteObject(rgn)
