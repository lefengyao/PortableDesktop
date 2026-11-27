"""分区视图的真机探针：拖动标题栏移动分区、拖右下角缩放，并核对与邻居不重叠。

不碰真实数据目录：脚本在临时目录里造 5 个条目 + 2 个分区，把程序指过去
（`--data-dir`），跑完删掉；`--no-state` 保证不写本版状态文件。条目路径来自真实 items.json 的前 5 条，只读复制。

用法：
    python zone-probe.py            # 跑完整流程，打印 PASS/FAIL
    python zone-probe.py --shot x.png   # 顺带抓一张分区视图截图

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

def make_data_dir():
    data = tempfile.mkdtemp(prefix="cubit-zone-")
    with open(os.path.join(REAL_DATA, "items.json"), encoding="utf-8") as handle:
        items = json.load(handle)[:5]

    for index, item in enumerate(items):
        item["ZoneId"] = "zone-a" if index < 4 else "zone-b"
        item["X"] = float((index % 2) * 108)
        item["Y"] = float((index // 2) * 120)

    zones = [
        {"Id": "zone-a", "Name": "分区 A", "X": 12, "Y": 12, "Width": 300, "Height": 300},
        {"Id": "zone-b", "Name": "分区 B", "X": 450, "Y": 12, "Width": 300, "Height": 300},
    ]

    settings = {
        "MainWindowLeft": 60, "MainWindowTop": 60,
        "MainWindowWidth": 760, "MainWindowHeight": 660,
        "Theme": "Light", "ZonesEnabled": True,
    }

    for name, payload in (("items.json", items), ("zones.json", zones), ("settings.json", settings)):
        with open(os.path.join(data, name), "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)

    return data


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


def click(x, y):
    u.SetCursorPos(int(x), int(y))
    time.sleep(0.15)
    u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.05)
    u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.45)


def count_mode(mode):
    return read_log().count(f"[zones] mode={mode}")


def drag(x1, y1, x2, y2, steps=16):
    u.SetCursorPos(int(x1), int(y1))
    time.sleep(0.2)
    u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.12)
    for step in range(1, steps + 1):
        u.SetCursorPos(int(x1 + (x2 - x1) * step / steps), int(y1 + (y2 - y1) * step / steps))
        time.sleep(0.02)
    time.sleep(0.15)
    u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.45)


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
        text = read_log()
        found = re.findall(pattern, text)
        if found:
            return found
        time.sleep(0.2)
    return []


def zone_geoms():
    """从日志取每个分区最近一次几何（rect= x,y,w,h）。"""
    result = {}
    for line in read_log().splitlines():
        match = re.search(r"\[zone\] id=(\S+) name=(.+?) (?:action=\w+ )?rect=([\d.\-]+),([\d.\-]+),([\d.\-]+),([\d.\-]+)", line)
        if match:
            result[match.group(1)] = {
                "name": match.group(2),
                "x": float(match.group(3)), "y": float(match.group(4)),
                "w": float(match.group(5)), "h": float(match.group(6)),
            }
    return result


def zone_screens():
    """[zone-screen] 给的是窗口内物理像素；加上客户区原点才是屏幕坐标。"""
    result = {}
    for line in read_log().splitlines():
        match = re.search(
            r"\[zone-screen\] id=(\S+) name=(.+?) rect=([\d.\-]+),([\d.\-]+),([\d.\-]+),([\d.\-]+) "
            r"header=([\d.\-]+),([\d.\-]+) grip=([\d.\-]+),([\d.\-]+)", line)
        if match:
            result[match.group(1)] = {
                "rect": tuple(float(match.group(i)) for i in range(3, 7)),
                "header": (float(match.group(7)), float(match.group(8))),
                "grip": (float(match.group(9)), float(match.group(10))),
            }
    return result


def ui_scale():
    """ImGui 坐标是物理像素，分区几何是 DIP；换算系数从 [hit] 行取。"""
    match = re.search(r"\[hit\].*scale=([\d.]+)", read_log())
    return float(match.group(1)) if match else 2.0


def shot(path):
    """沿用 rect-shot.py：它按窗口标题定位并处理 DPI，比在这里重写一遍 BitBlt 稳。"""
    script = os.path.join(HERE, "rect-shot.py")
    return subprocess.call([sys.executable, script, path]) == 0


def main():
    if not os.path.exists(EXE):
        print(f"FAIL exe-missing {EXE}")
        return 1

    data = make_data_dir()
    print(f"[probe] 临时数据 {data}")
    if os.path.exists(LOG):
        os.remove(LOG)

    process = subprocess.Popen(
        [EXE, "--zones", "--no-launch", "--topmost", "--no-state", "--data-dir", data],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    try:
        screens = wait_log(r"\[zone-screen\] .*") and zone_screens()
        check("启动并画出分区", bool(screens), f"{len(screens)} 个分区" if screens else "没等到 [zone-screen]")

        hwnd = find_window()
        check("找到窗口", hwnd is not None)
        if not screens or hwnd is None:
            return 1

        origin_x, origin_y = client_origin(hwnd)
        focus(hwnd)
        time.sleep(0.4)

        before = zone_geoms()
        check("读到两个分区几何", {"zone-a", "zone-b"} <= set(before), str(list(before)))

        # 鼠标位移是物理像素，分区几何是 DIP：100 物理像素在 200% 缩放下只该移动 50 DIP
        scale = ui_scale()

        # 旧版只在「编辑」模式下允许拖分区/拉边框，先点开编辑（工具栏右侧）
        edit = re.search(r"\[hit\].*edit=(\d+),(\d+)", read_log())
        if edit:
            click(origin_x + int(edit.group(1)), origin_y + int(edit.group(2)))
            check("进入编辑模式", "[zones] editing=True" in read_log(), "日志里没有 editing=True")
            time.sleep(0.3)
        else:
            check("读到编辑按钮坐标", False, "日志里没有 [hit] edit=")

        # 1) 拖分区 A 的标题栏向右 100 物理像素
        hx, hy = screens["zone-a"]["header"]
        drag(origin_x + hx, origin_y + hy, origin_x + hx + 100, origin_y + hy)
        after_move = zone_geoms()
        moved = after_move.get("zone-a", {})
        expected_dx = 100 / scale
        check("移动分区 A（+100 物理像素）",
              abs(moved.get("x", 0) - (before["zone-a"]["x"] + expected_dx)) <= 4,
              f"{before['zone-a']['x']:.0f} → {moved.get('x'):.0f}（期望 +{expected_dx:.0f} DIP）")
        check("移动时尺寸不变", abs(moved.get("w", 0) - before["zone-a"]["w"]) <= 0.5
              and abs(moved.get("h", 0) - before["zone-a"]["h"]) <= 0.5)
        check("分区 B 不受影响", abs(after_move["zone-b"]["x"] - before["zone-b"]["x"]) <= 0.5
              and abs(after_move["zone-b"]["y"] - before["zone-b"]["y"]) <= 0.5)

        # 2) 拖 A 右下角放大 40×40 物理像素。抓手坐标是拖动前记的，要按 A 的位移跟着走
        shift_x = (moved.get("x", before["zone-a"]["x"]) - before["zone-a"]["x"]) * scale
        shift_y = (moved.get("y", before["zone-a"]["y"]) - before["zone-a"]["y"]) * scale
        gx, gy = screens["zone-a"]["grip"]
        focus(hwnd)
        time.sleep(0.3)
        drag(origin_x + gx + shift_x, origin_y + gy + shift_y,
             origin_x + gx + shift_x + 40, origin_y + gy + shift_y + 40)
        after_resize = zone_geoms()
        resized = after_resize.get("zone-a", {})
        expected = 40 / scale
        check("缩放分区 A（+40 物理像素）",
              abs(resized.get("w", 0) - (moved.get("w", 0) + expected)) <= 4
              and abs(resized.get("h", 0) - (moved.get("h", 0) + expected)) <= 4,
              f"{moved.get('w'):.0f}x{moved.get('h'):.0f} → {resized.get('w'):.0f}x{resized.get('h'):.0f}"
              f"（期望 +{expected:.0f} DIP）")

        # 3) 分区之间必须留下 12px 缝隙（B 在右侧，验 A 的右缘）
        a_right = resized.get("x", 0) + resized.get("w", 0)
        b_left = after_resize["zone-b"]["x"]
        check("A 与 B 之间保留间距", a_right + 12 <= b_left + 0.5,
              f"A right={a_right:.0f} B x={b_left:.0f} gap={b_left - a_right:.0f}")

        # 4) 工具栏的视图按钮：点一下回经典网格，再点回来
        match = re.search(r"\[hit\].*zones=(\d+),(\d+)", read_log())
        if match:
            zx, zy = int(match.group(1)), int(match.group(2))
            before_grid = count_mode("grid")
            # 分段控件是两个按钮：「图标」回网格，「分区」进分区（点当前那个不会再切）
            classic = re.search(r"\[hit\].*classic=(\d+),(\d+)", read_log())
            cx, cy = (int(classic.group(1)), int(classic.group(2))) if classic else (zx, zy)
            click(origin_x + cx, origin_y + cy)
            if count_mode("grid") == before_grid:
                # 窗口刚激活时第一次点击可能被吞（见 README 坑 19），补点一次再判定
                click(origin_x + cx, origin_y + cy)
            check("点「图标」切回经典网格", count_mode("grid") > before_grid)
            click(origin_x + zx, origin_y + zy)
            check("再点「分区」切回分区视图", count_mode("zones") >= 2)
        else:
            check("读到工具栏视图按钮坐标", False, "日志里没有 [hit] zones=")

        if "--shot" in sys.argv:
            path = sys.argv[sys.argv.index("--shot") + 1]
            check("截图", shot(path), path)

        print(f"\n[probe] 结论：{'全部通过' if not failures else str(len(failures)) + ' 项失败'}")
        return 1 if failures else 0
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
        shutil.rmtree(data, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
