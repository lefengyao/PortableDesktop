"""真鼠标点卡片，验证"启动目标程序"这条通路真的通。

做法：临时数据目录里只放一个条目，目标是一个一次性 .bat——
点中它就把一个标记文件写出来，然后自己退出（不弹常驻窗口、不留进程）。
标记文件出现 = Process.Start 真的执行了目标，而不是只在状态栏写了句"已启动"。

同时做反向对照：同一份数据用 `--no-launch` 再跑一遍，标记文件必须不出现。

不碰真实数据：`--data-dir` 指到临时目录，状态文件用环境变量挪走。

用法：python launch-probe.py
退出码：0 全过；1 有断言失败。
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

TITLE = "便携桌面 · Cubit 实践"
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

failures = []


def check(name, condition, detail=""):
    print(("PASS " if condition else "FAIL ") + name + ("" if not detail else "  " + detail))
    if not condition:
        failures.append(name)


def make_data_dir():
    data = tempfile.mkdtemp(prefix="cubit-launch-")

    # 一次性脚本：写完标记就退。用绝对路径，避免 %~dp0 受工作目录影响
    marker = os.path.join(data, "launched.txt")
    bat = os.path.join(data, "launch-once.bat")
    with open(bat, "w", encoding="ascii", newline="\r\n") as handle:
        handle.write("@echo off\n")
        handle.write(f'> "{marker}" echo ok\n')
        handle.write("exit /b 0\n")

    items = [{
        "Id": "probe-launch",
        "Name": "启动测试",
        "TargetPath": bat,
        "IconPath": "",
        "IconIndex": 0,
        "X": 0,
        "Y": 0,
        "ZoneId": None,
    }]
    settings = {
        "MainWindowLeft": 90, "MainWindowTop": 90,
        "MainWindowWidth": 620, "MainWindowHeight": 560,
        "Theme": "Light", "ZonesEnabled": False,
    }

    for name, payload in (("items.json", items), ("zones.json", []), ("settings.json", settings)):
        with open(os.path.join(data, name), "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)

    return data, bat, marker


# ---------- 窗口与鼠标 ----------

u.GetForegroundWindow.restype = wintypes.HWND
u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
u.GetWindowThreadProcessId.restype = wintypes.DWORD
u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
u.SetForegroundWindow.argtypes = [wintypes.HWND]
u.BringWindowToTop.argtypes = [wintypes.HWND]
u.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
u.mouse_event.argtypes = [wintypes.DWORD, ctypes.c_int, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p]
u.IsIconic.argtypes = [wintypes.HWND]
u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]


def find_window(timeout=20):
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
    if u.GetForegroundWindow() == hwnd:
        return
    foreground = u.GetForegroundWindow()
    fg_thread = u.GetWindowThreadProcessId(foreground, None)
    our_thread = u.GetWindowThreadProcessId(hwnd, None)
    u.AttachThreadInput(fg_thread, our_thread, True)
    u.SetForegroundWindow(hwnd)
    u.BringWindowToTop(hwnd)
    u.AttachThreadInput(fg_thread, our_thread, False)
    time.sleep(0.3)


def ensure_foreground(hwnd, tries=5):
    """抢前台偶尔会失败（别的窗口正在抢）；前台不是我们就再试，别盲点。"""
    for _ in range(tries):
        focus(hwnd)
        if u.GetForegroundWindow() == hwnd:
            return True
        time.sleep(0.3)
    return u.GetForegroundWindow() == hwnd


def click(x, y):
    u.SetCursorPos(int(x), int(y))
    time.sleep(0.15)
    u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.05)
    u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.6)


def read_log():
    try:
        with open(LOG, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except FileNotFoundError:
        return ""


def wait_pattern(pattern, timeout=25):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if re.search(pattern, read_log()):
            return True
        time.sleep(0.2)
    return False


def launch(data, state_path, extra=None):
    env = dict(os.environ)
    env["PORTABLE_DESKTOP_CUBIT_STATE"] = state_path
    args = [EXE, "--topmost", "--data-dir", data] + (extra or [])
    return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)


def stop(process):
    if process is None:
        return
    process.terminate()
    try:
        process.wait(timeout=6)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=6)
    time.sleep(1.0)


def main():
    if not os.path.exists(EXE):
        print(f"FAIL exe-missing {EXE}")
        return 1

    stale = find_window(timeout=0.5)
    if stale:
        print("FAIL 已有「便携桌面 · Cubit 实践」实例在跑，先关掉再测")
        return 1

    data, bat, marker = make_data_dir()
    work = tempfile.mkdtemp(prefix="cubit-launch-state-")
    state_path = os.path.join(work, "state.json")
    print(f"[probe] 临时数据 {data}")
    print(f"[probe] 目标脚本 {bat}")

    if os.path.exists(LOG):
        os.remove(LOG)

    first = second = None
    try:
        # ---- 正向：允许启动，点第一张卡片 ----
        first = launch(data, state_path)
        if not wait_pattern(r"\[hit-card\]"):
            check("启动并画出卡片", False, "没等到 [hit-card]")
            return 1
        check("启动并画出卡片", True)

        hwnd = find_window()
        check("找到窗口", hwnd is not None)
        if hwnd is None:
            return 1
        ox, oy = client_origin(hwnd)
        check("窗口已在前台", ensure_foreground(hwnd))
        # 首帧之后窗口还在重建交换链，等它稳一帧再点，否则点击可能落在"还没接上"的帧里
        time.sleep(1.0)

        match = re.search(r"\[hit-card\] id=(\S+) name=(.+?) center=(\d+),(\d+)", read_log())
        check("读到第一张卡片的中心", bool(match), match.group(0) if match else "没有 [hit-card]")
        if not match:
            return 1
        cx, cy = int(match.group(3)), int(match.group(4))

        check("点击前标记文件不存在", not os.path.exists(marker))
        click(ox + cx, oy + cy)

        launched = wait_pattern(r"\[cubit-port\] launch " + re.escape(bat), timeout=4)
        if not launched:
            # 第一次点击可能被"激活窗口"吃掉，补一次再判定
            print("[probe] 首次点击没有触发启动，补点一次")
            click(ox + cx, oy + cy)
            launched = wait_pattern(r"\[cubit-port\] launch " + re.escape(bat), timeout=8)
        check("日志记下 launch 和真实路径", launched)
        deadline = time.time() + 10
        while time.time() < deadline and not os.path.exists(marker):
            time.sleep(0.2)
        check("目标程序真的跑起来了（标记文件出现）", os.path.exists(marker), marker)
        if os.path.exists(marker):
            with open(marker, encoding="ascii", errors="replace") as handle:
                check("标记文件内容正确", handle.read().strip() == "ok")

        time.sleep(0.5)
        stop(first)
        first = None

        # ---- 反向：--no-launch，同样的点法必须被拦住 ----
        if os.path.exists(marker):
            os.remove(marker)
        if os.path.exists(LOG):
            os.remove(LOG)

        second = launch(data, state_path, ["--no-launch"])
        if not wait_pattern(r"\[hit-card\]"):
            check("第二轮启动并画出卡片", False, "没等到 [hit-card]")
            return 1
        hwnd = find_window()
        check("第二轮找到窗口", hwnd is not None)
        if hwnd is None:
            return 1
        ox, oy = client_origin(hwnd)
        ensure_foreground(hwnd)
        time.sleep(0.8)
        match = re.search(r"\[hit-card\] id=(\S+) name=(.+?) center=(\d+),(\d+)", read_log())
        if not match:
            check("第二轮读到卡片中心", False)
            return 1
        click(ox + int(match.group(3)), oy + int(match.group(4)))

        check("--no-launch 日志记下拦截",
              wait_pattern(r"\[cubit-port\] launch-blocked " + re.escape(bat), timeout=10))
        time.sleep(1.0)
        check("--no-launch 时目标没有启动", not os.path.exists(marker), marker)

        print(f"\n[probe] 结论：{'全部通过' if not failures else str(len(failures)) + ' 项失败'}")
        return 1 if failures else 0
    finally:
        stop(first)
        stop(second)
        shutil.rmtree(data, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
