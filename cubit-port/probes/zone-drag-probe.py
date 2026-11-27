"""分区视图里拖动卡片：同区互换、跨区移动、拖到空白处不写盘。

不碰真实数据：临时目录里造 6 个条目 + 2 个分区，把程序指过去（`--data-dir`）。
条目路径从真实 items.json 前 6 条只读复制，坐标与归属全部重排成可预期的样子：

    分区 A（3 列 × 2 行）    分区 B（2 列 × 3 行）
    a1 a2 a3                b1 b2
    a4

用法：
    python zone-drag-probe.py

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
DOWN, UP = 0x0002, 0x0004

failures = []


def check(name, condition, detail=""):
    print(("PASS " if condition else "FAIL ") + name + ("" if not detail else "  " + detail))
    if not condition:
        failures.append(name)


def make_data_dir():
    data = tempfile.mkdtemp(prefix="cubit-zdrag-")
    with open(os.path.join(REAL_DATA, "items.json"), encoding="utf-8") as handle:
        items = json.load(handle)[:6]

    slots = [("zone-a", 0, 0), ("zone-a", 108, 0), ("zone-a", 216, 0),
             ("zone-a", 0, 120), ("zone-b", 0, 0), ("zone-b", 108, 0)]
    for item, (zone, x, y) in zip(items, slots):
        item["ZoneId"] = zone
        item["X"] = float(x)
        item["Y"] = float(y)

    zones = [
        {"Id": "zone-a", "Name": "分区 A", "X": 12, "Y": 12, "Width": 340, "Height": 300},
        {"Id": "zone-b", "Name": "分区 B", "X": 420, "Y": 12, "Width": 240, "Height": 400},
    ]
    settings = {
        "MainWindowLeft": 60, "MainWindowTop": 60,
        "MainWindowWidth": 800, "MainWindowHeight": 700,
        "Theme": "Light", "ZonesEnabled": True,
    }

    for name, payload in (("items.json", items), ("zones.json", zones), ("settings.json", settings)):
        with open(os.path.join(data, name), "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)

    return data, [item["Id"] for item in items]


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
    if u.GetForegroundWindow() == hwnd:
        return
    fg = u.GetWindowThreadProcessId(u.GetForegroundWindow(), None)
    ours = u.GetWindowThreadProcessId(hwnd, None)
    u.AttachThreadInput(fg, ours, True)
    u.SetForegroundWindow(hwnd)
    u.BringWindowToTop(hwnd)
    u.AttachThreadInput(fg, ours, False)


def drag(x1, y1, x2, y2, steps=16):
    u.SetCursorPos(int(x1), int(y1))
    time.sleep(0.25)
    u.mouse_event(DOWN, 0, 0, 0, 0)
    time.sleep(0.15)
    for step in range(1, steps + 1):
        u.SetCursorPos(int(x1 + (x2 - x1) * step / steps), int(y1 + (y2 - y1) * step / steps))
        time.sleep(0.025)
    time.sleep(0.2)
    u.mouse_event(UP, 0, 0, 0, 0)
    time.sleep(0.7)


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


def zone_rects():
    """分区几何（客户区坐标）：id -> (x, y, w, h)。"""
    rects = {}
    for line in read_log().splitlines():
        match = re.search(
            r"\[zone-screen\] id=(\S+) name=(.+?) rect=(\d+),(\d+),(\d+),(\d+)", line)
        if match:
            rects[match.group(1)] = tuple(int(match.group(i)) for i in range(3, 7))
    return rects


def load_items(data):
    with open(os.path.join(data, "items.json"), encoding="utf-8") as handle:
        return json.load(handle)


def main():
    data, ids = make_data_dir()
    process = subprocess.Popen(
        [EXE, "--no-launch", "--topmost", "--no-state", "--zones", "--data-dir", data],
        cwd=os.path.dirname(EXE))

    try:
        hwnd = find_window()
        if not hwnd:
            check("找到窗口", False)
            return 1
        focus(hwnd)
        time.sleep(1.2)

        rects = wait_log(r"\[zone-screen\]") and zone_rects()
        if not rects or "zone-a" not in rects or "zone-b" not in rects:
            check("读到两个分区", False, str(rects))
            return 1
        check("读到两个分区", True, str(rects))

        scale_match = re.findall(r"\[hit\][^\n]*scale=([\d.]+)", read_log())
        scale = float(scale_match[-1]) if scale_match else 2.0
        origin = client_origin(hwnd)

        def card_center(zone, col, row):
            """图标区第 (col,row) 格的卡片中心（屏幕坐标）。"""
            zx, zy, _, _ = rects[zone]
            return (origin[0] + zx + int((4 + col * 108 + 49) * scale),
                    origin[1] + zy + int((32 + 4 + row * 120 + 55) * scale))

        # 1) 同区互换：a1 拖到 a3 的位置，a3 应该回到 a1
        before = {item["Id"]: (item.get("X"), item.get("Y")) for item in load_items(data)}
        x1, y1 = card_center("zone-a", 0, 0)
        x2, y2 = card_center("zone-a", 2, 0)
        drag(x1, y1, x2, y2)

        text = read_log()
        check("日志有 begin", f"[zone-drag] begin id={ids[0]}" in text)
        check("日志有 drop", f"[zone-drag] drop id={ids[0]}" in text)

        items = {item["Id"]: item for item in load_items(data)}
        moved = (items[ids[0]].get("X"), items[ids[0]].get("Y"))
        displaced = (items[ids[2]].get("X"), items[ids[2]].get("Y"))
        check("被拖的落在第 3 格", moved == (216.0, 0.0), f"{moved}")
        check("原来那枚回到第 1 格", displaced == before[ids[0]], f"{displaced} vs {before[ids[0]]}")

        # 2) 跨区移动：a4 拖到分区 B 的 (108,120) 空格
        bx, by = card_center("zone-b", 1, 1)
        x1, y1 = card_center("zone-a", 0, 1)
        drag(x1, y1, bx, by)
        items = {item["Id"]: item for item in load_items(data)}
        relocated = items[ids[3]]
        check("跨区后归属改为 B", relocated.get("ZoneId") == "zone-b", str(relocated.get("ZoneId")))
        check("跨区后落在 (108,120)", (relocated.get("X"), relocated.get("Y")) == (108.0, 120.0),
              f"{(relocated.get('X'), relocated.get('Y'))}")

        # 3) 拖到分区外的空白处松手：不写盘、坐标不变
        snapshot = json.dumps(load_items(data), sort_keys=True, ensure_ascii=False)
        x1, y1 = card_center("zone-a", 1, 0)
        # 分区 B 右侧的空白：仍在窗口内（否则收不到松手事件），但不在任何分区矩形里
        blank_x = origin[0] + rects["zone-b"][0] + 560
        blank_y = origin[1] + rects["zone-b"][1] + 100
        drag(x1, y1, blank_x, blank_y)
        after = json.dumps(load_items(data), sort_keys=True, ensure_ascii=False)
        check("拖到空白处不写盘", snapshot == after)
        check("拖到空白处标记取消", "[zone-drag] drop cancelled" in read_log())

        # 4) 拖动不该顺手启动（--no-launch 下任何启动都会留下 launch-blocked）
        check("拖动没有触发启动", "launch-blocked" not in read_log())

        # 5) 单击仍然要启动（松手语义）
        before_clicks = read_log().count("launch-blocked")
        cx, cy = card_center("zone-b", 0, 0)
        u.SetCursorPos(cx, cy)
        time.sleep(0.2)
        u.mouse_event(DOWN, 0, 0, 0, 0)
        time.sleep(0.06)
        u.mouse_event(UP, 0, 0, 0, 0)
        time.sleep(0.6)
        check("单击仍然触发启动", read_log().count("launch-blocked") == before_clicks + 1)
    finally:
        process.kill()
        process.wait(timeout=5)
        time.sleep(0.4)
        shutil.rmtree(data, ignore_errors=True)

    print()
    if failures:
        print(f"[probe] 结论：{len(failures)} 项失败 -> " + "，".join(failures))
        return 1
    print("[probe] 结论：全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
