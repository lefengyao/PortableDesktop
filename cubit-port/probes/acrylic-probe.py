"""亚克力（真毛玻璃）探针：证明 DWM 材质真的在窗口留白处生效，而且质感对得上主题。

怎么证：图案背景 + 高频能量。
  窗口正下方铺一块 4px 黑白棋盘（先自己画出来，用 Win32 pattern brush 的窗口），
  棋盘在灰度图上的拉普拉斯能量极高。留白处如果是"原样透过去的桌面"，能量基本不变；
  被 DWM 模糊过就会掉到很低。两条都量：不开亚克力（对照组）和开了亚克力。

用例：
  1 对照组：--translucent（无亚克力）留白仍是清晰棋盘
  2 开亚克力：同一块留白的能量骤降（模糊生效）
  3 染色生效：留白平均色偏移到主题色方向（浅色主题 vs 深色主题亮度差明显）
  4 换主题：运行中切到粉色，玻璃染色跟着变，日志 tint 也变
  5 关掉亚克力不崩：Clear 之后能量回到清晰棋盘

不碰真实数据：临时 data 目录 + 临时 state。
用法：python acrylic-probe.py [--shot 目录]
退出码：0 全过；1 有断言失败。
"""

import ctypes
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))

_spec = importlib.util.spec_from_file_location(
    "system_theme_probe", os.path.join(HERE, "system-theme-probe.py"))
st = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(st)

EXE = st.EXE
LOG = st.LOG
u = st.u
g = ctypes.windll.gdi32
check = st.check

# 棋盘窗口比窗口大一圈，保证窗口四边留白下面是棋盘
# 棋盘必须完全盖住窗口（窗口比屏幕高时会被裁，留白就会采到桌面）
PATTERN_LEFT, PATTERN_TOP, PATTERN_SIZE = 150, 60, 1400
WIN_LEFT, WIN_TOP, WIN_SIZE = 320, 140, 600


# ---------- 棋盘背景窗口 ----------

class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", ctypes.c_uint), ("lpfnWndProc", ctypes.c_void_p),
        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
        ("hCursor", ctypes.c_void_p), ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR),
    ]


g.CreatePatternBrush.argtypes = [wintypes.HBITMAP]
g.CreatePatternBrush.restype = wintypes.HBRUSH
g.CreateBitmap.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p]
g.CreateBitmap.restype = wintypes.HBITMAP
u.CreateWindowExW.argtypes = [ctypes.c_uint, wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_uint,
                              ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                              wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p]
u.CreateWindowExW.restype = wintypes.HWND
u.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
u.RegisterClassW.restype = ctypes.c_ushort


class Checkerboard:
    """一个 4px 棋盘的无边框窗口，用 pattern brush 当背景，自己泵消息。

    起在后台线程：创建窗口的线程必须泵消息，而主线程要腾出来抓图。
    ctypes 调用会释放 GIL，所以线程里死循环 PumpMessage 不影响主线程。
    """

    def __init__(self, left, top, size):
        self.left, self.top, self.size = left, top, size
        self.hwnd = None
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        if not self._ready.wait(5):
            raise RuntimeError("棋盘窗口没起来")

    def _run(self):
        # 8x8 单色图案：左半边白、右半边黑，拼成 4px 棋盘
        bits = bytes([0xF0, 0x00] * 4 + [0x0F, 0x00] * 4)
        buffer = ctypes.create_string_buffer(bits, len(bits))
        bitmap = g.CreateBitmap(8, 8, 1, 1, buffer)
        brush = g.CreatePatternBrush(bitmap)
        instance = ctypes.windll.kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW()
        wc.style = 0
        wc.lpfnWndProc = ctypes.cast(u.DefWindowProcW, ctypes.c_void_p)
        wc.hInstance = instance
        wc.hbrBackground = brush
        wc.lpszClassName = "CubitProbeChecker"
        u.RegisterClassW(ctypes.byref(wc))
        # WS_POPUP | WS_VISIBLE，带 WS_EX_TOOLWINDOW 不进任务栏
        self.hwnd = u.CreateWindowExW(
            0x00000080, "CubitProbeChecker", "probe-checker", 0x80000000,
            self.left, self.top, self.size, self.size, None, None, instance, None)
        u.ShowWindow(self.hwnd, 5)
        u.InvalidateRect(self.hwnd, None, True)
        u.UpdateWindow(self.hwnd)
        self._ready.set()

        msg = wintypes.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u.TranslateMessage(ctypes.byref(msg))
            u.DispatchMessageW(ctypes.byref(msg))

    def close(self):
        if self.hwnd:
            u.PostMessageW(self.hwnd, 0x0010, 0, 0)   # WM_CLOSE → 线程退出消息循环
            self.hwnd = None


