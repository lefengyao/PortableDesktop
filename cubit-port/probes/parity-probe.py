"""验收「与旧版一比一」里曾经做不到、现在由引擎兜底的那几项。

覆盖四件事：
  1. 图标字体 —— 引擎把 Segoe MDL2 装进字体图集，界面才画得出 XAML 里那些字形
     （旧版：Text="&#xE8E5;" 等）。没有它，菜单/空状态/拖入遮罩的图标只能手画近似。
  2. 启动上浮 —— 旧版 PlayWindowEntrance：14 DIP / 340ms / CubicEase EaseOut。
     ImGui 没有全局 transform、不透明窗口里也没有画布可画，改由外壳挪窗口实现。
  3. 提示框折行 —— 旧版 ToolTip MaxWidth=320。ImGui 的 SetTooltip 不折行，
     长路径会一直往右长；这里换 BeginTooltip + 折行位置。
  4. 右键菜单图标 —— 每行左列 20 宽的图标（打开 / 文件夹 / 删除）。

数值口径：
  · scale 取日志里 [hit] 的 scale（200% 缩放下是 2）
  · 提示框宽度上限 = (320 + 左右各 10 内边距) * scale
  · 菜单行高 28、图标列 20，均已在实现里按 XAML 对齐

用法：python parity-probe.py      退出码 0 = 全过
"""
import ctypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes

from PIL import ImageChops, ImageGrab

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.normpath(os.path.join(
    HERE, "..", "PortableDesktop.Cubit", "bin", "Debug", "net9.0-windows", "PortableDesktop.Cubit.exe"))
LOG = os.path.join(os.path.dirname(EXE), "cubit-port.log")
DATA = os.path.join(os.environ.get("LOCALAPPDATA", ""), "PortableDesktop")
TITLE = "便携桌面 · Cubit 实践"

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
u = ctypes.windll.user32

failures = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("  " + detail if detail else ""))
    if not ok:
        failures.append(name)


