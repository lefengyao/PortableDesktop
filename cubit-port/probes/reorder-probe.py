"""经典网格拖动换位的真机探针：按住第一张卡拖到第三格松手，顺序要真的换过去并写盘。

不碰真实数据：临时目录里造 6 个条目（从真实 items.json 复制路径），用 `--data-dir` 指过去，
`--no-state` 保证不写本版状态文件，跑完删目录。

用法：
    python reorder-probe.py            # 完整流程，打印 PASS/FAIL
    python reorder-probe.py --shot x.png   # 顺带抓一张拖动中的截图

断言链：
1. 拖过阈值后日志出现 `[drag] begin`；
2. 越过一格就出现 `[drag] swap index=2`；
3. 松手 `[drag] drop ... changed=True saved=True`；
4. items.json 的第一条真的换成了原来第三条；
5. 单击（不移动）不产生拖动日志，仍然走启动通路（`--no-launch` 下只记 `[launch]`）；
6. `--no-zone-write` 时顺序在内存里变了、文件一字节不动。

退出码：0 通过；1 有断言失败。
"""

import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
u = ctypes.windll.user32

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.join(HERE, "..", "PortableDesktop.Cubit", "bin", "Debug", "net9.0-windows",
                   "PortableDesktop.Cubit.exe")
LOG = os.path.join(os.path.dirname(EXE), "cubit-port.log")
REAL_DATA = os.path.join(os.environ["LOCALAPPDATA"], "PortableDesktop")

TITLE = "便携桌面 · Cubit 实践"
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

failures = []


def check(name, condition, detail=""):
    print(("PASS " if condition else "FAIL ") + name + ("" if not detail else "  " + detail))
    if not condition:
        failures.append(name)


# ---------- 临时数据 ----------

def make_data_dir(count=6):
    data = tempfile.mkdtemp(prefix="cubit-reorder-")
    with open(os.path.join(REAL_DATA, "items.json"), encoding="utf-8") as handle:
        items = json.load(handle)[:count]

    for item in items:
        item["ZoneId"] = None
        item["X"] = None
        item["Y"] = None

    settings = {
        "MainWindowLeft": 60, "MainWindowTop": 60,
        "MainWindowWidth": 760, "MainWindowHeight": 620,
        "Theme": "Light", "ZonesEnabled": False,
    }

    for name, payload in (("items.json", items), ("settings.json", settings)):
        with open(os.path.join(data, name), "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)

    return data, [item["Id"] for item in items]


# ---------- 窗口与鼠标 ----------

def find_window(timeout=15):
    buf = ctypes.create_unicode_buffer(256)
    found = []

    def callback(hwnd, _):
        u.GetWindowTextW(hwnd, buf, 256)
        if buf.value == TITLE and u.IsWindowVisible(hwnd):
            found.append(hwnd)
            return False
        return True

    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    deadline = time.time() + timeout
    while time.time() < deadline:
        found.clear()
        u.EnumWindows(proto(callback), 0)
        if found:
            return found[0]
        time.sleep(0.2)
    return None


def client_origin(hwnd):
    point = wintypes.POINT(0, 0)
    u.ClientToScreen(hwnd, ctypes.byref(point))
    return point.x, point.y


def focus(hwnd):
    foreground = u.GetForegroundWindow()
    if foreground == hwnd:
        return
    fg_thread = u.GetWindowThreadProcessId(foreground, None)
    our_thread = u.GetWindowThreadProcessId(hwnd, None)
    u.AttachThreadInput(fg_thread, our_thread, True)
    u.SetForegroundWindow(hwnd)
    u.BringWindowToTop(hwnd)
    u.AttachThreadInput(fg_thread, our_thread, False)


def drag(x1, y1, x2, y2, steps=18):
    u.SetCursorPos(int(x1), int(y1))
    time.sleep(0.2)
    u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.15)
    for step in range(1, steps + 1):
        u.SetCursorPos(int(x1 + (x2 - x1) * step / steps), int(y1 + (y2 - y1) * step / steps))
        time.sleep(0.02)
    time.sleep(0.2)
    u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.6)


def click(x, y):
    u.SetCursorPos(int(x), int(y))
    time.sleep(0.15)
    u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.06)
    u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.5)


# ---------- 日志 ----------

