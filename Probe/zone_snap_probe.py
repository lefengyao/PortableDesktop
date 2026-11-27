"""分区「松手吸附到最近格子」的实机探针。

用隔离数据目录启动真实程序，把一个 4 列 x 3 行的分区里 5 个图标拖到
**故意不对齐格点**的位置，断言：

1. 半格以内的偏移：松手后图标落在原格子（x 是 108 的倍数、y 是 120 的倍数）
2. 拖过格点一半：落到下一格（验证是「四舍五入」而不是「就近取原格」）
3. 往已占用的格子上放：自动顺延到最近的空格，不会两个图标叠在一格
4. 拖到分区外再松手：仍然回到原分区（不会跳去别的分区）
5. 拖动过程中截图，确认虚线预览框出现

用法：python -u Probe/zone_snap_probe.py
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
    EXE, RECT, SEED, SHOTS, shoot, ui_snapshot, user32, windows_of,
)
from zone_scroll_probe import drag  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
DATA = os.path.join(PROJECT, ".workbuddy", "tmp", "snap-probe", "data")


def read_json(name):
    """注意：必须读本探针自己的 DATA，不能借 zone_mode_probe 的（它闭包了自己那份目录）。"""
    path = os.path.join(DATA, name)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)

SLOT_W = 108.0
SLOT_H = 120.0
ZONE_X, ZONE_Y = 12.0, 12.0
ZONE_W, ZONE_H = 440.0, 476.0     # 图标区 432x436 -> 4 列 x 3 行
WINDOW_W, WINDOW_H = 820.0, 700.0

# 5 个图标：都在格点上，留出空格给落点吸附
LAYOUT = [(0.0, 0.0), (108.0, 0.0), (216.0, 0.0), (0.0, 120.0), (108.0, 120.0)]


def prepare_data():
    if os.path.isdir(DATA):
        shutil.rmtree(DATA, ignore_errors=True)
    os.makedirs(DATA, exist_ok=True)

    items = []
    for i, (x, y) in enumerate(LAYOUT):
        name, path = SEED[i]
        items.append({
            "Id": f"snap{i:02d}",
            "Name": name,
            "TargetPath": path,
            "IconPath": path,
            "IconIndex": 0,
            "ZoneId": "z1",
            "X": x,
            "Y": y,
        })

    zones = [{"Id": "z1", "Name": "分区 1", "X": ZONE_X, "Y": ZONE_Y,
              "Width": ZONE_W, "Height": ZONE_H}]

    settings = {
        "MainWindowLeft": 120.0,
        "MainWindowTop": 60.0,
        "MainWindowWidth": WINDOW_W,
        "MainWindowHeight": WINDOW_H,
        "Theme": "Light",
        "ZonesEnabled": True,
    }

    for name, data in (("items.json", items), ("zones.json", zones), ("settings.json", settings)):
        with open(os.path.join(DATA, name), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)


def card_rects(hwnd, names):
    """UIA 报的卡片文字矩形（屏幕坐标）。"""
    out = {}
    for _ctype, name, rect in ui_snapshot(hwnd):
        if name in names and rect.right > rect.left:
            out[name] = rect
    return out


def saved(items, name):
    for it in items:
        if it["Name"] == name:
            return it.get("X"), it.get("Y")
    return None, None


def on_grid(x, y):
    return (x is not None and y is not None
            and abs(x - round(x / SLOT_W) * SLOT_W) < 0.6
            and abs(y - round(y / SLOT_H) * SLOT_H) < 0.6)


def duplicates(items):
    cells = [(round(it["X"] / SLOT_W), round(it["Y"] / SLOT_H))
             for it in items if it.get("X") is not None and it.get("ZoneId") == "z1"]
    return len(cells) - len(set(cells))


def drag_with_shot(hwnd, src, dst, shot_name, drop_shot=None):
    """拖到目标点、松手前截一张（虚线预览框）；drop_shot 是松手后 50ms 的截图，
    用来确认落格是滑过去的，而不是瞬间出现在目标格。"""
    user32.SetCursorPos(int(src[0]), int(src[1]))
    time.sleep(0.15)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.12)
    for i in range(1, 25):
        t = i / 24
        user32.SetCursorPos(int(src[0] + (dst[0] - src[0]) * t),
                            int(src[1] + (dst[1] - src[1]) * t))
        time.sleep(0.02)
    time.sleep(0.35)
    if shot_name:
        shoot(hwnd, shot_name)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    if drop_shot:
        time.sleep(0.05)
        shoot(hwnd, drop_shot)
        time.sleep(0.5)
    else:
        time.sleep(0.55)


def ensure_foreground(hwnd):
    """SetForegroundWindow 会被前台锁拒绝，第一下点击就被窗口激活吃掉了。
    这里反复试到真的在前台为止，再在空白处点一下做热身。"""
    for _ in range(8):
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.25)
        if user32.GetForegroundWindow() == hwnd:
            return True
    return False


def main():
    if not os.path.exists(EXE):
        print(f"找不到主程序：{EXE}", flush=True)
        return 2

    prepare_data()
    env = dict(os.environ)
    env["PORTABLE_DESKTOP_DATA"] = DATA
    env["NO_PROXY"] = "127.0.0.1,localhost"

    print(f"启动：{EXE}", flush=True)
    proc = subprocess.Popen([EXE], env=env)

    hwnd = None
    for _ in range(40):
        time.sleep(0.5)
        cand = [w for w in windows_of(proc.pid) if (w[1][2] - w[1][0]) > 300]
        if cand:
            hwnd = cand[0][0]
            break

    if not hwnd:
        print("窗口没起来", flush=True)
        proc.kill()
        return 3

    results = {}
    try:
        ensure_foreground(hwnd)
        time.sleep(1.2)

        r = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        scale = (r.right - r.left) / WINDOW_W
        print(f"窗口 {r.right - r.left}x{r.bottom - r.top}，DPI 缩放 {scale:g}，"
              f"前台={user32.GetForegroundWindow() == hwnd}", flush=True)

        names = [n for n, _ in SEED[:len(LAYOUT)]]
        rects = card_rects(hwnd, names)
        print("卡片矩形：", {n: (rc.left, rc.top) for n, rc in rects.items()}, flush=True)
        if len(rects) < len(names):
            print("卡片没全部读到", flush=True)
            return 4

        # 热身：在分区右侧空白处点一下，把「激活窗口」这一次点击消耗掉
        user32.SetCursorPos(int(r.right - 80), int((r.top + r.bottom) / 2))
        time.sleep(0.2)
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(0.06)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        time.sleep(0.4)

        def drag_item(name, content_x, content_y, shot, drop_shot=None):
            """把 name 拖到内容坐标 (content_x, content_y)（作为卡片左上角）后松手。
            第一次拖动常被窗口激活吃掉，所以按 items.json 是否变化判断，没动就重试。"""
            for attempt in range(3):
                items = read_json("items.json") or []
                cur = next((it for it in items if it["Name"] == name), None)
                fresh = card_rects(hwnd, [name]).get(name)
                if cur is None or fresh is None or cur.get("X") is None:
                    print(f"  跳过「{name}」：item={cur is not None} rect={fresh is not None} "
                          f"x={cur.get('X') if cur else None}", flush=True)
                    time.sleep(0.4)
                    continue

                sx = (fresh.left + fresh.right) / 2
                sy = (fresh.top + fresh.bottom) / 2
                dx = (content_x - cur["X"]) * scale
                dy = (content_y - cur["Y"]) * scale
                print(f"  拖「{name}」第 {attempt + 1} 次：({sx:.0f},{sy:.0f}) -> "
                      f"({sx + dx:.0f},{sy + dy:.0f})", flush=True)
                drag_with_shot(hwnd, (sx, sy), (sx + dx, sy + dy),
                               shot if attempt == 0 else None,
                               drop_shot if attempt == 0 else None)

                after = read_json("items.json") or []
                moved = next((it for it in after if it["Name"] == name), None)
                if moved and (moved.get("X"), moved.get("Y")) != (cur["X"], cur["Y"]):
                    return moved
                time.sleep(0.3)

            return next((it for it in (read_json("items.json") or []) if it["Name"] == name), None)

        shoot(hwnd, "40-snap-before.png")
        zones_before = read_json("zones.json") or []

        # ---------- 1. 半格偏移：偏 40/35 像素仍应落回 (216,120) ----------
        a = names[0]
        moved = drag_item(a, 216 + 40, 120 + 35, "41-snap-dragging.png",
                          drop_shot="41b-snap-mid-drop.png")
        ax_ = moved.get("X") if moved else None
        ay_ = moved.get("Y") if moved else None
        results["half_cell"] = {"item": a, "saved": [ax_, ay_], "expected": [216.0, 120.0],
                                "on_grid": on_grid(ax_, ay_)}
        print(f"1) 半格偏移落点：{a} -> {ax_},{ay_}（期望 216,120）", flush=True)

        # ---------- 2. 拖过格点一半：应落到下一格 (324,240) ----------
        b = names[3]
        moved = drag_item(b, 216 + 60, 240 - 55, "42-snap-past-half.png")
        bx_ = moved.get("X") if moved else None
        by_ = moved.get("Y") if moved else None
        results["past_half"] = {"item": b, "saved": [bx_, by_], "expected": [324.0, 240.0],
                                "on_grid": on_grid(bx_, by_)}
        print(f"2) 过半格落点：{b} -> {bx_},{by_}（期望 324,240）", flush=True)

        # ---------- 3. 压到已占用的格子上：两枚图标对调（不是把人挤到远处） ----------
        items_now = read_json("items.json") or []
        occupant = next((it for it in items_now
                         if it["Name"] != names[4]
                         and abs(it["X"] - 216) < 0.6 and abs(it["Y"] - 120) < 0.6), None)
        c = names[4]
        c_from = next((it for it in items_now if it["Name"] == c), None)
        moved = drag_item(c, 216 + 12, 120 + 8, "43-snap-occupied.png")
        cx_ = moved.get("X") if moved else None
        cy_ = moved.get("Y") if moved else None

        after = read_json("items.json") or []
        swapped = next((it for it in after if occupant and it["Name"] == occupant["Name"]), None)
        occupant_ok = bool(
            occupant and swapped
            and abs(swapped["X"] - (c_from["X"] if c_from else -1)) < 0.6
            and abs(swapped["Y"] - (c_from["Y"] if c_from else -1)) < 0.6)
        overlaps = any(
            it["Name"] != c and abs(cx_ - round(it["X"] / SLOT_W) * SLOT_W) < 0.6
            and abs(cy_ - round(it["Y"] / SLOT_H) * SLOT_H) < 0.6
            for it in after if it.get("X") is not None)

        results["swap"] = {"item": c, "saved": [cx_, cy_],
                           "occupant": occupant["Name"] if occupant else None,
                           "occupant_now": [swapped["X"], swapped["Y"]] if swapped else None,
                           "occupant_took_origin": occupant_ok,
                           "on_grid": on_grid(cx_, cy_), "overlaps_other": overlaps}
        print(f"3) 放到占用格：{c} -> {cx_},{cy_}；"
              f"原占位「{occupant['Name'] if occupant else '无'}」换到 "
              f"{(swapped['X'], swapped['Y']) if swapped else None}", flush=True)

        # ---------- 4. 拖到分区外松手：仍回原分区 ----------
        d = names[1]
        dst = (r.right - 60, r.bottom - 60)
        for attempt in range(3):
            fresh = card_rects(hwnd, [d]).get(d)
            cur = next((it for it in (read_json("items.json") or []) if it["Name"] == d), None)
            if fresh is None or cur is None or cur.get("X") is None:
                break
            src = ((fresh.left + fresh.right) / 2, (fresh.top + fresh.bottom) / 2)
            print(f"  拖出分区第 {attempt + 1} 次：({src[0]:.0f},{src[1]:.0f}) -> "
                  f"({dst[0]:.0f},{dst[1]:.0f})", flush=True)
            drag(src, dst)
            time.sleep(0.5)
            after = next((it for it in (read_json("items.json") or []) if it["Name"] == d), None)
            if after and (after.get("X"), after.get("Y")) != (cur["X"], cur["Y"]):
                break

        items = read_json("items.json") or []
        dx_, dy_ = saved(items, d)
        zone_of = next((it["ZoneId"] for it in items if it["Name"] == d), None)
        results["outside"] = {"item": d, "zone": zone_of, "saved": [dx_, dy_],
                              "on_grid": on_grid(dx_, dy_)}
        print(f"4) 拖出分区松手：{d} -> zone={zone_of} 坐标 {dx_},{dy_}", flush=True)

        shoot(hwnd, "44-snap-after.png")

        items = read_json("items.json") or []
        zones_after = read_json("zones.json") or []
        report = {
            "items": items,
            "duplicates": duplicates(items),
            "all_on_grid": all(on_grid(it.get("X"), it.get("Y")) for it in items),
            "zone_geometry": [(z["X"], z["Y"], z["Width"], z["Height"]) for z in zones_after],
        }
        results["final"] = report
        print(f"最终：重复占格 {report['duplicates']}，全部在格点 {report['all_on_grid']}，"
              f"分区几何 {report['zone_geometry']}", flush=True)
        print(json.dumps(results, ensure_ascii=False, indent=2), flush=True)

        with open(os.path.join(SHOTS, "snap_result.json"), "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)

        # ---------- 断言汇总 ----------
        checks = {
            "半格偏移吸附正确": results["half_cell"]["on_grid"]
                              and [round(ax_), round(ay_)] == [216, 120],
            "过半格吸附到下一格": results["past_half"]["on_grid"]
                                and [round(bx_), round(by_)] == [324, 240],
            "占用格两枚图标对调": results["swap"]["on_grid"]
                              and [round(cx_), round(cy_)] == [216, 120]
                              and results["swap"]["occupant_took_origin"]
                              and not results["swap"]["overlaps_other"],
            "拖出分区仍归原分区": results["outside"]["zone"] == "z1"
                                and results["outside"]["on_grid"],
            "无重复占格": report["duplicates"] == 0,
            "全部在格点": report["all_on_grid"],
            # 对调不需要额外空间：分区不该因为一次交换被撑大
            "分区尺寸没被撑大": [(z["Width"], z["Height"]) for z in zones_after]
                             == [(z["Width"], z["Height"]) for z in zones_before],
        }
        print("检查项：", json.dumps(checks, ensure_ascii=False), flush=True)
        print("全部通过" if all(checks.values()) else "有失败项", flush=True)
        return 0 if all(checks.values()) else 1
    finally:
        user32.PostMessageW(hwnd, 0x0010, 0, 0)
        time.sleep(1.5)
        if proc.poll() is None:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
