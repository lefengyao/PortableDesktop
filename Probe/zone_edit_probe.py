"""分区「编辑模式 + 四角缩放」的实机探针。

验证四件事（全部用隔离数据目录，不碰真实数据）：
1. 点工具条「编辑」能进编辑模式，按钮变成「完成」；
2. 拖右下角：分区宽高真的变大（这是「分区大小改不了」的回归项）；
3. 拖左上角：X/Y 变大、宽高变小，右下角保持不动；
4. 点「完成」退出后，拖标题栏不再移动分区（非编辑模式锁住，防止拖图标时手滑）。

用法：python -u Probe/zone_edit_probe.py
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from zone_mode_probe import EXE, RECT, shoot, ui_snapshot, user32  # noqa: E402

DATA = os.path.join(PROJECT, ".workbuddy", "tmp", "zone-edit-probe", "data")
SHOTS = os.path.join(HERE, "shots")

WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)


def windows_of(pid):
    """必须用本模块自己的实现：classic_drag_probe 会把它那份 RECT 写进
    GetWindowRect.argtypes，和 zone_mode_probe 的 RECT 不是同一个类，混用会抛参数类型错误。"""
    found = []

    def cb(hwnd, _lparam):
        wpid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
        if wpid.value != pid or not user32.IsWindowVisible(hwnd):
            return True
        r = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        found.append((hwnd, (r.left, r.top, r.right, r.bottom)))
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return found


def bring_to_front(hwnd):
    """Windows 前台锁：把输入队列临时挂到当前前台线程再抢，否则 SetForegroundWindow 常被忽略。"""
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

ZONE_NAME = "工作区"
ZONE_X, ZONE_Y, ZONE_W, ZONE_H = 24.0, 24.0, 244.0, 236.0

SEED = [
    ("记事本", r"C:\Windows\System32\notepad.exe"),
    ("计算器", r"C:\Windows\System32\calc.exe"),
]


# ========== 数据 ==========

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
        "ZoneId": "z1",
        "X": (i % 2) * 108.0,
        "Y": (i // 2) * 120.0,
    } for i, (name, path) in enumerate(SEED)]

    zones = [{
        "Id": "z1",
        "Name": ZONE_NAME,
        "X": ZONE_X,
        "Y": ZONE_Y,
        "Width": ZONE_W,
        "Height": ZONE_H,
    }]

    settings = {
        "MainWindowLeft": 120.0,
        "MainWindowTop": 80.0,
        "MainWindowWidth": 480.0,
        "MainWindowHeight": 700.0,
        "Theme": "Light",
        "ZonesEnabled": True,
    }

    for name, payload in (("items.json", items), ("zones.json", zones), ("settings.json", settings)):
        with open(os.path.join(DATA, name), "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)


def read_json(name):
    """必须读本探针自己的数据目录：直接复用别的探针的 read_json 会读错目录（踩过）。"""
    path = os.path.join(DATA, name)
    for _ in range(20):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:  # noqa: BLE001
            time.sleep(0.05)
    return []


def only_zone():
    zones = read_json("zones.json") or []
    return zones[0] if zones else None


# ========== UIA ==========

def find_zone_rect(hwnd):
    """取名为「工作区」的所有节点里面积最大的那个 —— 就是 ZonePanel 本体（标题文字小得多）。"""
    best = None
    for _type, name, rc in ui_snapshot(hwnd):
        if name.strip() != ZONE_NAME:
            continue
        w = max(0, rc.right - rc.left)
        h = max(0, rc.bottom - rc.top)
        if w < 120 or h < 100:
            continue
        if best is None or w * h > best[0]:
            best = (w * h, (rc.left, rc.top, rc.right, rc.bottom))
    return None if best is None else best[1]


def find_button(hwnd, keyword, win):
    best = None
    for _type, name, rc in ui_snapshot(hwnd):
        if keyword not in name:
            continue
        left, top, right, bottom = rc.left, rc.top, rc.right, rc.bottom
        if left < win.left or top < win.top or right > win.right or bottom > win.bottom:
            continue
        if right - left < 24 or bottom - top < 12:
            continue
        if best is None or top < best[0]:
            best = (top, (left, top, right, bottom))
    return None if best is None else best[1]


# ========== 鼠标 ==========

def click(point):
    user32.SetCursorPos(int(point[0]), int(point[1]))
    time.sleep(0.12)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.06)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.45)


def drag(from_xy, to_xy, steps=24, settle=0.6):
    user32.SetCursorPos(int(from_xy[0]), int(from_xy[1]))
    time.sleep(0.18)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.12)

    x0, y0 = from_xy
    x1, y1 = to_xy
    for i in range(1, steps + 1):
        t = i / steps
        user32.SetCursorPos(int(x0 + (x1 - x0) * t), int(y0 + (y1 - y0) * t))
        time.sleep(0.016)

    time.sleep(0.15)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(settle)


def near(a, b, tolerance):
    return abs(a - b) <= tolerance


# ========== 主流程 ==========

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

    hwnd = None
    for _ in range(48):
        time.sleep(0.5)
        cand = [w for w in windows_of(proc.pid) if (w[1][2] - w[1][0]) > 300]
        if cand:
            hwnd = cand[0][0]
            break

    if not hwnd:
        print("窗口没起来", flush=True)
        proc.kill()
        return 3

    print(f"pid = {proc.pid}  hwnd = {hwnd}", flush=True)
    if not bring_to_front(hwnd):
        print("  警告：窗口没抢到前台", flush=True)
    time.sleep(1.4)

    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    scale = (r.right - r.left) / 480.0
    print(f"窗口 {r.right - r.left}x{r.bottom - r.top}，DPI 缩放 {scale:g}", flush=True)

    # 热身：激活窗口的那一下常被前台锁吃掉
    click((r.left + 40 * scale, r.bottom - 40 * scale))

    results = {}
    checks = {}

    shoot(hwnd, "60-edit-before.png")

    # ---------- 1. 进入编辑模式 ----------
    button = find_button(hwnd, "编辑", r)
    if button is None:
        print("找不到「编辑」按钮", flush=True)
        proc.kill()
        return 4

    print(f"点「编辑」：{button}", flush=True)
    click(((button[0] + button[2]) / 2, (button[1] + button[3]) / 2))
    time.sleep(0.9)
    shoot(hwnd, "61-edit-on.png")

    done = find_button(hwnd, "完成", r)
    checks["进入编辑模式（按钮变「完成」）"] = done is not None
    print(f"  「完成」按钮：{done}", flush=True)
    results["step1"] = {"done_button": list(done) if done else None}

    zone = only_zone()
    before = dict(zone) if zone else None
    rect = find_zone_rect(hwnd)
    print(f"  分区数据 {before}", flush=True)
    print(f"  分区矩形 {rect}", flush=True)

    if before is None or rect is None:
        print("读不到分区", flush=True)
        proc.kill()
        return 5

    # ---------- 2. 拖右下角：宽高变大（并且能超过视口宽度） ----------
    # 手柄中心在角内 5 逻辑像素（GripSE 的 Margin=-5，20px 宽 → 中心在角内 5px）
    inset = 5 * scale
    se = (rect[2] - inset, rect[3] - inset)
    grow = 300 * scale
    print(f"2) 拖右下角 {tuple(round(v) for v in se)} 右下移 {grow:g}px", flush=True)
    drag(se, (se[0] + grow, se[1] + grow))

    after = only_zone()
    print(f"  拖后 {after}", flush=True)
    checks["右下角拖动能改大"] = (
        after is not None
        and after["Width"] > before["Width"] + 20
        and after["Height"] > before["Height"] + 20
    )
    checks["右下角拖动位置不动"] = (
        after is not None
        and near(after["X"], before["X"], 1.5)
        and near(after["Y"], before["Y"], 1.5)
    )
    # 窗口内容宽约 480，分区被拉到比视口还宽 → 说明「铺满视口就拉不动」的死锁已经解开
    checks["拉大可以超出视口"] = after is not None and after["Width"] > 480
    results["step2"] = {"before": before, "after": after}
    shoot(hwnd, "62-se-grow.png")

    middle = dict(after) if after else before

    # ---------- 3. 拖左上角：X/Y 变大、宽高变小、右下角不动 ----------
    rect2 = find_zone_rect(hwnd)
    print(f"  新矩形 {rect2}", flush=True)
    nw = (rect2[0] + inset, rect2[1] + inset)
    shift = 30 * scale
    print(f"3) 拖左上角 {tuple(round(v) for v in nw)} 右下移 {shift:g}px", flush=True)
    drag(nw, (nw[0] + shift, nw[1] + shift))

    final = only_zone()
    print(f"  拖后 {final}", flush=True)
    checks["左上角拖动改位置"] = (
        final is not None
        and final["X"] > middle["X"] + 10
        and final["Y"] > middle["Y"] + 10
    )
    checks["左上角拖动改大小"] = (
        final is not None
        and final["Width"] < middle["Width"] - 10
        and final["Height"] < middle["Height"] - 10
    )
    checks["右下角保持不动"] = (
        final is not None
        and near(final["X"] + final["Width"], middle["X"] + middle["Width"], 2.0)
        and near(final["Y"] + final["Height"], middle["Y"] + middle["Height"], 2.0)
    )
    results["step3"] = {"before": middle, "after": final}
    shoot(hwnd, "63-nw-shrink.png")

    # ---------- 4. 点「完成」，再拖标题：分区不该再动 ----------
    done = find_button(hwnd, "完成", r)
    if done is not None:
        print("点「完成」", flush=True)
        click(((done[0] + done[2]) / 2, (done[1] + done[3]) / 2))
        time.sleep(0.8)

    shoot(hwnd, "64-edit-off.png")

    locked_before = only_zone()
    zone_rect = find_zone_rect(hwnd)
    if zone_rect:
        # 标题栏竖向中心 = 分区顶 + 16 逻辑像素
        title = (zone_rect[0] + 60 * scale, zone_rect[1] + 16 * scale)
        print(f"4) 非编辑模式拖标题 {tuple(round(v) for v in title)}", flush=True)
        drag(title, (title[0] + 80 * scale, title[1] + 80 * scale))

    locked_after = only_zone()
    print(f"  拖后 {locked_after}", flush=True)
    checks["非编辑模式分区锁定"] = (
        locked_before is not None and locked_after is not None
        and near(locked_after["X"], locked_before["X"], 1.0)
        and near(locked_after["Y"], locked_before["Y"], 1.0)
    )
    results["step4"] = {"before": locked_before, "after": locked_after}

    results["checks"] = checks
    print("\n检查项：", flush=True)
    for key, value in checks.items():
        print(f"  {'✓' if value else '✗'} {key}", flush=True)

    with open(os.path.join(SHOTS, "zone_edit_result.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    user32.PostMessageW(hwnd, 0x0010, 0, 0)
    time.sleep(1.4)
    if proc.poll() is None:
        proc.kill()

    return 0 if all(checks.values()) else 6


if __name__ == "__main__":
    sys.exit(main())