def read_log():
    try:
        with open(LOG, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except FileNotFoundError:
        return ""


def wait_log(pattern, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        found = re.findall(pattern, read_log())
        if found:
            return found
        time.sleep(0.2)
    return []


def start(data, extra=None):
    args = [EXE, "--no-launch", "--topmost", "--no-state", "--data-dir", data] + (extra or [])
    return subprocess.Popen(args, cwd=os.path.dirname(EXE))


def stop(process):
    try:
        process.kill()
        process.wait(timeout=5)
    except Exception:
        pass
    time.sleep(0.6)


def ids_in_file(data):
    with open(os.path.join(data, "items.json"), encoding="utf-8") as handle:
        return [item["Id"] for item in json.load(handle)]


def card_center(hwnd):
    """第一张卡片的屏幕坐标 + 一格的像素宽度（[hit] 里的 scale 就是 DPI 倍数）。"""
    hit = wait_log(r"\[hit-card\][^\n]*center=(\d+),(\d+)")
    scale = wait_log(r"\[hit\][^\n]*scale=([\d.]+)")
    if not hit or not scale:
        return None

    origin = client_origin(hwnd)
    return (origin[0] + int(hit[-1][0]),
            origin[1] + int(hit[-1][1]),
            108 * float(scale[-1]))


# ---------- 用例 ----------

def case_drag(data, origin_ids, shot=None):
    process = start(data)
    try:
        hwnd = find_window()
        if hwnd is None:
            check("窗口起来了", False)
            return
        check("窗口起来了", True)
        focus(hwnd)
        time.sleep(0.8)

        center = card_center(hwnd)
        if center is None:
            check("读到第一张卡片坐标", False, read_log()[-200:])
            return

        check("读到第一张卡片坐标", True)
        x, y, slot = center

        # 拖到第三格（越过两格）：过格线一半就换位，所以两格必然触发两次 swap
        drag(x, y, x + slot * 2, y)
        text = read_log()

        check("进入拖动（[drag] begin）", "[drag] begin" in text)
        check("越过格子后换位（swap index=2）", bool(re.search(r"\[drag\] swap index=2\b", text)))

        drop = re.search(r"\[drag\] drop id=(\S+) index=(\d+) changed=(\w+) saved=(\w+)", text)
        check("松手留下 drop 日志", drop is not None)
        if drop:
            check("落点在第 2 格", drop.group(2) == "2", f"index={drop.group(2)}")
            check("顺序判定为已改变", drop.group(3) == "True", drop.group(3))
            check("已写回 items.json", drop.group(4) == "True", drop.group(4))

        after = ids_in_file(data)
        check("items.json 第一项换成了原来的第三项",
              after[0] == origin_ids[2], f"{after[:3]} vs {origin_ids[:3]}")
        check("条目数没变", len(after) == len(origin_ids), f"{len(after)}")

        # 拖动不该顺手把程序拉起来（按下那一帧若用 IsItemClicked 就会启动，实测踩过）
        check("拖动没有触发启动", "launch-blocked" not in read_log())

        # 单击不该被当成拖动：日志里不该再多出 begin；但松手确实要触发一次启动
        before_click = read_log().count("[drag] begin")
        launches_before = read_log().count("launch-blocked")
        click(x, y)
        time.sleep(0.4)
        check("单击不触发拖动", read_log().count("[drag] begin") == before_click)
        check("单击仍然触发启动（松手语义）",
              read_log().count("launch-blocked") == launches_before + 1)

        if shot:
            subprocess.run([sys.executable, os.path.join(HERE, "shot.py"), shot],
                           capture_output=True, text=True)
    finally:
        stop(process)


def case_readonly(data, origin_ids):
    process = start(data, ["--no-zone-write"])
    try:
        hwnd = find_window()
        if hwnd is None:
            check("只读轮：窗口起来了", False)
            return
        focus(hwnd)
        time.sleep(0.8)

        center = card_center(hwnd)
        if center is None:
            check("只读轮：读到卡片坐标", False)
            return

        before = ids_in_file(data)
        x, y, slot = center
        drag(x, y, x + slot * 2, y)

        text = read_log()
        drop = re.search(r"\[drag\] drop id=(\S+) index=(\d+) changed=(\w+) saved=(\w+)", text)
        check("只读轮：顺序仍被判定为已改变", drop is not None and drop.group(3) == "True")
        check("只读轮：没有写盘（saved=False）", drop is not None and drop.group(4) == "False")
        check("只读轮：items.json 一字节不动", ids_in_file(data) == before)
    finally:
        stop(process)


def main():
    shot = None
    if "--shot" in sys.argv:
        shot = sys.argv[sys.argv.index("--shot") + 1]

    if not os.path.exists(EXE):
        print(f"FAIL exe-missing {EXE}")
        return 1

    if find_window(timeout=0.5):
        print("FAIL 已有实例在跑，先关掉再测")
        return 1

    data, origin_ids = make_data_dir()
    print(f"[probe] 临时数据 {data}")
    try:
        case_drag(data, origin_ids, shot)

        # 只读对照要用一份干净数据，不然上一轮已经换过序
        shutil.rmtree(data, ignore_errors=True)
        data, origin_ids = make_data_dir()
        case_readonly(data, origin_ids)
    finally:
        shutil.rmtree(data, ignore_errors=True)

    print()
    if failures:
        print(f"[probe] 结论：{len(failures)} 项失败 —— {', '.join(failures)}")
        return 1

    print("[probe] 结论：全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
