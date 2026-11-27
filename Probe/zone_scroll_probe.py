"""验证「窗口比分区还小时」的行为：分区不被压缩、出现滚动条、滚动后能看到/拖到被裁掉的部分。

覆盖三条容易踩的路径：
1. 压矮窗口 -> 纵向滚动条；分区与图标数据必须原样不动（不能被压回去）。
2. 滚动后拖图标 -> 落点仍以内容坐标为准（滚动偏移不能把卡片甩偏）。
3. 压窄窗口 -> 横向滚动条；Shift+滚轮能横向滚动。

隔离数据目录（PORTABLE_DESKTOP_DATA）启动真实程序，全程不碰真实数据。
用法：python -u Probe/zone_scroll_probe.py
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zone_mode_probe import (  # noqa: E402
    DATA, EXE, RECT, SEED, SHOTS, activate, find_control, read_json, shoot,
    ui_snapshot, user32, windows_of,
)

SWP_NOZORDER = 0x0004
MOUSEEVENTF_WHEEL = 0x0800
VK_SHIFT = 0x10
KEYEVENTF_KEYUP = 0x0002

user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, wt.UINT]
user32.SetWindowPos.restype = wt.BOOL

TOTAL_ITEMS = 16


def prepare_items():
    """在 zone_mode_probe.prepare_data 的基础上把条目翻倍，让分区被撑到 4 排。"""
    from zone_mode_probe import prepare_data

    prepare_data()
    items = read_json("items.json") or []
    extra = []
    for i, row in enumerate(items):
        clone = dict(row)
        clone["Id"] = f"extra{i:02d}"
        clone["Name"] = row["Name"] + "B"
        extra.append(clone)
    items.extend(extra)
    with open(os.path.join(DATA, "items.json"), "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    return items


def window_rect(hwnd):
    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def resize(hwnd, width, height):
    left, top, _, _ = window_rect(hwnd)
    return user32.SetWindowPos(hwnd, None, left, top, width, height, SWP_NOZORDER)


def scrollbars(hwnd):
    bars = []
    for ctype, _name, rect in ui_snapshot(hwnd):
        if ctype != "ScrollBarControl":
            continue
        w = rect.right - rect.left
        h = rect.bottom - rect.top
        if w <= 0 or h <= 0:
            continue
        bars.append("vertical" if h > w else "horizontal")
    return bars


def labels(hwnd, names):
    """卡片名（ItemCard 内部的 TextBlock）的屏幕矩形。"""
    out = {}
    for _ctype, name, rect in ui_snapshot(hwnd):
        if name in names and rect.right > rect.left:
            out[name] = (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
    return out


def wheel(x, y, notches, horizontal=False):
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.2)
    if horizontal:
        user32.keybd_event(VK_SHIFT, 0, 0, 0)
        time.sleep(0.05)
    for _ in range(abs(notches)):
        user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, -120 if notches > 0 else 120, 0)
        time.sleep(0.06)
    if horizontal:
        user32.keybd_event(VK_SHIFT, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.5)


def drag(from_xy, to_xy, steps=24):
    user32.SetCursorPos(int(from_xy[0]), int(from_xy[1]))
    time.sleep(0.15)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.12)
    x0, y0 = from_xy
    x1, y1 = to_xy
    for i in range(1, steps + 1):
        t = i / steps
        user32.SetCursorPos(int(x0 + (x1 - x0) * t), int(y0 + (y1 - y0) * t))
        time.sleep(0.02)
    time.sleep(0.12)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.45)


def main():
    if not os.path.exists(EXE):
        print(f"找不到主程序：{EXE}", flush=True)
        return 2

    prepare_items()
    env = dict(os.environ)
    env["PORTABLE_DESKTOP_DATA"] = DATA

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
        user32.SetForegroundWindow(hwnd)
        time.sleep(1.2)

        toggle = find_control(hwnd, "分区")
        if toggle is None:
            print("找不到「分区」按钮", flush=True)
            return 4

        for attempt in range(4):
            activate(toggle)
            time.sleep(1.0)
            if read_json("zones.json"):
                break

        zones_before = read_json("zones.json") or []
        items_before = read_json("items.json") or []
        if not zones_before:
            print("没切到分区模式", flush=True)
            shoot(hwnd, "10-scroll-before.png")
            return 5

        shoot(hwnd, "10-scroll-before.png")
        print(f"分区：{[(z['Name'], z['Width'], z['Height']) for z in zones_before]}，图标 {len(items_before)} 个", flush=True)

        _, _, pw, ph = window_rect(hwnd)
        scale = pw / 480.0
        print(f"窗口 {pw}x{ph} 物理像素，DPI 缩放 {scale:g}", flush=True)

        # ---------- 1. 压矮 ----------
        resize(hwnd, pw, int(410 * scale))
        time.sleep(1.2)
        shoot(hwnd, "11-scroll-shrunk.png")

        zones_after = read_json("zones.json") or []
        items_after = read_json("items.json") or []
        bars_h = scrollbars(hwnd)
        print(f"压矮后滚动条：{bars_h}", flush=True)

        names = [n for n, _p in SEED] + [n + "B" for n, _p in SEED]
        rects_h0 = labels(hwnd, names)

        # ---------- 2. 纵向滚到底 ----------
        r = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        center = ((r.left + r.right) / 2, (r.top + r.bottom) / 2 + 60 * scale)
        wheel(center[0], center[1], 12)
        shoot(hwnd, "12-scroll-bottom.png")
        rects_h1 = labels(hwnd, names)

        dy = [rects_h0[n][1] - rects_h1[n][1] for n in names if n in rects_h0 and n in rects_h1]
        print(f"纵向滚动位移（物理像素）：{dy}", flush=True)

        # ---------- 3. 滚动后拖图标，验证坐标映射 ----------
        drag_report = None
        r = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        visible = {n: rc for n, rc in rects_h1.items()
                   if r.left + 20 * scale < rc[0] < r.right - 20 * scale
                   and r.top + 260 * scale < rc[1] < r.bottom - 60 * scale}
        print("滚动后仍在可视区的卡片：", sorted(visible), flush=True)

        if visible:
            src_name = sorted(visible)[0]
            rc = visible[src_name]
            src = (rc[0] + rc[2] / 2, rc[1] + rc[3] / 2)
            delta = (-36 * scale, -24 * scale)
            dst = (src[0] + delta[0], src[1] + delta[1])
            print(f"滚动后拖「{src_name}」：{src} -> {dst}", flush=True)
            drag(src, dst)
            time.sleep(0.4)
            shoot(hwnd, "13-drag-while-scrolled.png")

            after = labels(hwnd, names).get(src_name)
            items_now = read_json("items.json") or []
            moved_item = next((i for i in items_now if i["Name"] == src_name), None)
            drag_report = {
                "name": src_name,
                "before": rc,
                "after": after,
                "expect_delta": delta,
                "saved_xy": [moved_item.get("X"), moved_item.get("Y")] if moved_item else None,
            }
            print(f"拖后「{src_name}」矩形：{after}，落盘坐标 {drag_report['saved_xy']}", flush=True)
            results["items_after_drag"] = items_now

        # ---------- 4. 压窄，横向滚动 ----------
        resize(hwnd, int(320 * scale), int(410 * scale))
        time.sleep(1.2)
        shoot(hwnd, "14-narrow.png")
        bars_w = scrollbars(hwnd)
        print(f"压窄后滚动条：{bars_w}", flush=True)

        rects_w0 = labels(hwnd, names)
        # 直接拖横向滚动条滑块：Shift+滚轮 / HWHEEL 在 WPF 的 ScrollViewer 里都不处理。
        # 注意别用 UIA 报的 Thumb 矩形 —— ThumbStyle 有 MinHeight=26，横向时它比滚动条本身还高，
        # UIA 报的中心点落在滚动条外面，按下就丢（踩过：位移一直是 0）。
        bar = None
        for ctype, _name, rect in ui_snapshot(hwnd):
            if ctype != "ScrollBarControl":
                continue
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            if w > h * 3:  # 底部那条横向滚动条
                bar = rect
                break

        if bar is not None:
            start = (bar.left + 30, (bar.top + bar.bottom) / 2)
            drag(start, (start[0] + 130, start[1]), steps=20)
            time.sleep(0.5)
        shoot(hwnd, "15-scroll-right.png")
        rects_w1 = labels(hwnd, names)

        dx = [rects_w0[n][0] - rects_w1[n][0] for n in names if n in rects_w0 and n in rects_w1]
        print(f"横向滚动位移（物理像素）：{dx}", flush=True)

        # ---------- 5. 恢复窗口尺寸，滚动条应干净消失 ----------
        resize(hwnd, pw, ph)
        time.sleep(1.2)
        shoot(hwnd, "16-restored.png")
        bars_restored = scrollbars(hwnd)
        zones_restored = read_json("zones.json") or []
        items_restored = read_json("items.json") or []
        print(f"恢复尺寸后滚动条：{bars_restored}", flush=True)

        results.update({
            "scale": scale,
            "zones_before": zones_before,
            "zones_after_shrink": zones_after,
            "items_before": items_before,
            "items_after_shrink": items_after,
            "items_count": len(items_before),
            "data_unchanged": zones_before == zones_after and items_before == items_after,
            "scrollbars_after_shrink_height": bars_h,
            "scrollbars_after_shrink_width": bars_w,
            "vertical_shift": dy,
            "horizontal_shift": dx,
            "drag_while_scrolled": drag_report,
            "scrollbars_after_restore": bars_restored,
            "zones_after_restore": zones_restored,
            "restore_kept_layout": (zones_restored == zones_before
                                     and items_restored == (results.get("items_after_drag") or items_after)),
        })
        with open(os.path.join(SHOTS, "scroll_result.json"), "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)

        print("关闭窗口", flush=True)
        user32.PostMessageW(hwnd, 0x0010, 0, 0)
        time.sleep(1.5)
        return 0
    finally:
        if proc.poll() is None:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
