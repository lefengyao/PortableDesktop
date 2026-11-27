"""抓屏幕（含桌面合成结果），判断窗口位置到底是透出桌面还是不透明黑块。

先跑 `PortableDesktop.Cubit.exe --alpha-report`（日志里会打印窗口矩形），再执行本脚本：

    python alpha-shot.py [日志路径]

判定依据：窗口清屏 alpha=0。
  - 画面里窗口区域＝壁纸 → 预乘合成生效，per-pixel 透明可用
  - 窗口区域是纯黑/纯白 → 驱动忽略交换链 alpha（Win32 WSI 只有 Opaque）

注意：本文件所有 Win32 函数都显式声明了 argtypes/restype。
不声明时 ctypes 会把 Python int 按 32 位传，句柄被截断，GetWindowRect 静默返回 0（空矩形）。
"""
import ctypes
import re
import sys
import time
from ctypes import wintypes

from PIL import Image

PAD = 60
OUT = "alpha-screen.png"
LOG = sys.argv[1] if len(sys.argv) > 1 else "../PortableDesktop.Cubit/bin/Debug/net9.0-windows/cubit-port.log"

# 不声明 DPI 感知时取到的都是虚拟化逻辑坐标
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
u = ctypes.windll.user32
g = ctypes.windll.gdi32

u.GetDC.argtypes = [wintypes.HWND]
u.GetDC.restype = wintypes.HDC
u.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
u.ReleaseDC.restype = ctypes.c_int
u.GetSystemMetrics.argtypes = [ctypes.c_int]
u.GetSystemMetrics.restype = ctypes.c_int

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
g.DeleteObject.restype = wintypes.BOOL
g.DeleteDC.argtypes = [wintypes.HDC]
g.DeleteDC.restype = wintypes.BOOL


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


def read_rect_from_log():
    with open(LOG, "r", encoding="utf-8", errors="replace") as handle:
        text = handle.read()
    hits = re.findall(r"\[(?:AlphaReport|WindowRect)\].*?hwnd=0x([0-9A-Fa-f]+).*?rect=(-?\d+),(-?\d+) (\d+)x(\d+)", text)
    if not hits:
        return None
    hwnd, x, y, w, h = hits[-1]
    return int(hwnd, 16), int(x), int(y), int(w), int(h)


def raise_window(hwnd):
    """把探针窗口提到前台：跨进程 SetForegroundWindow 需要先挂输入队列。"""
    u.SetWindowPos.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    u.SetWindowPos.restype = wintypes.BOOL
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetWindowThreadProcessId.restype = wintypes.DWORD
    u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    u.SetForegroundWindow.argtypes = [wintypes.HWND]
    u.BringWindowToTop.argtypes = [wintypes.HWND]

    HWND_TOPMOST = -1
    SWP_NOMOVE_NOSIZE_NOACTIVATE = 0x0002 | 0x0001 | 0x0010

    fg = u.GetForegroundWindow()
    fg_tid = u.GetWindowThreadProcessId(fg, None)
    our_tid = u.GetWindowThreadProcessId(hwnd, None)
    u.AttachThreadInput(fg_tid, our_tid, True)
    u.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE_NOSIZE_NOACTIVATE)
    u.SetForegroundWindow(hwnd)
    u.BringWindowToTop(hwnd)
    u.AttachThreadInput(fg_tid, our_tid, False)
    u.SetCursorPos(2, 2)


def top_window_at(x, y):
    u.WindowFromPoint.argtypes = [wintypes.POINT]
    u.WindowFromPoint.restype = wintypes.HWND
    pt = wintypes.POINT(x, y)
    top = u.WindowFromPoint(pt)
    # WindowFromPoint 会返回子窗口，往上找根
    u.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
    u.GetAncestor.restype = wintypes.HWND
    return u.GetAncestor(top, 2) or top  # GA_ROOT


def grab(x, y, w, h):
    screen = u.GetDC(None)
    mdc = g.CreateCompatibleDC(screen)
    bmp = g.CreateCompatibleBitmap(screen, w, h)
    g.SelectObject(mdc, bmp)
    ok = g.BitBlt(mdc, 0, 0, w, h, screen, x, y, 0x00CC0020)  # SRCCOPY

    bmi = BMI()
    bmi.biSize = ctypes.sizeof(BMI)
    bmi.biWidth = w
    bmi.biHeight = -h  # 负数 = 自上而下
    bmi.biPlanes = 1
    bmi.biBitCount = 32
    bmi.biCompression = 0
    buf = ctypes.create_string_buffer(w * h * 4)
    lines = g.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bmi), 0)

    img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
    g.DeleteObject(bmp)
    g.DeleteDC(mdc)
    u.ReleaseDC(None, screen)
    return img, ok, lines


def main():
    parsed = read_rect_from_log()
    if not parsed:
        print(f"log 里没有 [AlphaReport]/[WindowRect] 行：{LOG}")
        return 1
    hwnd, left, top, rw, rh = parsed
    print(f"window hwnd=0x{hwnd:X} rect {left},{top} {rw}x{rh}")

    raise_window(hwnd)
    time.sleep(0.8)  # 等几帧，确保已经 present 过
    print(f"top window at center: 0x{top_window_at(left + rw // 2, top + rh // 2):X} (ours=0x{hwnd:X})")

    sw = u.GetSystemMetrics(78)  # SM_CXVIRTUALSCREEN
    sh = u.GetSystemMetrics(79)
    x = max(0, min(left - PAD, sw - 2))
    y = max(0, min(top - PAD, sh - 2))
    w = min(rw + PAD * 2, sw - x)
    h = min(rh + PAD * 2, sh - y)

    img, ok, lines = grab(x, y, w, h)
    img.save(OUT)
    print(f"grab {x},{y} {w}x{h} bitblt={ok} dibits-lines={lines} size={img.size}")

    def at(px, py):
        return img.getpixel((min(max(px - x, 0), img.width - 1), min(max(py - y, 0), img.height - 1)))

    inside = [
        at(left + 40, top + 40),
        at(left + rw // 2, top + rh // 2),
        at(left + rw // 2, top + rh - 40),
    ]
    outside = [at(x + 5, y + 5), at(min(left + rw + 20, sw - 1), top + rh // 2)]
    print(f"outside={outside}")
    print("inside =" + ", ".join(str(p) for p in inside))
    red = [p for p in inside if p[0] > 120 and p[1] < 60 and p[2] < 60]
    print("判定：" + ("窗口内可见红色 → 交换链 alpha 被忽略，透明不生效"
                      if red else "窗口内没有红色 → 预乘合成生效，per-pixel 透明可用"))
    print(f"saved {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
