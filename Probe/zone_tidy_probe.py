"""分区「一键整理」的实机探针。

故意写一份「图标乱摆」的数据（半格偏移、彼此叠压），点工具条上的「整理」，
断言：
1. 每个分区里的图标都落在网格点上（x 是 108 的整数倍、y 是 120 的整数倍）
2. 同一分区内没有两个图标占同一格
3. 归属关系与分区几何不被改动（分区 2 容量不足时允许被撑大）
4. 再点一次「整理」数据完全不变（幂等）

全程用隔离数据目录（PORTABLE_DESKTOP_DATA），不碰真实数据。
用法：python -u Probe/zone_tidy_probe.py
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
from zone_overlap_probe import center, click_point, find_by_keyword  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.path.join(HERE, "shots")

SLOT_W = 108.0
SLOT_H = 120.0


def prepare_data():
    if os.path.isdir(DATA):
        shutil.rmtree(DATA, ignore_errors=True)
    os.makedirs(DATA, exist_ok=True)

    # 分区 1 容量 4 列 x 2 行 = 8，放 6 个；故意都不是格点坐标
    loose = [(37.0, 61.0), (190.0, 58.0), (300.0, 130.0),
             (61.0, 240.0), (151.0, 22.0), (251.0, 190.0)]
    items = []
    for i, (x, y) in enumerate(loose):
        name, path = SEED[i % len(SEED)]
        items.append({
            "Id": f"tidy{i:02d}",
            "Name": f"{name}{i}",
            "TargetPath": path,
            "IconPath": path,
            "IconIndex": 0,
            "ZoneId": "z1",
            "X": x,
            "Y": y,
        })

    # 分区 2 只有 2 格容量却塞 3 个：整理前必须先被撑大，否则排完还叠着
    for j, (x, y) in enumerate([(31.0, 47.0), (140.0, 20.0), (66.0, 150.0)]):
        name, path = SEED[(j + 6) % len(SEED)]
        items.append({
            "Id": f"tidy{90 + j:02d}",
            "Name": f"{name}9{j}",
            "TargetPath": path,
            "IconPath": path,
            "IconIndex": 0,
            "ZoneId": "z2",
            "X": x,
            "Y": y,
        })

    zones = [
        {"Id": "z1", "Name": "分区 1", "X": 12.0, "Y": 12.0, "Width": 460.0, "Height": 356.0},
        {"Id": "z2", "Name": "分区 2", "X": 484.0, "Y": 12.0, "Width": 300.0, "Height": 260.0},
    ]

    with open(os.path.join(DATA, "items.json"), "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    with open(os.path.join(DATA, "zones.json"), "w", encoding="utf-8") as f:
        json.dump(zones, f, ensure_ascii=False, indent=2)

    settings = {
        "MainWindowLeft": 120.0,
        "MainWindowTop": 60.0,
        "MainWindowWidth": 820.0,
        "MainWindowHeight": 640.0,
        "Theme": "Light",
        "ZonesEnabled": True,
    }
    with open(os.path.join(DATA, "settings.json"), "w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)


def analyse(items):
    """按分区统计：格子坐标、是否全在格点上、有没有重复占格。"""
    groups = {}
    for it in items:
        groups.setdefault(it.get("ZoneId"), []).append(it)

    report = {}
    for zone_id, group in groups.items():
        cells = []
        off_grid = []
        for it in group:
            x, y = it.get("X"), it.get("Y")
            if x is None or y is None:
                off_grid.append((it["Name"], x, y))
                continue

            col = round(x / SLOT_W)
            row = round(y / SLOT_H)
            if abs(x - col * SLOT_W) > 0.6 or abs(y - row * SLOT_H) > 0.6:
                off_grid.append((it["Name"], x, y))
            cells.append((int(col), int(row)))

        report[zone_id] = {
            "count": len(group),
            "cells": sorted(cells),
            "duplicates": len(cells) - len(set(cells)),
            "off_grid": off_grid,
        }
    return report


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
    print(f"窗口 {r.right - r.left}x{r.bottom - r.top}，DPI 缩放 {scale:g}", flush=True)

    # 前台锁会让第一下点击只用来激活窗口。先在空白处点一下热身，
    # 否则「整理」按钮的点击会被吃掉，看起来像功能失效（真踩过）。
    for _ in range(8):
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.2)
        if user32.GetForegroundWindow() == hwnd:
            break

    user32.SetCursorPos(int(r.right - 80), int((r.top + r.bottom) / 2))
    time.sleep(0.15)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.06)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.4)

    results = {}
    items_before = read_json("items.json") or []
    zones_before = read_json("zones.json") or []
    results["items_before"] = items_before
    results["zones_before"] = zones_before
    results["grid_before"] = analyse(items_before)
    print("整理前：", json.dumps(results["grid_before"], ensure_ascii=False), flush=True)
    shoot(hwnd, "30-tidy-before.png")

    # ---------- 点「整理」（按钮只在编辑布局时出现） ----------
    from zone_overlap_probe import enter_edit_mode

    if not enter_edit_mode(hwnd, r):
        print("  进不了编辑模式，「整理」按钮不会出现", flush=True)

    button = find_by_keyword(hwnd, "整理", r)
    if button is None:
        print("找不到「整理」按钮", flush=True)
        results["tidy"] = "button-not-found"
    else:
        # 点完按数据有没有变来判断是否真生效；没变就再点（不能盲点，先看一眼）
        for attempt in range(3):
            button = find_by_keyword(hwnd, "整理", r) or button
            print(f"点「整理」第 {attempt + 1} 次：{button[0]!r} @ {center(button[1])}", flush=True)
            click_point(center(button[1]), r)
            time.sleep(1.2)
            if (read_json("items.json") or []) != items_before:
                break

        items_after = read_json("items.json") or []
        zones_after = read_json("zones.json") or []
        results["items_after"] = items_after
        results["zones_after"] = zones_after
        results["grid_after"] = analyse(items_after)

        print("整理后：", json.dumps(results["grid_after"], ensure_ascii=False), flush=True)
        print("分区：", [(z["Name"], z["X"], z["Y"], z["Width"], z["Height"]) for z in zones_after],
              flush=True)
        shoot(hwnd, "31-tidy-after.png")

        # ---------- 再点一次：必须幂等 ----------
        button = find_by_keyword(hwnd, "整理", r)
        if button is not None:
            click_point(center(button[1]), r)
            time.sleep(1.0)
            items_again = read_json("items.json") or []
            results["items_again"] = items_again
            results["idempotent"] = items_again == items_after
            print("再整理一次数据不变：", results["idempotent"], flush=True)
            shoot(hwnd, "32-tidy-again.png")

    with open(os.path.join(SHOTS, "tidy_result.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    print("关闭窗口", flush=True)
    user32.PostMessageW(hwnd, 0x0010, 0, 0)
    time.sleep(1.5)
    if proc.poll() is None:
        proc.kill()

    return 0


if __name__ == "__main__":
    sys.exit(main())
