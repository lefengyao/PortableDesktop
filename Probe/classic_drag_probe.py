"""经典图标网格（图标模式）拖动换位的实机探针。

验证四件事：
1. 拖第一个图标到第三个的位置 → 两者**互换**（第二个图标留在原地，不跟着顺移），
   items.json 顺序变成 [3,2,1,...]，落点正好在目标格；
2. 偏移不到半格 → 仍落回同一格（吸附）；
3. 偏移过半格 → 进下一格；
4. 拖动过程截图里能看到「跟手的浮层 + 原位的半透明幽灵」，松手后是滑入而不是闪现。

数据目录用 PORTABLE_DESKTOP_DATA 指到工作区临时目录，
**绝不碰老板真实的 %LocalAppData%\\PortableDesktop**。

用法：python -u Probe/classic_drag_probe.py
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import shutil
import subprocess
import sys
import threading
import time

from PIL import Image
import uiautomation as auto

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
EXE = os.path.join(PROJECT, "PortableDesktop", "bin", "Release", "net9.0-windows", "PortableDesktop.exe")
DATA = os.path.join(PROJECT, ".workbuddy", "tmp", "classic-drag-probe", "data")
SHOTS = os.path.join(HERE, "shots")

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:  # noqa: BLE001
    user32.SetProcessDPIAware()


class RECT(ctypes.Structure):
    _fields_ = [("left", wt.LONG), ("top", wt.LONG), ("right", wt.LONG), ("bottom", wt.LONG)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG),
        ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


user32.GetWindowDC.argtypes = [wt.HWND]
user32.GetWindowDC.restype = ctypes.c_void_p
user32.ReleaseDC.argtypes = [wt.HWND, ctypes.c_void_p]
user32.ReleaseDC.restype = ctypes.c_int
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(RECT)]
user32.GetWindowRect.restype = wt.BOOL
user32.PrintWindow.argtypes = [wt.HWND, ctypes.c_void_p, wt.UINT]
user32.PrintWindow.restype = wt.BOOL

gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
gdi32.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = ctypes.c_void_p
gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
gdi32.SelectObject.restype = ctypes.c_void_p
gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
gdi32.DeleteObject.restype = wt.BOOL
gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
gdi32.DeleteDC.restype = wt.BOOL
gdi32.GetDIBits.argtypes = [
    ctypes.c_void_p, ctypes.c_void_p, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.UINT,
]
gdi32.GetDIBits.restype = ctypes.c_int

PW_RENDERFULLCONTENT = 0x00000002
DIB_RGB_COLORS = 0
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

SEED = [
    ("记事本", r"C:\Windows\System32\notepad.exe"),
    ("计算器", r"C:\Windows\System32\calc.exe"),
    ("画图", r"C:\Windows\System32\mspaint.exe"),
    ("命令提示符", r"C:\Windows\System32\cmd.exe"),
    ("资源管理器", r"C:\Windows\explorer.exe"),
    ("任务管理器", r"C:\Windows\System32\Taskmgr.exe"),
]


# ========== 数据准备 ==========

def prepare_data():
    if os.path.isdir(DATA):
        shutil.rmtree(DATA, ignore_errors=True)
    os.makedirs(DATA, exist_ok=True)

    items = [{
        "Id": f"seed{i:02d}",
        "Name": name,
        "TargetPath": path,
        "IconPath": path,
        "IconIndex": 0,
        "ZoneId": None,
        "X": None,
        "Y": None,
    } for i, (name, path) in enumerate(SEED)]

    with open(os.path.join(DATA, "items.json"), "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)

    # 480 逻辑宽 → 内容宽约 454 → 4 列；6 个图标正好两行
    settings = {
        "MainWindowLeft": 120.0,
        "MainWindowTop": 100.0,
        "MainWindowWidth": 480.0,
        "MainWindowHeight": 700.0,
        "Theme": "Light",
        "ZonesEnabled": False,
    }
    with open(os.path.join(DATA, "settings.json"), "w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)


def read_items():
    path = os.path.join(DATA, "items.json")
    for _ in range(20):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:  # noqa: BLE001
            time.sleep(0.05)
    return []


# ========== 窗口 / 截图 ==========

def windows_of(pid):
    found = []

    def cb(hwnd, _lparam):
        wpid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
        if wpid.value != pid or not user32.IsWindowVisible(hwnd):
            return True
        r = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        found.append((hwnd, (r.left, r.top, r.right, r.bottom)))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return found


def print_window(hwnd):
    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    if w <= 0 or h <= 0:
        return None

    hdc = user32.GetWindowDC(hwnd)
    memdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(memdc, bmp)
    user32.PrintWindow(hwnd, memdc, PW_RENDERFULLCONTENT)

    bmi = BITMAPINFO()
    bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = w
    bmi.bmiHeader.biHeight = -h
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32

    buf = ctypes.create_string_buffer(w * h * 4)
    got = gdi32.GetDIBits(memdc, bmp, 0, h, buf, ctypes.byref(bmi), DIB_RGB_COLORS)

    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(memdc)
    user32.ReleaseDC(hwnd, hdc)

    if not got:
        return None
    return Image.frombuffer("RGBA", (w, h), buf.raw, "raw", "BGRA", 0, 1).convert("RGB")


def shoot(hwnd, name):
    os.makedirs(SHOTS, exist_ok=True)
    img = print_window(hwnd)
    if img is None:
        print(f"  截图失败：{name}", flush=True)
        return None

    img.save(os.path.join(SHOTS, name))
    grayscale = img.convert("L")
    lo, hi = grayscale.getextrema()
    print(f"  截图 {name}  {img.size[0]}x{img.size[1]}  亮度 {lo}-{hi}", flush=True)
    return img


# ========== UIA ==========

def ui_snapshot(hwnd, max_depth=16):
    out = []

    def work():
        with auto.UIAutomationInitializerInThread():
            win = auto.ControlFromHandle(hwnd)

            def walk(node, depth):
                if depth > max_depth:
                    return
                try:
                    children = node.GetChildren()
                except Exception:  # noqa: BLE001
                    return
                for c in children:
                    try:
                        out.append((c.ControlTypeName, c.Name or "", c.BoundingRectangle))
                    except Exception:  # noqa: BLE001
                        continue
                    walk(c, depth + 1)

            walk(win, 0)

    th = threading.Thread(target=work, daemon=True)
    th.start()
    th.join(timeout=40)
    return out


def ui_cards(hwnd, names):
    """同名控件可能同时命中卡片和卡片里的标题文本，取面积最大的那个（卡片本体）。"""
    best = {}
    for _type, name, rect in ui_snapshot(hwnd):
        if name not in names:
            continue
        area = max(0, rect.right - rect.left) * max(0, rect.bottom - rect.top)
        if name not in best or area > best[name][0]:
            best[name] = (area, rect)
    return {name: rect for name, (area, rect) in best.items()}


def bring_to_front(hwnd):
    """Windows 有前台锁：单纯 SetForegroundWindow 常常被忽略（尤其是探针进程本身不在前台）。
    这里把自己的输入队列临时挂到当前前台线程上，再抢，成功率明显高。"""
    SW_RESTORE = 9
    user32.ShowWindow(hwnd, SW_RESTORE)

    fg = user32.GetForegroundWindow()
    tid_fg = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    tid_me = ctypes.windll.kernel32.GetCurrentThreadId()

    attached = False
    if tid_fg and tid_fg != tid_me:
        attached = bool(user32.AttachThreadInput(tid_me, tid_fg, True))

    try:
        user32.BringWindowToTop(hwnd)
        for _ in range(10):
            user32.SetForegroundWindow(hwnd)
            time.sleep(0.2)
            if user32.GetForegroundWindow() == hwnd:
                return True
        return False
    finally:
        if attached:
            user32.AttachThreadInput(tid_me, tid_fg, False)


# ========== 鼠标 ==========

def drag(from_xy, to_xy, shot_name=None, steps=26):
    user32.SetCursorPos(int(from_xy[0]), int(from_xy[1]))
    time.sleep(0.15)
    user32.mouse_event(0x0002, 0, 0, 0, 0)  # LEFTDOWN
    time.sleep(0.12)

    x0, y0 = from_xy
    x1, y1 = to_xy
    for i in range(1, steps + 1):
        t = i / steps
        user32.SetCursorPos(int(x0 + (x1 - x0) * t), int(y0 + (y1 - y0) * t))
        time.sleep(0.02)

        # 拖到约 1/5 时截一张：此时还没越过半格，幽灵应该留在原格、
        # 浮层应该跟着鼠标走在两格之间 —— 分离才能证明「拖的是副本，原位留的是占位」
        if shot_name and i == max(1, steps * 22 // 100):
            shoot(HWND[0], shot_name)

    time.sleep(0.32)
    user32.mouse_event(0x0004, 0, 0, 0, 0)  # LEFTUP
    time.sleep(0.5)


def center(rect):
    return ((rect.left + rect.right) / 2, (rect.top + rect.bottom) / 2)


def near(a, b, tolerance=4.0):
    return abs(a[0] - b[0]) <= tolerance and abs(a[1] - b[1]) <= tolerance


def wait_for_window(proc, timeout=24):
    for _ in range(int(timeout * 2)):
        time.sleep(0.5)
        cand = [w for w in windows_of(proc.pid) if (w[1][2] - w[1][0]) > 300]
        if cand:
            return cand[0][0]
    return None


HWND = [None]


def main():
    if not os.path.exists(EXE):
        print(f"找不到主程序：{EXE}", flush=True)
        return 2

    prepare_data()
    os.makedirs(SHOTS, exist_ok=True)

    env = dict(os.environ)
    env["PORTABLE_DESKTOP_DATA"] = DATA

    print(f"启动：{EXE}", flush=True)
    proc = subprocess.Popen([EXE], env=env)
    hwnd = wait_for_window(proc)
    if not hwnd:
        print("窗口没起来", flush=True)
        proc.kill()
        return 3
    HWND[0] = hwnd
    print(f"pid = {proc.pid}  hwnd = {hwnd}", flush=True)

    if not bring_to_front(hwnd):
        print("  警告：窗口没抢到前台，拖动可能被吃掉", flush=True)
    time.sleep(1.2)

    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    scale = (r.right - r.left) / 480.0
    print(f"窗口 {r.right - r.left}x{r.bottom - r.top}，DPI 缩放 {scale:g}", flush=True)

    # 热身点击：Windows 前台锁会把「激活窗口」的那一下吃掉，不热身的话第一次拖动经常无效
    user32.SetCursorPos(int(r.left + 50 * scale), int(r.bottom - 50 * scale))
    time.sleep(0.1)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.5)

    results = {}
    checks = {}

    shoot(hwnd, "50-classic-before.png")

    items = read_items()
    names = [i["Name"] for i in items]
    print("初始顺序：", names, flush=True)

    cards = ui_cards(hwnd, names)
    if len(cards) < len(names):
        print(f"只读到 {len(cards)} 张卡片：{sorted(cards)}", flush=True)
        proc.kill()
        return 4

    print("卡片中心：", {n: tuple(round(v) for v in center(cards[n])) for n in names}, flush=True)

    # ---------- 1. 拖第一个到第三个的位置：两者互换，第二个留在原地 ----------
    src, dst = names[0], names[2]
    target_cell = center(cards[dst])
    origin_cell = center(cards[src])
    middle_cell = center(cards[names[1]])
    print(f"1) 拖「{src}」到「{dst}」的格子：{origin_cell} -> {target_cell}", flush=True)
    drag(center(cards[src]), target_cell, shot_name="51-dragging.png")
    time.sleep(0.6)
    shoot(hwnd, "52-after-drop.png")

    order = [i["Name"] for i in read_items()]
    # 互换：names[2] 回到第一位，names[1] 原地不动（插入的话它会被挤到第一位）
    expected = [names[2], names[1], names[0], names[3], names[4], names[5]]
    checks["互换顺序正确"] = order == expected
    print(f"   顺序：{order}  期望：{expected}", flush=True)

    cards2 = ui_cards(hwnd, names)
    moved = center(cards2[src])
    checks["落点吸附到目标格"] = near(moved, target_cell)
    print(f"   「{src}」落点 {tuple(round(v) for v in moved)}，目标格 "
          f"{tuple(round(v) for v in target_cell)}，差 "
          f"{moved[0] - target_cell[0]:.1f}/{moved[1] - target_cell[1]:.1f}", flush=True)

    # 这是「互换」和「插入」唯一的视觉差别：中间那枚必须待在原格
    checks["中间图标没被挤走"] = near(center(cards2[names[1]]), middle_cell)
    checks["被换图标回到拖动前的位置"] = near(center(cards2[dst]), origin_cell)
    print(f"   中间「{names[1]}」{tuple(round(v) for v in center(cards2[names[1]]))}"
          f"（原 {tuple(round(v) for v in middle_cell)}）；"
          f"「{dst}」{tuple(round(v) for v in center(cards2[dst]))}"
          f"（原 {tuple(round(v) for v in origin_cell)}）", flush=True)

    results["step1"] = {
        "order": order,
        "moved": list(moved),
        "target": list(target_cell),
        "middle": list(center(cards2[names[1]])),
        "middle_before": list(middle_cell),
        "partner": list(center(cards2[dst])),
        "partner_before": list(origin_cell),
    }

    # ---------- 2. 偏移不到半格：仍落在目标格 ----------
    src = names[0]           # 当前 index 2
    anchor = names[1]        # 当前 index 1，拖到它的格子
    cards3 = ui_cards(hwnd, names)
    anchor_cell = center(cards3[anchor])
    half_less = (anchor_cell[0] + 40 * scale, anchor_cell[1] + 10 * scale)
    print(f"2) 偏移 40px（半格内）拖「{src}」到 index 1：{center(cards3[src])} -> {half_less}", flush=True)
    drag(center(cards3[src]), half_less)
    time.sleep(0.6)
    shoot(hwnd, "53-half-cell.png")

    order = [i["Name"] for i in read_items()]
    # 互换：src 占住 index 1，原来的 names[1] 换到 index 2
    expected = [names[2], names[0], names[1], names[3], names[4], names[5]]
    checks["半格内仍落在该格"] = order == expected
    print(f"   顺序：{order}  期望：{expected}", flush=True)

    cards4 = ui_cards(hwnd, names)
    moved = center(cards4[src])
    checks["半格偏移落点仍吸附"] = near(moved, anchor_cell)
    print(f"   「{src}」落点 {tuple(round(v) for v in moved)}，格点 "
          f"{tuple(round(v) for v in anchor_cell)}", flush=True)
    results["step2"] = {"order": order, "moved": list(moved), "grid": list(anchor_cell)}

    # ---------- 3. 偏移过半格：应进下一格 ----------
    # 注意基准是「当前所在格」而不是下一格：从 index 0 往右挪过半格，才应该进 index 1
    cards5 = ui_cards(hwnd, names)
    anchor_cell = center(cards5[src])
    half_more = (anchor_cell[0] + 62 * scale, anchor_cell[1] + 6 * scale)
    print(f"3) 偏移 62px（过半格）拖「{src}」：{center(cards5[src])} -> {half_more}", flush=True)
    drag(center(cards5[src]), half_more)
    time.sleep(0.6)
    shoot(hwnd, "54-past-half.png")

    order = [i["Name"] for i in read_items()]
    # 互换：src 与 index 2 上的 names[1] 对调
    expected = [names[2], names[1], names[0], names[3], names[4], names[5]]
    checks["过半格进下一格"] = order == expected
    print(f"   顺序：{order}  期望：{expected}", flush=True)

    cards6 = ui_cards(hwnd, names)
    moved = center(cards6[src])
    # 落点应该是 index 2 的格点，也就是拖动前「画图」的格子
    next_cell = center(cards5[names[1]])
    checks["过半格落点吸附"] = near(moved, next_cell)
    print(f"   「{src}」落点 {tuple(round(v) for v in moved)}，格点 "
          f"{tuple(round(v) for v in next_cell)}", flush=True)
    results["step3"] = {"order": order, "moved": list(moved), "grid": list(next_cell)}

    results["final_order"] = [i["Name"] for i in read_items()]
    results["checks"] = checks

    print("\n检查项：", flush=True)
    for key, value in checks.items():
        print(f"  {'✓' if value else '✗'} {key}", flush=True)

    with open(os.path.join(SHOTS, "classic_drag_result.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    user32.PostMessageW(hwnd, 0x0010, 0, 0)
    time.sleep(1.4)
    if proc.poll() is None:
        proc.kill()

    return 0 if all(checks.values()) else 6


if __name__ == "__main__":
    sys.exit(main())
