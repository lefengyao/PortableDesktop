import ctypes, sys, time
from ctypes import wintypes
from PIL import Image

# 关键：不声明 DPI 感知的话，GetWindowRect 返回的是被系统虚拟化的逻辑坐标，
# 抓图会变成"只截到左上角四分之一"。窗口实际是 1824x1396 物理像素。
ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2

u = ctypes.windll.user32
args = [a for a in sys.argv[1:] if not a.startswith("--")]
g = ctypes.windll.gdi32
TITLE = "便携桌面 · Cubit 实践"

buf = ctypes.create_unicode_buffer(256)
target = []
CB = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)


def cb(h, l):
    u.GetWindowTextW(h, buf, 256)
    if buf.value == TITLE:
        target.append(h)
        return False
    return True


u.EnumWindows(CB(cb), 0)
if not target:
    print("no-window")
    sys.exit(1)

h = target[0]
# --no-focus：不去抢前台。抢前台会让应用丢一次焦点，ImGui 会把鼠标状态整体重置成"已抬起"，
# 拖动态的截图因此会在拍之前就落位（看起来像"拖动没生效"）。
if "--no-focus" not in sys.argv:
    fg = u.GetForegroundWindow()
    fgt = u.GetWindowThreadProcessId(fg, None)
    ourt = u.GetWindowThreadProcessId(h, None)
    u.AttachThreadInput(fgt, ourt, True)
    u.SetForegroundWindow(h)
    u.BringWindowToTop(h)
    u.AttachThreadInput(fgt, ourt, False)
if "--keep-cursor" not in sys.argv:  # 悬停/右键态截图要靠光标停在那儿
    u.SetCursorPos(2, 2)
time.sleep(1.0 if "--no-focus" not in sys.argv else 0.35)

r = wintypes.RECT()
u.GetWindowRect(h, ctypes.byref(r))
w, hh = r.right - r.left, r.bottom - r.top
print("hwnd", h, "rect", r.left, r.top, r.right, r.bottom, "size", w, hh,
      "dpi", u.GetDpiForWindow(h), "zoomed", bool(u.IsZoomed(h)))

hdc = u.GetWindowDC(h)
mdc = g.CreateCompatibleDC(hdc)
bmp = g.CreateCompatibleBitmap(hdc, w, hh)
g.SelectObject(mdc, bmp)
ok = u.PrintWindow(h, mdc, 2)
print("printwindow", ok)


class BMI(ctypes.Structure):
    _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32), ("biHeight", ctypes.c_int32),
                ("biPlanes", ctypes.c_uint16), ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
                ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32),
                ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", ctypes.c_uint32),
                ("biClrImportant", ctypes.c_uint32)]


bi = BMI()
bi.biSize = ctypes.sizeof(BMI)
bi.biWidth = w
bi.biHeight = -hh
bi.biPlanes = 1
bi.biBitCount = 32
bi.biCompression = 0
buf2 = ctypes.create_string_buffer(w * hh * 4)
g.GetDIBits(mdc, bmp, 0, hh, buf2, ctypes.byref(bi), 0)
Image.frombuffer("RGBA", (w, hh), buf2, "raw", "BGRA", 0, 1).convert("RGB").save(args[0])
print("saved", args[0])

# 再尝试整屏抓一张，用来看阴影和圆角（截不到就跳过，不影响窗口内容验证）
if len(args) > 1:
    try:
        from PIL import ImageGrab
        pad = 48
        screen = ImageGrab.grab()
        screen.crop((max(0, r.left - pad), max(0, r.top - pad), r.right + pad, r.bottom + pad)).save(args[1])
        print("saved-screen", args[1])
    except Exception as e:
        print("screen-grab-skipped", e)
