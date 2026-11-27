"""分区模式的实机探针：隔离数据目录启动主程序，切到「分区」、新建分区、拖动图标，
每一步截图并回读 items.json / zones.json 断言结果。

关键前提：用环境变量 PORTABLE_DESKTOP_DATA 指到工作区内的临时目录，
**绝不碰老板真实的 %LocalAppData%\\PortableDesktop**。

用法：python -u Probe/zone_mode_probe.py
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
DATA = os.path.join(PROJECT, ".workbuddy", "tmp", "zone-probe", "data")
SHOTS = os.path.join(HERE, "shots")

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32


class RECT(ctypes.Structure):
    _fields_ = [("left", wt.LONG), ("top", wt.LONG), ("right", wt.LONG), ("bottom", wt.LONG)]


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
    ctypes.c_void_p, ctypes.c_void_p, wt.UINT, wt.UINT,
    ctypes.c_void_p, ctypes.c_void_p, wt.UINT,
]
gdi32.GetDIBits.restype = ctypes.c_int

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:  # noqa: BLE001
    user32.SetProcessDPIAware()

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
    ("写字板", r"C:\Windows\System32\write.exe"),
    ("控制面板", r"C:\Windows\System32\control.exe"),
]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG),
        ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]


def prepare_data():
    if os.path.isdir(DATA):
        shutil.rmtree(DATA, ignore_errors=True)
    os.makedirs(DATA, exist_ok=True)

    items = []
    for i, (name, path) in enumerate(SEED):
        items.append({
            "Id": f"seed{i:02d}",
            "Name": name,
            "TargetPath": path,
            "IconPath": path,
            "IconIndex": 0,
            "ZoneId": None,
            "X": None,
            "Y": None,
        })

    with open(os.path.join(DATA, "items.json"), "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)

    settings = {
        "MainWindowLeft": 120.0,
        "MainWindowTop": 120.0,
        "MainWindowWidth": 480.0,
        "MainWindowHeight": 720.0,
        "Theme": "Light",
        "ZonesEnabled": False,
    }
    with open(os.path.join(DATA, "settings.json"), "w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)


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


def print_window(hwnd, path):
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
    img = print_window(hwnd, os.path.join(SHOTS, name))
    if img is None:
        print(f"  截图失败：{name}", flush=True)
        return None

    path = os.path.join(SHOTS, name)
    img.save(path)
    grayscale = img.convert("L")
    lo, hi = grayscale.getextrema()
    print(f"  截图 {name}  {img.size[0]}x{img.size[1]}  亮度范围 {lo}-{hi}", flush=True)
    return img


def ui_snapshot(hwnd, max_depth=16):
    """递归读出窗口里所有可访问控件（名称 + 控件类型 + 矩形）。"""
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
    th.join(timeout=60)
    return out


def find_control(hwnd, name, control_type=None):
    hit = {"ctrl": None}

    def work():
        with auto.UIAutomationInitializerInThread():
            win = auto.ControlFromHandle(hwnd)
            stack = [win]
            while stack:
                node = stack.pop()
                try:
                    for c in node.GetChildren():
                        if (c.Name or "") == name and (control_type is None or c.ControlTypeName == control_type):
                            hit["ctrl"] = c
                            return
                        stack.append(c)
                except Exception:  # noqa: BLE001
                    continue

    th = threading.Thread(target=work, daemon=True)
    th.start()
    th.join(timeout=45)
    return hit["ctrl"]


def activate(ctrl):
    """真实鼠标点击。

    ToggleButton 的 IsChecked 变化不会触发 WPF 的 Click 事件，
    所以这里必须走鼠标（之前用 TogglePattern 只改状态、界面没切换）。
    另外不用 uiautomation 的 ctrl.Click：它内部会再做一次 DPI 换算，
    在 200% 缩放下落点会偏掉（真踩过，点了没反应）。
    """
    r = ctrl.BoundingRectangle
    cx = (r.left + r.right) // 2
    cy = (r.top + r.bottom) // 2
    print(f"  activate: {ctrl.ControlTypeName} {ctrl.Name!r} rect=({r.left},{r.top},{r.right},{r.bottom}) "
          f"click=({int(cx)},{int(cy)})", flush=True)

    # 点击前把顶层窗口拉到前台：不激活的话第一次点击会被 Windows 吃掉
    try:
        top = ctrl.GetTopLevelControl()
        if top is not None and top.NativeWindowHandle:
            fg_before = user32.GetForegroundWindow()
            user32.SetForegroundWindow(top.NativeWindowHandle)
            time.sleep(0.3)
            print(f"  fg: {fg_before} -> {user32.GetForegroundWindow()} "
                  f"(target {top.NativeWindowHandle})", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"  前置失败：{exc}", flush=True)

    user32.SetCursorPos(int(cx), int(cy))
    time.sleep(0.15)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.06)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.35)
    return "click"


def drag(from_xy, to_xy, steps=24):
    """用 SendInput 走一段真实鼠标轨迹：按下 -> 移动 -> 抬起。"""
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

    time.sleep(0.12)
    user32.mouse_event(0x0004, 0, 0, 0, 0)  # LEFTUP
    time.sleep(0.35)


def click_point(point):
    user32.SetCursorPos(int(point[0]), int(point[1]))
    time.sleep(0.12)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.06)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.5)


def enter_edit_mode(hwnd):
    """分区的位置/大小只在编辑模式下可改，拖分区前必须先点「编辑」。"""
    ctrl = find_control(hwnd, "编辑")
    if ctrl is None:
        print("  找不到「编辑」按钮", flush=True)
        return False

    tr = ctrl.BoundingRectangle
    print(f"  点「编辑」：{((tr.left + tr.right) / 2, (tr.top + tr.bottom) / 2)}", flush=True)
    click_point(((tr.left + tr.right) / 2, (tr.top + tr.bottom) / 2))
    time.sleep(0.7)

    if find_control(hwnd, "完成") is None:
        print("  编辑模式没进去（没看到「完成」）", flush=True)
        return False

    print("  已进入编辑模式", flush=True)
    return True


def read_json(name):
    path = os.path.join(DATA, name)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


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
    print(f"pid = {proc.pid}，数据目录 {DATA}", flush=True)

    hwnd = None
    for _ in range(40):
        time.sleep(0.5)
        cand = [w for w in windows_of(proc.pid) if (w[1][2] - w[1][0]) > 300]
        if cand:
            hwnd = cand[0][0]
            break

    if not hwnd:
        print("窗口没起来——启动即失败（看事件日志/异常输出）", flush=True)
        proc.kill()
        return 3

    print(f"拿到窗口 hwnd={hwnd}", flush=True)
    user32.SetForegroundWindow(hwnd)
    time.sleep(1.2)

    results = {}

    shoot(hwnd, "01-classic.png")

    # 切到分区模式
    toggle = find_control(hwnd, "分区")
    if toggle is None:
        print("找不到「分区」切换按钮，UI 树如下：", flush=True)
        for t in ui_snapshot(hwnd):
            print("   ", t[:2], flush=True)
        proc.kill()
        return 4

    print(f"点「分区」：{activate(toggle)}", flush=True)
    time.sleep(1.2)

    # 自动化里 SetForegroundWindow 可能被前台锁拒绝，第一下点击只用来激活窗口。
    # 用 settings 判定是否真的切过去了，没切过再点一次（不能盲点：盲点会切回图标）。
    if (read_json("settings.json") or {}).get("ZonesEnabled") is not True:
        print("  第一次点击没切过去，重试一次", flush=True)
        activate(toggle)
        time.sleep(1.2)

    shoot(hwnd, "02-zone-mode.png")

    zones = read_json("zones.json")
    results["auto_zone"] = zones
    print(f"zones.json = {zones}", flush=True)

    # 再新建一个分区
    add = find_control(hwnd, "新建")
    if add is not None:
        print(f"点「新建」：{activate(add)}", flush=True)
        time.sleep(0.9)
        shoot(hwnd, "03-two-zones.png")
        zones = read_json("zones.json")
        results["zones_after_add"] = zones
        print(f"新建后 zones.json = {zones}", flush=True)

        # 重命名：用 UIA 的 ValuePattern 直接写，绕开中文输入法
        editor = find_control(hwnd, "", control_type="EditControl")
        if editor is not None:
            try:
                editor.SetFocus()
                editor.GetValuePattern().SetValue("工作")
                auto.SendKeys("{Enter}", waitTime=0.05)
                time.sleep(0.5)
                shoot(hwnd, "04-renamed.png")
            except Exception as exc:  # noqa: BLE001
                print(f"  重命名失败：{exc}", flush=True)
        results["zones_after_rename"] = read_json("zones.json")

    items = read_json("items.json") or []
    print("items 归属：", [(i["Name"], i.get("ZoneId"), i.get("X"), i.get("Y")) for i in items], flush=True)
    results["items"] = items

    # 拖一个图标到另一个分区：源点取 UIA 给的卡片矩形，目标点取目标分区标题下方
    zones = read_json("zones.json") or []
    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    scale = (r.right - r.left) / 480.0
    print(f"窗口物理宽度 {r.right - r.left}，DPI 缩放 {scale:g}", flush=True)

    card_names = [x[0] for x in SEED]
    cards = [(n, rect) for t, n, rect in ui_snapshot(hwnd) if n in card_names]
    print("可拖卡片：", [(n, (rc.left, rc.top)) for n, rc in cards][:8], flush=True)

    if cards and len(zones) >= 2:
        src_name, src = cards[0]
        src_pt = ((src.left + src.right) / 2, (src.top + src.bottom) / 2)

        target_zone = zones[-1]
        title = find_control(hwnd, target_zone["Name"])
        if title is None:
            print(f"  找不到分区标题「{target_zone['Name']}」", flush=True)
        else:
            tr = title.BoundingRectangle
            dst_pt = ((tr.left + tr.right) / 2, tr.bottom + 34 * scale)
            print(f"拖「{src_name}」：{src_pt} -> {dst_pt}", flush=True)
            drag(src_pt, dst_pt)
            time.sleep(0.6)
            shoot(hwnd, "05-after-drag.png")
            results["items_after_drag"] = read_json("items.json")

    # 拖动分区标题，验证分区位置可自由移动（要先切到编辑模式）
    zones = read_json("zones.json") or []
    if len(zones) >= 2 and enter_edit_mode(hwnd):
        target_zone = [z for z in zones if z["Name"] != zones[0]["Name"]][-1]
        # 必须限定 ControlTypeName="Text"：分区本体也带同样的自动化名称，
        # 不限定会拿到整个分区矩形，落点跑到分区中间，拖动就完全不生效
        title = find_control(hwnd, target_zone["Name"], "Text")
        if title is not None:
            tr = title.BoundingRectangle
            from_pt = ((tr.left + tr.right) / 2, (tr.top + tr.bottom) / 2)
            to_pt = (from_pt[0] + 90 * scale, from_pt[1] + 140 * scale)
            print(f"拖分区「{target_zone['Name']}」：{from_pt} -> {to_pt}", flush=True)
            drag(from_pt, to_pt)
            time.sleep(0.5)
            shoot(hwnd, "06-zone-moved.png")
            moved = read_json("zones.json")
            results["zones_after_move"] = moved
            print("移动后 zones.json =", moved, flush=True)

    results["settings"] = read_json("settings.json")

    with open(os.path.join(SHOTS, "result.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    print("关闭窗口", flush=True)
    user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
    time.sleep(1.8)
    if proc.poll() is None:
        print("进程没退出，强制结束", flush=True)
        proc.kill()
        return 5

    # 重启一次，验证「分区模式 + 布局」都被记住
    print("重新启动验证持久化……", flush=True)
    proc = subprocess.Popen([EXE], env=env)
    hwnd = None
    for _ in range(40):
        time.sleep(0.5)
        cand = [w for w in windows_of(proc.pid) if (w[1][2] - w[1][0]) > 300]
        if cand:
            hwnd = cand[0][0]
            break

    if not hwnd:
        print("重启后窗口没起来", flush=True)
        proc.kill()
        return 6

    user32.SetForegroundWindow(hwnd)
    time.sleep(1.5)
    shoot(hwnd, "07-restart.png")

    names = {n for t, n, r in ui_snapshot(hwnd)}
    print("重启后 UI 里的分区/图标：", sorted(x for x in names if x.startswith("分区") or x == "工作"), flush=True)
    results["restart_settings"] = read_json("settings.json")
    results["restart_items"] = read_json("items.json")

    with open(os.path.join(SHOTS, "result.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    user32.PostMessageW(hwnd, 0x0010, 0, 0)
    time.sleep(1.2)
    if proc.poll() is None:
        proc.kill()

    return 0


if __name__ == "__main__":
    sys.exit(main())