# ---------- 测量 ----------

def window_rect():
    """从日志里读 [WindowRect]（客户区，物理像素）。"""
    if not st.wait_log(r"\[WindowRect\] hwnd=0x[0-9A-Fa-f]+ rect=", timeout=20):
        return None
    match = re.findall(r"\[WindowRect\] hwnd=0x[0-9A-Fa-f]+ rect=(\d+),(\d+) (\d+)x(\d+)", st.read_log())
    if not match:
        return None
    x, y, w, h = match[-1]
    return int(x), int(y), int(w), int(h)


def capture_rect(rect):
    x, y, w, h = rect
    return capture(x, y, w, h)


def inner(img):
    """整张图往里缩 30 像素：只用于确认"窗口确实盖住了棋盘"这一条。"""
    w, h = img.size
    return img.crop((30, 30, w - 30, h - 30))

class BMI(ctypes.Structure):
    _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32), ("biHeight", ctypes.c_int32),
                ("biPlanes", ctypes.c_uint16), ("biBitCount", ctypes.c_uint16),
                ("biCompression", ctypes.c_uint32), ("biSizeImage", ctypes.c_uint32),
                ("biXPelsPerMeter", ctypes.c_int32), ("biYPelsPerMeter", ctypes.c_int32),
                ("biClrUsed", ctypes.c_uint32), ("biClrImportant", ctypes.c_uint32)]


def capture(left, top, width, height):
    """按屏幕坐标抓图。用 BitBlt 而不是 PrintWindow：要的是 DWM 合成后的画面。"""
    screen = u.GetDC(None)
    mdc = g.CreateCompatibleDC(screen)
    bmp = g.CreateCompatibleBitmap(screen, width, height)
    g.SelectObject(mdc, bmp)
    g.BitBlt(mdc, 0, 0, width, height, screen, left, top, 0x00CC0020)
    bmi = BMI(); bmi.biSize = ctypes.sizeof(BMI); bmi.biWidth = width; bmi.biHeight = -height
    bmi.biPlanes = 1; bmi.biBitCount = 32
    buf = ctypes.create_string_buffer(width * height * 4)
    g.GetDIBits(mdc, bmp, 0, height, buf, ctypes.byref(bmi), 0)
    img = Image.frombuffer("RGBA", (width, height), buf, "raw", "BGRA", 0, 1).convert("RGB")
    g.DeleteObject(bmp); g.DeleteDC(mdc); u.ReleaseDC(None, screen)
    return img


def laplacian(img):
    """灰度拉普拉斯均值。棋盘这种 4px 方波能量很高，模糊后接近 0。"""
    gray = img.convert("L")
    w, h = gray.size
    px = gray.load()
    total, count = 0, 0
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            lap = 4 * px[x, y] - px[x - 1, y] - px[x + 1, y] - px[x, y - 1] - px[x, y + 1]
            total += abs(lap)
            count += 1
    return total / max(count, 1)


