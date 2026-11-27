"""验证「拖入文件后整表重播入场」这一段。

旧版 Drop 的处理是 ReloadItems()：ObservableCollection 先 Clear 再重填，ItemsControl
因此把每张 ItemCard 都重建一遍，新控件的 Loaded 再次播 PlayEntrance()——整片按序号
错峰淡入 + 上浮一轮。移植版原先是 _items.Add 增量插入，只有新卡片动一下，其余纹丝不动，
观感差了"所有图标刷新一次"。

这里用 --drop-test 在进程内触发拖入（真实 OS 投递仍需手工验收，见 drop-probe），
记录：日志里 [entrance] replay cards=N，以及触发后连续截屏的"与基线差异"曲线，
应该先整片变空、再逐帧回落。

用法：python list-entrance-probe.py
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

from PIL import Image, ImageGrab

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.normpath(os.path.join(
    HERE, "..", "PortableDesktop.Cubit", "bin", "Debug", "net9.0-windows", "PortableDesktop.Cubit.exe"))
LOG = os.path.join(os.path.dirname(EXE), "cubit-port.log")
TITLE = "便携桌面 · Cubit 实践"

ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
u = ctypes.windll.user32

failures = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + detail) if detail else ""))
    if not ok:
        failures.append(name)


def read_log():
    try:
        with open(LOG, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except FileNotFoundError:
        return ""


def find_window(timeout=15.0):
    buf = ctypes.create_unicode_buffer(256)
    found = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def callback(hwnd, _):
        u.GetWindowTextW(hwnd, buf, 256)
        if buf.value == TITLE and u.IsWindowVisible(hwnd) and not u.IsIconic(hwnd):
            found.append(hwnd)
            return False
        return True

    deadline = time.time() + timeout
    while time.time() < deadline:
        u.EnumWindows(proto(callback), 0)
        if found:
            return found[0]
        time.sleep(0.1)
    return None


def window_rect(hwnd):
    rect = wintypes.RECT()
    u.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def thumb(hwnd):
    """抓一帧并压成小灰度图：只要"整片亮没亮"，不需要细节。"""
    box = window_rect(hwnd)
    image = ImageGrab.grab(bbox=box).convert("L").resize((96, 74), Image.BILINEAR)
    return image.tobytes()


def diff_ratio(left, right, threshold=14):
    changed = 0
    for a, b in zip(left, right):
        if abs(a - b) > threshold:
            changed += 1
    return changed / float(len(left))


def main():
    if not os.path.exists(EXE):
        print(f"FAIL exe-missing {EXE}")
        return 1

    data = tempfile.mkdtemp(prefix="cubit-entrance-")
    payload = tempfile.mkdtemp(prefix="cubit-entrance-file-")
    target = os.path.join(payload, "Cubit 入场测试.exe")
    shutil.copyfile(r"C:\Windows\System32\notepad.exe", target)

    # 用用户自己的 36 条做底：拖入后 37 张，整片重播才有辨识度
    source = os.path.join(os.environ["LOCALAPPDATA"], "PortableDesktop", "items.json")
    base = 0
    if os.path.exists(source):
        shutil.copyfile(source, os.path.join(data, "items.json"))
        with open(source, encoding="utf-8-sig") as handle:
            base = len(json.load(handle))

    if os.path.exists(LOG):
        os.remove(LOG)

    process = subprocess.Popen(
        [EXE, "--no-launch", "--topmost", "--no-state", "--data-dir", data,
         "--drop-test=" + target, "--drop-delay=5"],
        cwd=os.path.dirname(EXE))
    try:
        hwnd = find_window()
        check("窗口出现", hwnd is not None)
        if hwnd is None:
            return 1

        u.SetForegroundWindow(hwnd)
        # 等启动那一轮（整窗 260ms + 卡片 660ms）彻底播完，基线才是静止的
        time.sleep(1.6)

        frames = []
        trigger_index = None
        deadline = time.time() + 25
        while time.time() < deadline:
            if trigger_index is None and "[drop-test] trigger" in read_log():
                trigger_index = len(frames)
            frames.append((time.time(), thumb(hwnd)))
            if trigger_index is not None and len(frames) - trigger_index >= 26:
                break
            time.sleep(0.004)

        check("抓到了 drop-test 之后的帧", trigger_index is not None, f"第 {trigger_index} 帧起")

        report = re.search(r"\[entrance\] replay cards=(\d+)", read_log())
        check("日志确认重播整表", report is not None,
              report.group(0) if report else "没有 [entrance] replay")
        if report:
            check("重播覆盖全部卡片", int(report.group(1)) == base + 1,
                  f"{report.group(1)} / 期望 {base + 1}")

        if frames and trigger_index is not None:
            # 只看触发帧之后：前面那段混着启动时的整窗淡入与首轮入场
            after = [frame[1] for frame in frames[trigger_index:]]
            steps = [diff_ratio(after[i], after[i + 1]) for i in range(len(after) - 1)]
            before = frames[max(trigger_index - 1, 0)][1]
            change = max(diff_ratio(before, frame) for frame in after[:8])
            settle = steps[-1] if steps else 0
            check("重播把整片改写了一遍", change >= 0.15, f"触发后最大变化 {change:.0%}")
            # 不能拿基线当终点：多了一张卡片，网格会多出一行、滚动条也跟着变，
            # 最终画面本来就与基线不同。判"动画停了"要看相邻帧还动不动。
            check("动画结束后画面静止", settle <= 0.02, f"末两帧互差 {settle:.0%}")
            check("变化量前大后小", bool(steps) and max(steps[:10]) >= 0.03
                  and sum(steps[-4:]) / 4 < sum(steps[:10]) / 10,
                  " ".join(f"{value:.0%}" for value in steps[:20]))

        with open(os.path.join(data, "items.json"), encoding="utf-8-sig") as handle:
            items = json.load(handle)
        check("条目数 +1", len(items) == base + 1, f"{len(items)} 条")
    finally:
        process.kill()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        time.sleep(0.5)
        shutil.rmtree(data, ignore_errors=True)
        shutil.rmtree(payload, ignore_errors=True)

    print(f"\n[probe] 结论：{'全部通过' if not failures else str(len(failures)) + ' 项失败'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
