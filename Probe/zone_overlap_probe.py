"""分区「不重叠」的实机探针。

四个场景，全部用隔离数据目录（PORTABLE_DESKTOP_DATA），不碰真实数据：
1. 载入一份「两个分区故意叠在一起」的旧数据 —— 期望启动后自动分开
2. 把分区拖到空地 —— 期望真的能拖动（证明拖拽本身没坏）
3. 把分区往另一个分区身上拖 —— 期望被挡住，几何仍不重叠
4. 点「新建分区」 —— 期望新分区不压住任何已有分区

用法：python -u Probe/zone_overlap_probe.py
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zone_mode_probe import (  # noqa: E402
    DATA, EXE, RECT, SEED, read_json, shoot, ui_snapshot, user32, windows_of,
)

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.path.join(HERE, "shots")
GAP = 12.0
MOUSEEVENTF_WHEEL = 0x0800


def overlaps(a, b, gap=GAP):
    return (
        a["X"] < b["X"] + b["Width"] + gap and b["X"] < a["X"] + a["Width"] + gap
        and a["Y"] < b["Y"] + b["Height"] + gap and b["Y"] < a["Y"] + a["Height"] + gap
    )


def any_overlap(zones):
    for i in range(len(zones)):
        for j in range(i + 1, len(zones)):
            if overlaps(zones[i], zones[j]):
                return (zones[i]["Name"], zones[j]["Name"])
    return None


def prepare_data():
    if os.path.isdir(DATA):
        shutil.rmtree(DATA, ignore_errors=True)
    os.makedirs(DATA, exist_ok=True)

    # 11 个图标：分区 1 装 8 个（4 列 x 2 行），分区 2 装 3 个
    items = []
    for i in range(11):
        name, path = SEED[i % len(SEED)]
        zone = "z1" if i < 8 else "z2"
        items.append({
            "Id": f"seed{i:02d}",
            "Name": f"{name}{i}",
            "TargetPath": path,
            "IconPath": path,
            "IconIndex": 0,
            "ZoneId": zone,
            "X": float((i % 4) * 108) if zone == "z1" else float(((i - 8) % 3) * 108),
            "Y": float((i // 4) * 120) if zone == "z1" else 0.0,
        })

    # 分区 2 故意摆在分区 1 中间：就是老板截图里那种「压在一起」
    zones = [
        {"Id": "z1", "Name": "分区 1", "X": 12.0, "Y": 12.0, "Width": 460.0, "Height": 356.0},
        {"Id": "z2", "Name": "分区 2", "X": 300.0, "Y": 150.0, "Width": 300.0, "Height": 260.0},
    ]

    with open(os.path.join(DATA, "items.json"), "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    with open(os.path.join(DATA, "zones.json"), "w", encoding="utf-8") as f:
        json.dump(zones, f, ensure_ascii=False, indent=2)

    settings = {
        "MainWindowLeft": 120.0,
        "MainWindowTop": 80.0,
        "MainWindowWidth": 820.0,
        "MainWindowHeight": 640.0,
        "Theme": "Light",
        "ZonesEnabled": True,
    }
    with open(os.path.join(DATA, "settings.json"), "w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)


def rect_tuple(rect):
    """UIA 的 BoundingRectangle 是 Rect 对象，ui_snapshot 里的又是元组，统一成元组。"""
    try:
        return (rect[0], rect[1], rect[2], rect[3])
    except TypeError:
        return (rect.left, rect.top, rect.right, rect.bottom)


def center(rect):
    left, top, right, bottom = rect_tuple(rect)
    return ((left + right) / 2, (top + bottom) / 2)


def find_zone_title(hwnd, name):
    """分区标题栏那一行 TextBlock：宽度足够、高度只有一行、且还在屏幕可视区内。

    分区本体也带同样的自动化名称（ZonePanel 自己设了 AutomationProperties.Name），
    所以必须用高度把它排除掉，否则拿到的是整个分区矩形，拖动会落在分区中间。
    """
    for control_type, cname, rc in ui_snapshot(hwnd):
        if cname.strip() != name:
            continue
        left, top, right, bottom = rect_tuple(rc)
        if right - left < 100 or bottom <= 0:
            continue
        if bottom - top > 60:
            continue
        return (left, top, right, bottom)
    return None


def find_by_keyword(hwnd, keyword, win):
    best = None
    for control_type, name, rc in ui_snapshot(hwnd):
        if keyword not in name:
            continue
        left, top, right, bottom = rect_tuple(rc)
        if left < win.left or top < win.top or right > win.right or bottom > win.bottom:
            continue
        if right - left < 24 or bottom - top < 12:
            continue
        if best is None or top < best[0]:
            best = (top, name, (left, top, right, bottom))
    return None if best is None else (best[1], best[2])


def click_point(point, win):
    x = min(max(point[0], win.left + 4), win.right - 4)
    y = min(max(point[1], win.top + 4), win.bottom - 4)
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.12)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.06)
    user32.mouse_event(0x0004, 0, 0, 0, 0)


def enter_edit_mode(hwnd, win):
    """分区的位置/大小只在编辑模式下可改，拖分区前必须先点「编辑」。"""
    btn = find_by_keyword(hwnd, "编辑", win)
    if btn is None:
        print("  找不到「编辑」按钮", flush=True)
        return False

    click_point(center(btn[1]), win)
    time.sleep(0.8)

    ok = find_by_keyword(hwnd, "完成", win) is not None
    print(f"  进入编辑模式：{ok}", flush=True)
    return ok


def drag(from_xy, to_xy, steps=24):
    user32.SetCursorPos(int(from_xy[0]), int(from_xy[1]))
    time.sleep(0.15)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.08)
    for i in range(1, steps + 1):
        x = from_xy[0] + (to_xy[0] - from_xy[0]) * i / steps
        y = from_xy[1] + (to_xy[1] - from_xy[1]) * i / steps
        user32.SetCursorPos(int(x), int(y))
        time.sleep(0.012)
    time.sleep(0.12)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.5)


def scroll_to_top(win):
    user32.SetCursorPos((win.left + win.right) // 2, (win.top + win.bottom) // 2)
    for _ in range(20):
        user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, 120, 0)
        time.sleep(0.03)
    time.sleep(0.6)


def title_grip(rect):
    """标题栏的抓取点：文字左端往右一点、垂直居中偏上，避开标题栏边缘。"""
    left, top, right, bottom = rect_tuple(rect)
    return (left + 40, top + 12)


def main():
    prepare_data()

    env = dict(os.environ)
    env["PORTABLE_DESKTOP_DATA"] = DATA
    env["NO_PROXY"] = "127.0.0.1,localhost"

    proc = subprocess.Popen([EXE], env=env)
    hwnd = None
    for _ in range(60):
        time.sleep(0.4)
        cand = [w for w in windows_of(proc.pid) if (w[1][2] - w[1][0]) > 300]
        if cand:
            hwnd = cand[0][0]
            break

    if not hwnd:
        print("窗口没起来", flush=True)
        proc.kill()
        return 2

    user32.SetForegroundWindow(hwnd)
    time.sleep(2.0)

    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    scale = (r.right - r.left) / 820.0
    print(f"窗口 rect=({r.left},{r.top})-({r.right},{r.bottom}) 缩放 {scale:g}", flush=True)

    results = {}

    # ---------- 1. 旧数据重叠 -> 载入自动分开 ----------
    zones = read_json("zones.json") or []
    results["loaded"] = zones
    results["loaded_overlap"] = any_overlap(zones)
    print("载入后：", [(z["Name"], z["X"], z["Y"], z["Width"], z["Height"]) for z in zones], flush=True)
    print("  重叠？", results["loaded_overlap"], flush=True)
    shoot(hwnd, "20-overlap-resolved.png")

    # ---------- 2. 拖到空地：证明拖拽本身可用（分区拖动只在编辑模式下开放） ----------
    scroll_to_top(r)
    enter_edit_mode(hwnd, r)
    title = find_zone_title(hwnd, "分区 2")
    if title is None:
        print("找不到「分区 2」标题", flush=True)
        results["drag_to_free"] = "title-not-found"
    else:
        before = next(z for z in zones if z["Name"] == "分区 2")
        from_pt = title_grip(title)
        to_pt = (from_pt[0], from_pt[1] + 188 * scale)   # 下移 188 逻辑像素
        print(f"拖「分区 2」到下方空地：{from_pt} -> {to_pt}", flush=True)
        drag(from_pt, to_pt)
        after = read_json("zones.json") or []
        moved = next((z for z in after if z["Name"] == "分区 2"), None)
        results["drag_to_free"] = {
            "before": (before["X"], before["Y"]),
            "after": None if moved is None else (moved["X"], moved["Y"]),
        }
        print("  拖动后：", results["drag_to_free"], flush=True)
        results["drag_to_free_overlap"] = any_overlap(after)
        shoot(hwnd, "21-dragged-free.png")

    # ---------- 3. 往「分区 1」身上拖 -> 必须被挡住 ----------
    scroll_to_top(r)
    t1 = find_zone_title(hwnd, "分区 1")
    t2 = find_zone_title(hwnd, "分区 2")
    if t1 and t2:
        before = next((z for z in (read_json("zones.json") or []) if z["Name"] == "分区 2"), None)
        print(f"拖「分区 2」压向「分区 1」：{title_grip(t2)} -> {center(t1)}", flush=True)
        drag(title_grip(t2), center(t1))
        after = read_json("zones.json") or []
        clash = any_overlap(after)
        results["drag_into_zone"] = {
            "before": None if before is None else (before["X"], before["Y"]),
            "after": [(z["Name"], z["X"], z["Y"]) for z in after],
            "overlap": clash,
        }
        print("  拖动后分区：", results["drag_into_zone"]["after"], flush=True)
        print("  重叠？", clash, flush=True)
        shoot(hwnd, "22-drag-blocked.png")
    else:
        print("找不到两个分区的标题元素", flush=True)
        results["drag_into_zone"] = "title-not-found"

    # ---------- 4. 新建分区不压人 ----------
    button = find_by_keyword(hwnd, "新建", r)
    if button is None:
        print("找不到「新建」", flush=True)
        results["create"] = "button-not-found"
    else:
        before_count = len(read_json("zones.json") or [])
        click_point(center(button[1]), r)
        time.sleep(1.4)

        # 自动化下窗口可能没激活，第一下点击被系统吃掉：按分区数判断是否真建出来了
        if len(read_json("zones.json") or []) <= before_count:
            print("  没建出来，再点一次", flush=True)
            click_point(center(button[1]), r)
            time.sleep(1.4)

        # 新建后会进入重命名，Esc 退出编辑
        user32.keybd_event(0x1B, 0, 0, 0)
        user32.keybd_event(0x1B, 0, 2, 0)
        time.sleep(0.6)

        zones = read_json("zones.json") or []
        results["after_create"] = zones
        results["create_overlap"] = any_overlap(zones)
        print("新建后：", [(z["Name"], z["X"], z["Y"], z["Width"], z["Height"]) for z in zones], flush=True)
        print("  重叠？", results["create_overlap"], flush=True)
        shoot(hwnd, "23-new-zone.png")

    with open(os.path.join(SHOTS, "overlap_result.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    user32.PostMessageW(hwnd, 0x0010, 0, 0)
    time.sleep(1.5)
    if proc.poll() is None:
        proc.kill()

    return 0


if __name__ == "__main__":
    sys.exit(main())
