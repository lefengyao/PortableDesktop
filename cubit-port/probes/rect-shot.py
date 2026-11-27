"""按窗口客户区矩形抓一张图（不带宽边），用于逐主题留档。

用法：python rect-shot.py 输出.png
前置：目标程序已启动（`--no-launch --topmost` 更好，免得被别的窗口挡住）。
"""
import ctypes
import re
import sys
import time
from ctypes import wintypes

from PIL import Image

LOG = "../PortableDesktop.Cubit/bin/Debug/net9.0-windows/cubit-port.log"

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
u = ctypes.windll.user32
g = ctypes.windll.gdi32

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


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "shot.png"
    with open(LOG, "r", encoding="utf-8", errors="replace") as handle:
        text = handle.read()
    hwnd_hit = re.findall(r"\[cubit-port\] hwnd=0x([0-9A-Fa-f]+)", text)
    if not hwnd_hit:
        print(f"日志里没有启动行：{LOG}")
        return 1
    hwnd = int(hwnd_hit[-1], 16)

    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)
        time.sleep(0.6)
    u.SetForegroundWindow(hwnd)
    time.sleep(0.4)

    rect = wintypes.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(rect))
    x, y = rect.left, rect.top
    w, h = rect.right - rect.left, rect.bottom - rect.top

    # 把指针挪到窗口左下角的空白处：不移动的话 ImGui 收不到新的鼠标事件，
    # 上一次悬停在卡片上的路径气泡会一直留在画面上。
    # 必须还在窗口内（移出窗口就不会产生 MouseMove 回调了）。
    u.SetCursorPos(x + 12, y + h - 14)
    time.sleep(0.5)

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
    Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB").save(out)
    g.DeleteObject(bmp)
    g.DeleteDC(mdc)
    u.ReleaseDC(None, screen)
    print(f"saved {out} ({w}x{h} at {x},{y})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
