"""真鼠标 + 真按键验证搜索框：点进输入框、敲字符、看列表是否真的被过滤。

前置：目标程序用 `--no-launch --topmost` 启动（禁止启动目标程序、窗口置顶）。
用法：python search-probe.py "god"

判定：
  - 截图里能看到搜索框内出现关键字、统计行变成 "N / 34 项匹配"
  - 程序日志里 ImGui 不会再打印状态，所以以截图为准
"""
import ctypes
import re
import sys
import time
from ctypes import wintypes

from PIL import Image

LOG = "../PortableDesktop.Cubit/bin/Debug/net9.0-windows/cubit-port.log"
OUT = "search-result.png"
KEYWORD = sys.argv[1] if len(sys.argv) > 1 else "god"

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
u = ctypes.windll.user32
g = ctypes.windll.gdi32

u.GetForegroundWindow.restype = wintypes.HWND
u.GetClassNameW.argtypes = [wintypes.HWND, ctypes.c_wchar_p, ctypes.c_int]
u.GetClassNameW.restype = ctypes.c_int
u.SendInput.argtypes = [wintypes.UINT, ctypes.c_void_p, ctypes.c_int]
u.SendInput.restype = wintypes.UINT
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
u.WindowFromPoint.argtypes = [wintypes.POINT]
u.WindowFromPoint.restype = wintypes.HWND
u.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
u.GetAncestor.restype = wintypes.HWND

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


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_void_p)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 24)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def read_rect():
    with open(LOG, "r", encoding="utf-8", errors="replace") as handle:
        text = handle.read()
    # [WindowRect] 只在 client 矩形有效时打印；句柄一律可以从启动日志拿到
    hits = re.findall(r"\[(?:WindowRect|cubit-port)\][^\n]*?hwnd=0x([0-9A-Fa-f]+)(?:.*?rect=(-?\d+),(-?\d+) (\d+)x(\d+))?", text)
    hits = [h for h in hits if h[1] != ""] or [(h[0], "0", "0", "0", "0") for h in hits]
    if not hits:
        return None
    hwnd, x, y, w, h = hits[-1]
    scale_hit = re.findall(r"scale=(\d+(?:\.\d+)?)", text)
    scale = float(scale_hit[-1]) if scale_hit else 1.0
    return int(hwnd, 16), int(x), int(y), int(w), int(h), scale


def normalize(hwnd):
    """先把窗口从最小化/最大化拉回普通态：iconic 的窗口不可见、也收不到点击。"""
    u.IsIconic.argtypes = [wintypes.HWND]
    u.IsZoomed.argtypes = [wintypes.HWND]
    u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)  # SW_RESTORE
        time.sleep(0.6)
    if u.IsZoomed(hwnd):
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


def class_of(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    u.GetClassNameW(hwnd, buf, 256)
    return buf.value


def click(x, y):
    u.SetCursorPos(x, y)
    time.sleep(0.15)
    u.mouse_event(0x0002, 0, 0, 0, None)  # LEFTDOWN
    time.sleep(0.05)
    u.mouse_event(0x0004, 0, 0, 0, None)  # LEFTUP
    time.sleep(0.2)


def type_text(text, hwnd=None):
    """SendInput 的 unicode 模式送不进 GLFW（见 README 坑 31），改用 WM_CHAR。

    GLFW 的窗口过程会把 WM_CHAR 转成 char callback，与真实键盘汇合在同一条路径上。
    """
    for ch in text:
        u.PostMessageW(hwnd, 0x0102, ord(ch), 1)
        time.sleep(0.08)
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


def main():
    parsed = read_rect()
    if not parsed:
        print(f"log 里没有 [WindowRect]：{LOG}")
        return 1
    hwnd, left, top, w, h, scale = parsed

    normalize(hwnd)
    raise_window(hwnd)
    top_hwnd = u.GetAncestor(u.WindowFromPoint(wintypes.POINT(left + w // 2, top + h // 2)), 2)
    print(f"window 0x{hwnd:X} rect {left},{top} {w}x{h} topmost-is-ours={top_hwnd == hwnd}")
    # 这里只作参考：某些覆盖层（显卡/游戏助手）也是 topmost 且不可见，
    # 会让 WindowFromPoint 指到别处。真正的判定放到"点击后前台是不是我们"。

    # 还原/置顶之后窗口可能挪了位置，重新取一次矩形，别用启动时那条日志里的
    r = wintypes.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(r))
    if (r.left, r.top, r.right - r.left, r.bottom - r.top) != (left, top, w, h):
        print(f"窗口位置变化 ({(left, top, w, h)}) -> ({(r.left, r.top, r.right - r.left, r.bottom - r.top)})，按新矩形计算")
    left, top, w, h = r.left, r.top, r.right - r.left, r.bottom - r.top

    # 搜索框的位置随标题栏/工具条布局变，从日志的 [hit] search= 里读，
    # 再加上客户区原点——脚本里再算一遍布局迟早会对不上
    import re as _re
    from ctypes import wintypes as _wt
    text = open("../PortableDesktop.Cubit/bin/Debug/net9.0-windows/cubit-port.log",
                encoding="utf-8", errors="replace").read()
    found = _re.findall(r"\[hit\][^\n]*search=(\d+),(\d+)", text)
    if not found:
        print("日志里没有 [hit] search=，先跑一次带 [hit] 的启动")
        return 4
    point = _wt.POINT(0, 0)
    u.ClientToScreen(hwnd, ctypes.byref(point))
    box_x = point.x + int(found[-1][0])
    box_y = point.y + int(found[-1][1])
    hit = u.GetAncestor(u.WindowFromPoint(wintypes.POINT(box_x, box_y)), 2)
    print(f"point {box_x},{box_y} -> hwnd 0x{hit:X} class={class_of(hit)!r} ours={hit == hwnd}")

    click(box_x, box_y)

    # 只有点击真的落到我们窗口（前台是我们）才按键，否则会把字打进别人的窗口
    fg = u.GetForegroundWindow()
    print(f"foreground after click: 0x{fg:X} ours={fg == hwnd}")
    if fg != hwnd:
        print("点击没有把窗口带到前台，先手动点一下窗口再重跑；未输入任何字符")
        return 3

    type_text(KEYWORD, hwnd)
    print(f"typed {KEYWORD!r}")

    img = capture(left, top, w, h)
    img.save(OUT)
    print(f"saved {OUT} ({w}x{h})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
