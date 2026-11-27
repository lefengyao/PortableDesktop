"""分区编辑探针：新建 / 重命名 / 删除分区，以及几何改动是否真的写回 zones.json。

比 zone-probe 多验四件事：
  1. 拖动/缩放结束后 zones.json 里的几何跟着变，且第一次写入前留了 .bak；
  2. 「+」新建分区：数量 +1、自动进入重命名、输入的名字被保存；
  3. 删除分区：卡片迁移到另一个分区，items.json 的 ZoneId 一起改（不留幽灵条目）；
  4. `--no-zone-write` 时一个字节都不写。

全程在临时目录里跑（真实 items.json 只读复制前 6 条），跑完删掉；
`--no-state` 保证不碰本版 state.json。

用法：
    python zone-edit-probe.py
    python zone-edit-probe.py --shot edit.png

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
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
VK_RETURN = 0x0D

failures = []


def check(name, condition, detail=""):
    print(("PASS " if condition else "FAIL ") + name + ("" if not detail else "  " + detail))
    if not condition:
        failures.append(name)


# ---------- 临时数据 ----------

def make_data_dir(prefix="cubit-zone-edit-"):
    data = tempfile.mkdtemp(prefix=prefix)
    with open(os.path.join(REAL_DATA, "items.json"), encoding="utf-8") as handle:
        items = json.load(handle)[:6]

    # 前 3 条归 A、后 3 条归 B：删 B 时验证"卡片会被搬走"，两边容量都够，不会被撑大
    for index, item in enumerate(items):
        item["ZoneId"] = "zone-a" if index < 3 else "zone-b"
        item["X"] = float((index % 3) * 108)
        item["Y"] = float((index // 3) * 120)

    zones = [
        {"Id": "zone-a", "Name": "分区 A", "X": 12, "Y": 12, "Width": 300, "Height": 300},
        {"Id": "zone-b", "Name": "分区 B", "X": 450, "Y": 12, "Width": 300, "Height": 300},
    ]

    settings = {
        "MainWindowLeft": 60, "MainWindowTop": 60,
        "MainWindowWidth": 820, "MainWindowHeight": 760,
        "Theme": "Light", "ZonesEnabled": True,
    }

    for name, payload in (("items.json", items), ("zones.json", zones), ("settings.json", settings)):
        with open(os.path.join(data, name), "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)

    return data


def read_json(data, name):
    path = os.path.join(data, name)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def zone_by_id(data, zone_id):
    for zone in read_json(data, "zones.json") or []:
        if zone.get("Id") == zone_id:
            return zone
    return None


def wait_until(predicate, timeout=3.0, interval=0.1):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if predicate():
                return True
        except (OSError, json.JSONDecodeError):
            pass
        time.sleep(interval)
    return False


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
    time.sleep(0.3)


def click(x, y):
    u.SetCursorPos(int(x), int(y))
    time.sleep(0.15)
    u.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.05)
    u.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    time.sleep(0.5)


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
    time.sleep(0.6)


# ---------- 键盘 ----------
# SendInput 的 unicode 模式在这台机器上送不进 GLFW（窗口是前台，但 WM_CHAR 没到
# keyboard.KeyChar 那条链上）。这里直接往窗口投 WM_CHAR：GLFW 的窗口过程会把它
# 转成 char callback，和真实键盘走同一条下游路径，只是绕开了系统输入队列。

WM_CHAR = 0x0102
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101


def send_text(hwnd, text):
    for character in text:
        ok = u.PostMessageW(hwnd, WM_CHAR, ord(character), 1)
        if not ok and "--dump" in sys.argv:
            print(f"[probe] PostMessage 失败 char={character} hwnd={hwnd}")
        time.sleep(0.06)


def send_enter(hwnd):
    u.PostMessageW(hwnd, WM_KEYDOWN, VK_RETURN, 0)
    u.PostMessageW(hwnd, WM_CHAR, 13, 1)
    u.PostMessageW(hwnd, WM_KEYUP, VK_RETURN, 0)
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


def enable_edit(origin_x, origin_y):
    """旧版只在「编辑」模式下能拖分区，探针先点工具栏右侧的「编辑」。"""
    match = re.search(r"\[hit\][^\n]*edit=(\d+),(\d+)", read_log())
    if not match:
        return False
    # 第一次点击有可能被"激活窗口"吃掉（日志里什么都没有），最多补点三次
    for _ in range(3):
        click(origin_x + int(match.group(1)), origin_y + int(match.group(2)))
        time.sleep(0.4)
        if "[zones] editing=True" in read_log():
            return True

    return False


def zone_screens():
    """[zone-screen] 是窗口内物理像素，加客户区原点才是屏幕坐标。"""
    result = {}
    for line in read_log().splitlines():
        match = re.search(
            r"\[zone-screen\] id=(\S+) name=(.+?) rect=([\d.\-]+),([\d.\-]+),([\d.\-]+),([\d.\-]+) "
            r"header=([\d.\-]+),([\d.\-]+) grip=([\d.\-]+),([\d.\-]+) delete=([\d.\-]+),([\d.\-]+)", line)
        if match:
            result[match.group(1)] = {
                "name": match.group(2),
                "header": (float(match.group(7)), float(match.group(8))),
                "grip": (float(match.group(9)), float(match.group(10))),
                "delete": (float(match.group(11)), float(match.group(12))),
            }
    return result


def last_point(tag):
    """取最后一处 `[tag] key=x,y` 的坐标；弹层位置会变，必须取最新一条。"""
    result = {}
    for line in read_log().splitlines():
        if f"[{tag}]" not in line:
            continue
        for key, x, y in re.findall(r"(\w+)=([\d.\-]+),([\d.\-]+)", line):
            result[key] = (float(x), float(y))
    return result


def shot(path):
    script = os.path.join(HERE, "rect-shot.py")
    return subprocess.call([sys.executable, script, path]) == 0


def start(data, extra=None):
    if os.path.exists(LOG):
        os.remove(LOG)
    args = [EXE, "--zones", "--no-launch", "--topmost", "--no-state", "--data-dir", data]
    if "--dump" in sys.argv:
        args.append("--log-input")
    args.extend(extra or [])
    return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def stop(process):
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()


# ---------- 主流程 ----------

def phase_write():
    data = make_data_dir()
    print(f"[probe] 临时数据 {data}")
    original_zones = read_json(data, "zones.json")
    original_items = read_json(data, "items.json")
    zone_b_items = [item["Id"] for item in original_items if item.get("ZoneId") == "zone-b"]

    process = start(data)
    try:
        screens = wait_log(r"\[zone-screen\] .*") and zone_screens()
        check("启动并画出分区", len(screens) == 2, f"{len(screens)} 个分区")
        hwnd = find_window()
        check("找到窗口", hwnd is not None)
        if len(screens) != 2 or hwnd is None:
            return []

        origin_x, origin_y = client_origin(hwnd)
        focus(hwnd)
        check("进入编辑模式", enable_edit(origin_x, origin_y))

        # 1) 拖动 A：几何必须写回文件，并在写之前留一份原始备份
        hx, hy = screens["zone-a"]["header"]
        # 拖之前先点一下标题栏：窗口刚拿到前台的第一次点击会被"激活窗口"吃掉（README 坑 19）
        focus(hwnd)
        click(origin_x + hx, origin_y + hy)
        drag(origin_x + hx, origin_y + hy, origin_x + hx + 120, origin_y + hy)
        if (zone_by_id(data, "zone-a") or {}).get("X", 0) <= 20:
            drag(origin_x + hx, origin_y + hy, origin_x + hx + 120, origin_y + hy)
        moved = wait_until(lambda: (zone_by_id(data, "zone-a") or {}).get("X", 0) > 20)
        zone_a = zone_by_id(data, "zone-a") or {}
        check("拖动后写回 zones.json", moved and zone_a.get("X", 0) > 20,
              f"X={zone_a.get('X')}")
        backup_path = os.path.join(data, "zones.json.bak")
        check("首次写入前生成 .bak", os.path.exists(backup_path))
        if os.path.exists(backup_path):
            with open(backup_path, encoding="utf-8") as handle:
                backup = json.load(handle)
            check(".bak 是改动前的原始内容",
                  backup[0]["X"] == original_zones[0]["X"] and len(backup) == 2,
                  f"X={backup[0]['X']}")

        # 2) 缩放 A：尺寸也要落盘
        width_before = zone_a.get("Width", 0)
        shift_x = (zone_a.get("X", 0) - original_zones[0]["X"]) * 2  # 缩放前 A 已经被拖走了
        gx, gy = screens["zone-a"]["grip"]
        focus(hwnd)
        drag(origin_x + gx + shift_x, origin_y + gy,
             origin_x + gx + shift_x + 60, origin_y + gy + 40)
        grown = wait_until(
            lambda: (zone_by_id(data, "zone-a") or {}).get("Width", 0) > width_before + 5)
        check("缩放后写回 zones.json", grown,
              f"W {width_before:.0f} → {(zone_by_id(data, 'zone-a') or {}).get('Width'):.0f}")

        # 3) 点「+」新建分区
        count_before = len(read_json(data, "zones.json"))
        add = last_point("hit")
        check("读到 + 按钮坐标", "add" in add, str(add))
        click(origin_x + add["add"][0], origin_y + add["add"][1])
        if len(read_json(data, "zones.json")) == count_before:
            click(origin_x + add["add"][0], origin_y + add["add"][1])  # 首次点击可能被"激活窗口"吃掉
        created = wait_until(lambda: len(read_json(data, "zones.json")) == count_before + 1)
        check("新建分区写盘", created, f"{count_before} → {len(read_json(data, 'zones.json'))}")
        check("新建后自动进入重命名", bool(wait_log(r"action=rename-begin", timeout=3)))

        new_zone = (read_json(data, "zones.json") or [])[-1]
        check("新分区按「分区 N」命名", new_zone.get("Name") == "分区 1", str(new_zone.get("Name")))

        # 4) 输入名字 → Enter 提交，名字要进文件
        time.sleep(0.4)
        send_text(hwnd, "ZONE")
        send_enter(hwnd)
        renamed = wait_until(lambda: (zone_by_id(data, new_zone["Id"]) or {}).get("Name") == "ZONE")
        check("重命名写盘", renamed, str((zone_by_id(data, new_zone["Id"]) or {}).get("Name")))
        if "--dump" in sys.argv and not renamed:
            print("\n".join(line for line in read_log().splitlines()
                            if "rename" in line or "[zone]" in line or "[input]" in line))

        # 5) 删除有卡片的分区 B：卡片搬到 A，items.json 的归属跟着改
        focus(hwnd)
        dx, dy = screens["zone-b"]["delete"]
        click(origin_x + dx, origin_y + dy)
        hits = last_point("hit-zone-delete")
        if "yes" not in hits:
            click(origin_x + dx, origin_y + dy)  # 同上：首次点击可能被吞
            hits = last_point("hit-zone-delete")
        check("弹出删除确认", "yes" in hits, str(hits))

        removed = False
        if "yes" in hits:
            click(origin_x + hits["yes"][0], origin_y + hits["yes"][1])
            removed = wait_until(lambda: zone_by_id(data, "zone-b") is None)
        check("删除分区写盘", removed)

        items_after = read_json(data, "items.json") or []
        moved_items = [item for item in items_after if item["Id"] in zone_b_items]
        check("卡片迁移到另一个分区",
              bool(moved_items) and all(item.get("ZoneId") == "zone-a" for item in moved_items),
              f"{len(moved_items)} 条 → {sorted({i.get('ZoneId') for i in moved_items})}")
        check("items.json 里不留幽灵归属",
              all(item.get("ZoneId") in {"zone-a", new_zone["Id"]} for item in items_after))

        # 6) 删掉新建的空分区，只剩一个
        screens = zone_screens()
        remaining = zone_by_id(data, "zone-a")
        if remaining is not None:
            target = next((sid for sid, z in screens.items() if z["name"] == "ZONE"), None)
            if target:
                dx, dy = screens[target]["delete"]
                click(origin_x + dx, origin_y + dy)
                hits = last_point("hit-zone-delete")
                if "yes" in hits:
                    click(origin_x + hits["yes"][0], origin_y + hits["yes"][1])
                    wait_until(lambda: len(read_json(data, "zones.json")) == 1)
        check("空分区可删除", len(read_json(data, "zones.json")) == 1,
              f"{len(read_json(data, 'zones.json'))} 个分区")

        # 7) 只剩一个分区：再点 × 必须被拒绝（旧版 MessageBox「至少保留一个分区」）
        focus(hwnd)
        screens = zone_screens()
        last = next((z for z in screens.values() if z["name"] == "分区 A"), None)
        check("读到最后一个分区的坐标", last is not None)
        if last is not None:
            dx, dy = last["delete"]
            click(origin_x + dx, origin_y + dy)
            refused = wait_until(
                lambda: "action=delete-refused" in read_log()
                and len(read_json(data, "zones.json")) == 1,
                timeout=3)
            check("拒绝删除最后一个分区", refused,
                  f"{len(read_json(data, 'zones.json'))} 个分区")

        if "--shot" in sys.argv:
            path = sys.argv[sys.argv.index("--shot") + 1]
            check("截图", shot(path), path)

        return data
    finally:
        stop(process)


def phase_readonly():
    """--no-zone-write：拖一下，文件必须一个字节都没动。"""
    data = make_data_dir("cubit-zone-ro-")
    path = os.path.join(data, "zones.json")
    with open(path, "rb") as handle:
        before = handle.read()
    mtime_before = os.path.getmtime(path)

    process = start(data, ["--no-zone-write"])
    try:
        screens = wait_log(r"\[zone-screen\] .*") and zone_screens()
        check("只读模式启动", len(screens) == 2)
        hwnd = find_window()
        if len(screens) != 2 or hwnd is None:
            return

        origin_x, origin_y = client_origin(hwnd)
        focus(hwnd)
        check("只读模式也能进入编辑", enable_edit(origin_x, origin_y))
        hx, hy = screens["zone-a"]["header"]
        drag(origin_x + hx, origin_y + hy, origin_x + hx + 100, origin_y + hy)

        with open(path, "rb") as handle:
            after = handle.read()
        check("--no-zone-write 不写 zones.json",
              after == before and os.path.getmtime(path) == mtime_before)
        check("只读模式落在日志里", "zones.json=只读 --no-zone-write" in read_log())
    finally:
        stop(process)
        shutil.rmtree(data, ignore_errors=True)


def main():
    if not os.path.exists(EXE):
        print(f"FAIL exe-missing {EXE}")
        return 1

    data = phase_write()
    if "--only-write" not in sys.argv:
        phase_readonly()
    if data:
        shutil.rmtree(data, ignore_errors=True)

    print(f"\n[probe] 结论：{'全部通过' if not failures else str(len(failures)) + ' 项失败'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
