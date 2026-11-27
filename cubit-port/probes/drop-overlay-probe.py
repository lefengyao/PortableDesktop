"""验证「拖入文件时的整片遮罩」（旧版 DropOverlay）与 OLE 接收器。

自动验收只做能在无人值守下稳定复现的部分：
  1. [drop-target] registered —— OLE 接收器挂上了窗口（RegisterDragDrop 返回 S_OK，
     说明 OLE 确实从我们的对象上查到了 IDropTarget）
  2. OleDropTargetInterface 属性非零 —— 这正是系统在拖放时用来找接收器的那个属性
  3. WM_DROPFILES 已关 —— 两套机制不会抢同一个投放
  4. 遮罩画得对：起两次实例（一次 --drop-hover 点亮，一次不点亮），逐像素比
     · 内容区有染色差异，标题栏与工具条一处都不变
     · 差异幅度停在中间调（是"染色"不是"盖死"，卡片仍透得出来）
  5. 真实 items.json 一个字节都没动

"文件真的拖进来时 OLE 会不会回调"这一步没法自动验：OLE 的拖放循环只认真实用户手势，
合成输入的拖放源进不去（试过 WinForms DoDragDrop、自实现 IDropSource + 鼠标捕获 +
自己按住左键，DoDragDrop 一路卡在不回调的位置）。所以这条留给手工：从资源管理器
拖一个文件到面板上，遮罩应该亮起、松手后多一张卡片。

用法：python drop-overlay-probe.py [--keep]
截图：docs/cubit-drop-overlay.png（文档里那张就是它出的）
"""
import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.normpath(os.path.join(
    HERE, "..", "PortableDesktop.Cubit", "bin", "Debug", "net9.0-windows", "PortableDesktop.Cubit.exe"))
LOG = os.path.join(os.path.dirname(EXE), "cubit-port.log")
SHEET = os.path.normpath(os.path.join(HERE, "..", "docs", "cubit-drop-overlay.png"))
DATA = os.path.join(os.environ.get("LOCALAPPDATA", ""), "PortableDesktop")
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