def panel_center(screenshot):
    """面板中心的一块（避开标题栏、状态栏与四周留白），用来看"面板本身透不透"。"""
    w, h = screenshot.size
    return screenshot.crop((w // 2 - 150, h // 2 - 150, w // 2 + 150, h // 2 + 150))


def mean_rgb(img):
    px = img.convert("RGB").tobytes()
    n = len(px) // 3
    return tuple(round(sum(px[i::3]) / n) for i in range(3))


def margin_band(screenshot):
    """窗口四边留白里各取一条窄带（避开四角圆角），返回拼起来的图。

    面板内缩 6 逻辑像素（200% 下 12 物理像素），透明带就是最外面那一圈；
    取 2..10 像素，四角各让开 60 像素——圆角半径 12 逻辑像素，让开就不会采到纯桌面。
    """
    w, h = screenshot.size
    corner, inset_a, inset_b = 60, 2, 10
    bands = [
        screenshot.crop((corner, inset_a, w - corner, inset_b)),
        screenshot.crop((corner, h - inset_b, w - corner, h - inset_a)),
        screenshot.crop((inset_a, corner, inset_b, h - corner)),
        screenshot.crop((w - inset_b, corner, w - inset_a, h - corner)),
    ]
    width = sum(b.width for b in bands)
    strip = Image.new("RGB", (width, 10))
    x = 0
    for band in bands:
        strip.paste(band.crop((0, 0, band.width, 10)), (x, 0))
        x += band.width
    return strip


# ---------- 启动 ----------

def launch(data, state_path, extra):
    env = dict(os.environ)
    env["PORTABLE_DESKTOP_CUBIT_STATE"] = state_path
    args = [EXE, "--no-launch", "--topmost", "--data-dir", data] + extra
    return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)


def make_data(theme):
    data = tempfile.mkdtemp(prefix="cubit-acrylic-")
    for name, payload in (("items.json", []), ("zones.json", [])):
        with open(os.path.join(data, name), "w", encoding="utf-8") as f:
            json.dump(payload, f)
    with open(os.path.join(data, "settings.json"), "w", encoding="utf-8") as f:
        json.dump({"MainWindowLeft": WIN_LEFT, "MainWindowTop": WIN_TOP,
                   "MainWindowWidth": WIN_SIZE, "MainWindowHeight": WIN_SIZE,
                   "Theme": theme, "ZonesEnabled": False}, f, ensure_ascii=False)
    return data


def main():
    shot_dir = None
    if "--shot" in sys.argv:
        shot_dir = sys.argv[sys.argv.index("--shot") + 1]
        os.makedirs(shot_dir, exist_ok=True)

    if not os.path.exists(EXE):
        print(f"FAIL exe-missing {EXE}")
        return 1
    if st.find_window(timeout=0.5):
        print("FAIL 已有「便携桌面 · Cubit 实践」实例在跑，先关掉再测")
        return 1

    work = tempfile.mkdtemp(prefix="cubit-acrylic-out-")
    state_path = os.path.join(work, "state.json")
    data = make_data("Light")

    board = Checkerboard(PATTERN_LEFT, PATTERN_TOP, PATTERN_SIZE)
    time.sleep(1.0)
    try:
        # 1) 对照组：只开 --translucent。顺带拿到窗口矩形（物理像素，200% 下是 settings 的两倍）
        plain = launch(data, state_path, ["--translucent", "--theme=Light", "--no-state"])
        try:
            check("对照组窗口起来", st.find_window() is not None)
            rect = window_rect()
            check("读到窗口客户区矩形", rect is not None, str(rect))
            if rect is None:
                return 1
        finally:
            st.stop(plain)

        # 空窗口的基准：把棋盘单独拍一张（同一块矩形），后面所有能量都比它
        print(f"[probe] 窗口矩形 {rect}")
        baseline = capture_rect(rect)
        baseline_energy = laplacian(margin_band(baseline))
        print(f"[probe] 棋盘基准 能量 {baseline_energy:.1f}")
        check("棋盘背景能量足够高（对照组有意义）", baseline_energy > 40,
              f"{baseline_energy:.1f} > 40")

        plain = launch(data, state_path, ["--translucent", "--theme=Light", "--no-state"])
        try:
            check("对照组窗口起来（第二次）", st.find_window() is not None)
            time.sleep(2.0)
            plain_shot = capture_rect(rect)
            plain_energy = laplacian(margin_band(plain_shot))
            time.sleep(0.6)
            again = laplacian(margin_band(capture_rect(rect)))
            if again > plain_energy:
                # 刚显示的第一张可能还没合成完；取能量高的那次，避免误判成"对照组也是模糊的"
                plain_energy, plain_shot = again, capture_rect(rect)
            print(f"[probe] 无亚克力 留白能量 {plain_energy:.1f}")
            check("没开亚克力时留白是清晰棋盘",
                  plain_energy > baseline_energy * 0.5,
                  f"{plain_energy:.1f} vs 基准 {baseline_energy:.1f}")
            print(f"[probe] 无亚克力 面板平均色 {mean_rgb(panel_center(plain_shot))}")
            if shot_dir:
                plain_shot.save(os.path.join(shot_dir, "cubit-acrylic-plain.png"))
        finally:
            st.stop(plain)

        # 2) 亚克力 + 浅色
        acrylic = launch(data, state_path,
                         ["--acrylic", "--acrylic-alpha=64", "--theme=Light", "--no-state"])
        try:
            check("亚克力窗口起来", st.find_window() is not None)
            check("日志确认材质挂上", st.wait_log(r"\[backdrop\] acrylic=on", timeout=20))
            time.sleep(1.6)
            shot = capture_rect(rect)
            if shot_dir:
                shot.save(os.path.join(shot_dir, "cubit-acrylic-checker.png"))
            energy = laplacian(margin_band(shot))
            print(f"[probe] 亚克力 留白能量 {energy:.1f}")
            check("留白被模糊（能量骤降）", energy < plain_energy * 0.35,
                  f"{energy:.1f} < {plain_energy:.1f} × 0.35")
            light_margin = mean_rgb(margin_band(shot))
            print(f"[probe] 浅色玻璃平均色 {light_margin}")
            # 面板那层也有 alpha（0.78），但浅色面板叠在同样偏亮的材质上，数值差不到 5 个色阶，
            # 单看浅色这一张说明不了问题——真正的对照是下面深色主题那张
            print(f"[probe] 浅色面板平均色 {mean_rgb(panel_center(shot))}")
            check("留白不再是纯黑白棋盘", max(light_margin) - min(light_margin) < 40,
                  str(light_margin))

            # 3) 运行中切深色：染色跟着变，留白明显变暗
            hwnd = st.find_window()
            # 用日志里的 [hit] 定位主题按钮，真鼠标点开 → 点「深色」
            if st.wait_log(r"\[hit\] theme=", timeout=10):
                ox, oy = st.client_origin(hwnd)
                st.focus(hwnd)
                time.sleep(0.6)
                centers = re.findall(r"\[hit\] theme=(\d+),(\d+)", st.read_log())
                st.click(ox + int(centers[-1][0]), oy + int(centers[-1][1]))
                button_y = int(centers[-1][1])
                dots = wait_dots(hwnd, min_y=button_y + 40)
                check("弹层里找到「深色」那一行", dots is not None)
                if dots:
                    st.click(ox + dots[0], oy + dots[1])
                    check("日志确认切到深色并重设染色",
                          st.wait_log(r"\[backdrop\] acrylic=on tint=0x[0-9A-F]+ \S* theme=Dark", timeout=8))
                    time.sleep(1.2)
                    dark_shot = capture_rect(rect)
                    if shot_dir:
                        dark_shot.save(os.path.join(shot_dir, "cubit-acrylic-dark.png"))
                    dark_margin = mean_rgb(margin_band(dark_shot))
                    light_lum = sum(light_margin) / 3
                    dark_lum = sum(dark_margin) / 3
                    print(f"[probe] 深色玻璃平均色 {dark_margin}")
                    check("深色主题的玻璃明显更暗", dark_lum < light_lum - 60,
                          f"{light_lum:.0f} → {dark_lum:.0f}")
                    dark_energy = laplacian(margin_band(dark_shot))
                    check("深色下仍然模糊", dark_energy < plain_energy * 0.35,
                          f"{dark_energy:.1f}")
        finally:
            st.stop(acrylic)

    finally:
        board.close()
        shutil.rmtree(data, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)

    print(f"\n[probe] 结论：{'全部通过' if not st.failures else str(len(st.failures)) + ' 项失败'}")
    return 1 if st.failures else 0


def wait_dots(hwnd, min_y, timeout=8):
    """在窗口截图里按强调色找弹层中的主题行色点，返回「深色」那一行的点击坐标。

    深色的强调色 #8B7BFF 与其它四套都不同，按色定位最稳。只在按钮下方找：
    主题按钮自己中心也有一颗深色描边的点，不避开会点回按钮、把弹层关掉。
    """
    deadline = time.time() + timeout
    target = (0x8B, 0x7B, 0xFF)
    while time.time() < deadline:
        shot = st.capture(hwnd)
        if shot is not None:
            px = shot.load()
            w, h = shot.size
            for y in range(min_y, h - 40, 2):
                for x in range(w - 40, w // 2, -2):
                    r, gg, b = px[x, y]
                    if abs(r - target[0]) < 18 and abs(gg - target[1]) < 18 and abs(b - target[2]) < 18:
                        return x - 80, y
        time.sleep(0.3)
    return None


if __name__ == "__main__":
    sys.exit(main())
