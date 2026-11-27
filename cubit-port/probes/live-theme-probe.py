"""运行中跟随系统探针：窗口开着的时候把系统切深/切浅，界面要自己跟着变。

为什么不改注册表：`AppsUseLightTheme` 是整台机器的设置，改一下任务栏、开始菜单、
其他应用全跟着闪一遍；探针中途崩了还会把用户的系统留在别的状态。
所以程序支持 `PORTABLE_DESKTOP_CUBIT_SYSTEM_THEME=<文件>`，文件里写 dark / light
就当作"系统当前是什么"。探针改这个文件、再发一条 `WM_SETTINGCHANGE`，
走的是和真实系统切换**完全相同**的消息通路，只是值来自文件。

用例：
  1 启动：文件=light → 跟随系统 → Light，监听已挂上
  2 文件改 dark + WM_SETTINGCHANGE → 运行中切到 Dark，写盘不动
  3 文件改 light + WM_SETTINGCHANGE → 切回 Light
  4 连发 5 条消息 → 只切一次（幂等，不会反复重建界面状态）
  5 手动选过（state=Pink）→ 收到消息只记日志，主题不动
  6 --no-follow-system → 根本不挂监听，消息进来也无反应
  7 --system-dark=true 固定输入 → 真实消息不改写它

不碰真实数据：临时 data 目录 + 临时 state 文件 + 临时"假系统主题"文件。
用法：python live-theme-probe.py [--shot 目录]
退出码：0 全过；1 有断言失败。
"""

import ctypes
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes

HERE = os.path.dirname(os.path.abspath(__file__))

# 复用 system-theme-probe.py 的窗口/截图/日志工具：同目录但文件名带连字符，只能走 importlib
_spec = importlib.util.spec_from_file_location(
    "system_theme_probe", os.path.join(HERE, "system-theme-probe.py"))
st = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(st)

EXE = st.EXE
LOG = st.LOG
u = st.u
check = st.check

WM_SETTINGCHANGE = 0x001A
u.SendMessageW.argtypes = [wintypes.HWND, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
u.SendMessageW.restype = ctypes.c_void_p


def launch(data, state_path, fake_theme, extra=None):
    """和 st.launch 一样，只多一个"假系统主题"文件的环境变量。"""
    env = dict(os.environ)
    if state_path:
        env["PORTABLE_DESKTOP_CUBIT_STATE"] = state_path
    else:
        env.pop("PORTABLE_DESKTOP_CUBIT_STATE", None)
    env["PORTABLE_DESKTOP_CUBIT_SYSTEM_THEME"] = fake_theme
    args = [EXE, "--no-launch", "--topmost", "--data-dir", data] + (extra or [])
    return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)


def set_system_theme(path, value):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(value)
    # 文件系统时间戳在同秒内可能不更新，但 ReadAllText 每次都真读，不需要额外处理


def broadcast(hwnd):
    """同步发一条 WM_SETTINGCHANGE：返回时程序已经处理完，接着读日志就是新状态。"""
    u.SendMessageW(hwnd, WM_SETTINGCHANGE, None, None)
    time.sleep(0.35)


def brightness(image):
    """平均亮度：深色主题整体 < 80，浅色 > 150，用来证明"界面真的重画了"而不只是日志变了。

    转灰度后直接取字节平均（tobytes 不受 Pillow 的 getdata 弃用影响）。
    """
    if image is None:
        return None
    gray = image.convert("L").resize((160, max(1, round(image.height * 160 / image.width))))
    data = gray.tobytes()
    return sum(data) / len(data)