def read_log():
    try:
        with open(LOG, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except FileNotFoundError:
        return ""


def wait_log(pattern, timeout):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if re.search(pattern, read_log()):
            return True
        time.sleep(0.1)
    return False


def find_window(timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        hwnd = u.FindWindowW(None, TITLE)
        if hwnd:
            return hwnd
        time.sleep(0.05)
    return 0


def rect_of(hwnd):
    rect = wintypes.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def grab(rect):
    return ImageGrab.grab(bbox=rect).convert("RGB")


def main():
    if not os.path.exists(EXE):
        print(f"FAIL exe-missing {EXE}")
        return 1

    scratch = tempfile.mkdtemp(prefix="cubit-parity-")
    for name in ("items.json", "zones.json", "settings.json"):
        source = os.path.join(DATA, name)
        if os.path.exists(source):
            shutil.copy2(source, os.path.join(scratch, name))

    # 第一条改成超长路径：短路径折行与不折行看不出差别，长路径才量得出 320 的上限
    import json
    items_path = os.path.join(scratch, "items.json")
    if os.path.exists(items_path):
        with open(items_path, encoding="utf-8") as handle:
            payload = json.load(handle)
        listing = payload if isinstance(payload, list) else payload.get("Items", payload)
        if listing:
            listing[0]["TargetPath"] = (
                r"D:\一个相当长的目录名用来触发折行\第二个目录也要够长\第三个目录继续加长"
                r"\第四个目录还在这里\第五层目录\最后一个文件夹\this-is-a-very-long-executable-name.exe")

            with open(items_path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)

    if os.path.exists(LOG):
        os.remove(LOG)

    process = subprocess.Popen(
        [EXE, "--no-launch", "--no-state", "--topmost", "--data-dir", scratch],
        cwd=os.path.dirname(EXE))

    try:
        # [rise] 在 Load 末尾、窗口显示之前打印：等到它就等于掐住了上浮动画的起点。
        # 直接等窗口出现不行——图集越大首帧越慢，找到窗口时动画可能已经走了小半。
        wait_log(r"\[rise\] from=", 8.0)
        hwnd = find_window(4.0)
        check("window-found", hwnd != 0)
        if not hwnd:
            return 1

        # ---------- 启动上浮：窗口刚出现时比落点低 14 DIP，之后单调抬回 ----------
        tops = []
        start = time.time()
        while time.time() - start < 1.4:
            tops.append(rect_of(hwnd)[1])
            time.sleep(0.02)
        final_top = tops[-1]
        highest = max(tops)
        # scale 从日志里取；日志在 Load 里就写了，此时一定有
        wait_log(r"\[hit\]", 3.0)
        scale_match = re.findall(r"\[hit\][^\n]*scale=([\d.]+)", read_log())
        scale = float(scale_match[-1]) if scale_match else 1.0
        expected = 14 * scale
        check("rise-distance", abs((highest - final_top) - expected) <= 3,
              f"实测 {highest - final_top}px / 期望 {expected:.0f}px")
        check("rise-settles-downward", tops[-1] == min(tops), f"final={final_top} min={min(tops)}")

        # ---------- 图标字体 ----------
        check("icon-font-loaded", "[icon-font] available=True" in read_log())

        # ---------- 提示框折行 ----------
        hits = re.findall(r"\[hit-card\][^\n]*center=(\d+),(\d+)", read_log())
        check("card-hit-available", bool(hits), f"{len(hits)} 张卡")
        if hits:
            left, top, right, bottom = rect_of(hwnd)
            cx, cy = int(hits[0][0]), int(hits[0][1])

            # 先拍"没悬停"的基线：气泡是唯一会新出现的东西，用差分找它比按颜色筛稳得多
            # （卡片图标里本来就有接近纯黑的像素，按颜色筛会把它们全算进来）
            u.SetCursorPos(left + 12, bottom - 24)
            time.sleep(0.5)
            base = grab((left, top, right, bottom))

            u.SetCursorPos(left + cx, top + cy)
            time.sleep(1.4)  # ImGui 的悬停延迟 + 折行绘制
            shot = grab((left, top, right, bottom))

            diff = ImageChops.difference(base, shot).convert("L")
            # 悬停的这张卡自己会放大、阴影变深，把它从差分里抹掉
            diff.paste(0, (cx - int(60 * scale), cy - int(70 * scale),
                           cx + int(60 * scale), cy + int(70 * scale)))
            mask = diff.point(lambda value: 255 if value >= 10 else 0)
            box = mask.getbbox()
            check("tooltip-drawn", box is not None, f"bbox={box}")

            # 宽度与行数直接读界面自己量的值。像素差分只看"有没有画出来"：
            # 换过字体之后，网格里轻微重绘也会被差分算进去，量不出提示框的边界。
            # 只认带路径的那条：鼠标经过标题栏按钮时也会弹 "最小化" 之类的短提示。
            measured = [row for row in
                        re.findall(r"\[tooltip\] w=([\d.]+) h=([\d.]+) text=(.*)", read_log())
                        if "\\" in row[2] or ".exe" in row[2]]
            check("tooltip-measured", bool(measured),
                  f"w={measured[-1][0]} h={measured[-1][1]}" if measured else "没有带路径的 [tooltip] 行")
            if measured:
                span = float(measured[-1][0])
                height = float(measured[-1][1])
                limit = (320 + 20) * scale + 6
                lines = height / max(1.0, 16 * scale)
                check("tooltip-width-capped", span <= limit, f"{span:.0f}px <= {limit:.0f}px")
                # 只有撞到上限附近才谈得上折行；短路径一行反而是对的
                if span >= limit * 0.85:
                    check("tooltip-wrapped", lines >= 1.8, f"约 {lines:.1f} 行")
                else:
                    check("tooltip-wrapped", True, f"单行 {span:.0f}px，未触上限")

        # ---------- 右键菜单图标 ----------
        if hits:
            u.mouse_event(0x0008, 0, 0, 0, 0)
            time.sleep(0.08)
            u.mouse_event(0x0010, 0, 0, 0, 0)
            time.sleep(0.6)
            left, top, right, bottom = rect_of(hwnd)
            shot = grab((left, top, right, bottom))
            pixels = shot.load()
            # 菜单左上角就是右键落点；图标列 = 边距 4 + 内边距 9 起的 20 宽
            menu_x, menu_y = cx, cy
            ink = 0
            for y in range(menu_y, min(bottom, menu_y + int(110 * scale))):
                for x in range(menu_x + int(13 * scale), menu_x + int(29 * scale)):
                    r, g, b = pixels[x, y]
                    if r < 120 and g < 120:  # 前景色（深紫）与删除红都会落在这条线里
                        ink += 1
            check("menu-icons-ink", ink > 300, f"{ink} 个图标像素")
            u.SetCursorPos(left + 20, top + 20)  # 移开，收起菜单
    finally:
        try:
            process.terminate()
        except Exception:
            pass
        shutil.rmtree(scratch, ignore_errors=True)

    print()
    if failures:
        print("FAILED: " + ", ".join(failures))
        return 1

    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