def wait_log(pattern, timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if re.search(pattern, read_log()):
            return True
        time.sleep(0.1)
    return False


def find_window(timeout=10.0):
    buf = ctypes.create_unicode_buffer(256)
    found = []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def callback(hwnd, _):
        u.GetWindowTextW(hwnd, buf, 256)
        if buf.value == TITLE and u.IsWindowVisible(hwnd):
            found.append(hwnd)
            return False
        return True

    deadline = time.time() + timeout
    while time.time() < deadline:
        found.clear()
        u.EnumWindows(proto(callback), 0)
        if found:
            return found[0]
        time.sleep(0.2)
    return None


def collect(data_dir):
    """把真实数据复制到临时目录：探针只准在副本上动手。"""
    scratch = tempfile.mkdtemp(prefix="cubit-dnd-")
    for name in ("items.json", "zones.json", "settings.json"):
        source = os.path.join(data_dir, name)
        if os.path.exists(source):
            shutil.copy2(source, os.path.join(scratch, name))
    return scratch


def launch(data_dir, extra=()):
    if os.path.exists(LOG):
        try:
            os.remove(LOG)
        except OSError:
            pass
    process = subprocess.Popen(
        [EXE, "--no-launch", "--topmost", "--no-state", "--data-dir", data_dir] + list(extra),
        cwd=os.path.dirname(EXE))
    return process


def stop(process):
    if process is None:
        return
    process.kill()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass
    time.sleep(0.6)


def grab(out):
    """复用 shot.py：按标题找窗口、PrintWindow 抓客户区。"""
    result = subprocess.run([sys.executable, os.path.join(HERE, "shot.py"), out],
                            capture_output=True, text=True)
    return os.path.exists(out) and "saved" in result.stdout


def read_last(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            lines = [line.strip() for line in handle if line.strip()]
        return lines[-1] if lines else ""
    except FileNotFoundError:
        return ""


def static_mode(keep):
    scratch = collect(DATA)
    real_items = os.path.join(DATA, "items.json")
    real_digest = None
    if os.path.exists(real_items):
        with open(real_items, "rb") as handle:
            real_digest = hashlib.md5(handle.read()).hexdigest()

    from PIL import Image, ImageChops

    process = None
    try:
        # —— 有遮罩 ——
        process = launch(scratch, ["--drop-hover"])
        hwnd = find_window()
        check("window", hwnd is not None)
        if hwnd is None:
            return 1

        check("registered", wait_log(r"\[drop-target\] registered", 15.0))
        text = read_log()
        prop = re.search(r"\[drop-target\] target-prop=0x([0-9A-Fa-f]+)", text)
        check("target-prop", bool(prop) and int(prop.group(1), 16) != 0,
              "OleDropTargetInterface=" + (prop.group(1) if prop else "n/a"))
        check("legacy-path-off", "[drop-target] legacy-accept-files=off" in text,
              "WM_DROPFILES 已关，避免两套机制抢同一个投放")

        check("overlay-show", wait_log(r"\[drop-overlay\] show", 6.0))
        # 等两件事：遮罩淡入（140ms）、工具条的临时状态文案回落到默认说明（2.4s）。
        # 基线那次没点亮遮罩，拍得晚；两次拍的时刻必须对齐，否则差分会把工具条上
        # 那句会变的提示文字算成"遮罩盖到了工具条"
        time.sleep(3.2)
        check("shot-tinted", grab(SHEET))
        scale_hit = re.findall(r"\[cubit-port\] hwnd=[^\n]*scale=([\d.]+)", read_log())
        check("scale-known", bool(scale_hit), "scale=" + (scale_hit[-1] if scale_hit else "?"))
        scale = float(scale_hit[-1]) if scale_hit else 1.0
    finally:
        stop(process)

    try:
        # —— 无遮罩（基线）——
        process = launch(scratch)
        check("window-plain", find_window() is not None)
        time.sleep(3.2)
        plain = os.path.join(tempfile.mkdtemp(prefix="cubit-plain-"), "plain.png")
        check("shot-plain", grab(plain))
    finally:
        stop(process)

    tinted = Image.open(SHEET).convert("RGB")
    base = Image.open(plain).convert("RGB")
    if tinted.size != base.size:
        check("same-size", False, f"{base.size} vs {tinted.size}")
        return 1

    diff = ImageChops.difference(base, tinted)
    # 阈值过滤再求外框：两次启动之间总有一两个抗锯齿像素在跳（工具条上实测差 2），
    # 那种噪声不该被当成"遮罩盖到了标题栏"
    solid = diff.convert("L").point(lambda value: 255 if value >= 8 else 0)
    bbox = solid.getbbox()
    content_top = int(86 * scale)  # 48 标题栏 + 2 + 34 工具条 + 2
    check("overlay-drawn", bbox is not None and bbox[3] > bbox[1] + 40, f"bbox={bbox}")
    check("overlay-below-toolbar", bbox is None or bbox[1] >= content_top - 4,
          f"bbox-top={bbox[1] if bbox else None} content-top={content_top}")
    # 染色而不是盖死：整片差异里，中位数应该停在浅染色那一档。
    # 不能只看峰值——遮罩上的文案是全不透明画的，字重一变粗，峰值就冲到 200 以上，
    # 但那几个像素不代表整片遮罩的透明度。
    peak = diff.convert("L").getextrema()[1]
    histogram = diff.convert("L").histogram()
    changed = sum(histogram[8:])
    median = 0
    if changed:
        acc = 0
        for value in range(8, 256):
            acc += histogram[value]
            if acc >= changed * 0.5:
                median = value
                break
    check("overlay-is-tint", changed > 0 and median < 90, f"median-delta={median} peak={peak}")

    if real_digest is not None and os.path.exists(real_items):
        with open(real_items, "rb") as handle:
            check("real-data-untouched", hashlib.md5(handle.read()).hexdigest() == real_digest,
                  "真实 items.json 的 md5 未变")

    if not keep:
        shutil.rmtree(scratch, ignore_errors=True)
    return 0


def main():
    keep = "--keep" in sys.argv
    if not os.path.exists(EXE):
        print(f"FAIL exe-missing {EXE}")
        return 1

    code = static_mode(keep)

    print()
    if failures:
        print("FAILED: " + ", ".join(failures))
        return 1
    print("ALL PASS")
    return code


if __name__ == "__main__":
    sys.exit(main())