def count(pattern):
    return len(re.findall(pattern, st.read_log()))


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

    work = tempfile.mkdtemp(prefix="cubit-live-")
    fake = os.path.join(work, "system-theme.txt")
    state_path = os.path.join(work, "state.json")
    data = st.make_data("Light")
    set_system_theme(fake, "light")
    print(f"[probe] 假系统主题文件 {fake}，临时状态 {state_path}")

    process = None
    try:
        # ---------- 1) 启动：跟随系统，浅色 ----------
        if os.path.exists(LOG):
            os.remove(LOG)
        process = launch(data, state_path, fake)
        check("启动读到假系统主题（浅色）",
              st.wait_log(r"系统主题 浅色（来源 环境变量 PORTABLE_DESKTOP_CUBIT_SYSTEM_THEME", timeout=25))
        check("启动走跟随系统", st.wait_log(r"主题来源 跟随系统（浅色）：Light", timeout=10))
        check("窗口过程挂上了系统设置监听", st.wait_log(r"系统设置监听 已挂上", timeout=10))
        hwnd = st.find_window()
        check("找到窗口", hwnd is not None)
        if not hwnd:
            return 1
        check("窗口在前台", st.focus(hwnd))
        time.sleep(1.0)

        light_shot = st.capture(hwnd)
        light_lum = brightness(light_shot)
        print(f"[probe] 浅色平均亮度 {light_lum:.1f}" if light_lum else "[probe] 没抓到浅色图")

        # ---------- 2) 系统切深色 ----------
        set_system_theme(fake, "dark")
        broadcast(hwnd)
        check("收到 WM_SETTINGCHANGE 并读出深色", st.wait_log(r"\[theme\] system-change=dark", timeout=8))
        check("运行中切到深色（不重启）",
              st.wait_log(r"\[theme\] follow=system live dark=True id=Dark", timeout=8))
        time.sleep(0.8)
        dark_shot = st.capture(hwnd)
        dark_lum = brightness(dark_shot)
        if shot_dir and dark_shot:
            dark_shot.save(os.path.join(shot_dir, "live-theme-dark.png"))
        if light_lum and dark_lum:
            check("界面真的重画成深色", dark_lum < light_lum - 100,
                  f"{light_lum:.1f} → {dark_lum:.1f}")
        else:
            print("SKIP 截图不可用，跳过亮度对比")

        check("跟随状态下没往 state.json 写 Theme",
              st.read_state(state_path) is None or st.read_state(state_path).get("Theme") is None,
              str(st.read_state(state_path)))

        # ---------- 3) 系统切回浅色 ----------
        set_system_theme(fake, "light")
        broadcast(hwnd)
        check("再切回浅色",
              st.wait_log(r"\[theme\] follow=system live dark=False id=Light", timeout=8))
        time.sleep(0.8)
        restored = brightness(st.capture(hwnd))
        if light_lum and restored:
            check("配色回到浅色", abs(restored - light_lum) < 25, f"{restored:.1f} vs {light_lum:.1f}")

        # ---------- 4) 连发 5 条：只应该切一次 ----------
        before = count(r"follow=system live")
        set_system_theme(fake, "dark")
        for _ in range(5):
            u.SendMessageW(hwnd, WM_SETTINGCHANGE, None, None)
        time.sleep(1.2)
        after = count(r"follow=system live")
        check("连发 5 条只切换一次", after - before == 1, f"{before} → {after}")
        check("切完是深色", st.wait_log(r"follow=system live dark=True", timeout=6))

        st.stop(process)
        process = None

        # ---------- 5) 手动选过：消息只记日志，不该改主题 ----------
        if os.path.exists(LOG):
            os.remove(LOG)
        st.write_state(state_path, {"Theme": "Pink", "ZoneMode": False})
        set_system_theme(fake, "light")
        process = launch(data, state_path, fake)
        if not st.wait_log(r"\[hit\] theme=", timeout=25):
            check("手动选过：窗口起来", False, "没等到 [hit] theme=")
        else:
            hwnd = st.find_window()
            st.focus(hwnd)
            time.sleep(0.8)
            set_system_theme(fake, "dark")
            broadcast(hwnd)
            check("手动选过也能收到消息",
                  st.wait_log(r"\[theme\] system=dark received follows=False", timeout=8))
            check("手动选过不被系统改写（仍是 Pink）",
                  st.wait_log(r"\[theme\] id=Pink ", timeout=4))
            check("手动选过没有发生跟随切换", count(r"follow=system live") == 0)
        st.stop(process)
        process = None

        # ---------- 6) --no-follow-system：连监听都不挂 ----------
        if os.path.exists(LOG):
            os.remove(LOG)
        if os.path.exists(state_path):
            os.remove(state_path)
        process = launch(data, state_path, fake, ["--no-follow-system"])
        if not st.wait_log(r"\[hit\] theme=", timeout=25):
            check("--no-follow-system：窗口起来", False, "没等到 [hit] theme=")
        else:
            check("--no-follow-system 日志声明不跟随",
                  st.wait_log(r"允许跟随 否", timeout=4))
            check("--no-follow-system 不挂监听",
                  count(r"系统设置监听 已挂上") == 0)
            hwnd = st.find_window()
            set_system_theme(fake, "dark")
            broadcast(hwnd)
            time.sleep(0.6)
            check("--no-follow-system 消息没有任何反应",
                  count(r"system-change=") == 0 and count(r"follow=system live") == 0)
        st.stop(process)
        process = None

        # ---------- 7) --system-dark=true 是固定输入，不被真实消息改写 ----------
        if os.path.exists(LOG):
            os.remove(LOG)
        set_system_theme(fake, "light")
        process = launch(data, state_path, fake, ["--system-dark=true"])
        if not st.wait_log(r"\[hit\] theme=", timeout=25):
            check("固定输入：窗口起来", False, "没等到 [hit] theme=")
        else:
            check("固定输入用深色启动",
                  st.wait_log(r"主题来源 跟随系统（深色）：Dark", timeout=4))
            hwnd = st.find_window()
            set_system_theme(fake, "light")
            broadcast(hwnd)
            time.sleep(0.8)
            check("固定输入下消息读到的是固定值（dark）",
                  st.wait_log(r"system-change=dark", timeout=6))
            check("固定输入没有被文件里的 light 改写",
                  count(r"follow=system live") == 0 and st.wait_log(r"\[theme\] id=Dark ", timeout=4))
        st.stop(process)
        process = None

    finally:
        if process is not None:
            st.stop(process)
        shutil.rmtree(data, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)

    print(f"\n[probe] 结论：{'全部通过' if not st.failures else str(len(st.failures)) + ' 项失败'}")
    return 1 if st.failures else 0


if __name__ == "__main__":
    sys.exit(main())
