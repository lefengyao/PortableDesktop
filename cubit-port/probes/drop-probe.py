"""验证「拖入文件」这条通路（旧版 AllowDrop 的对应实现）。

为什么分两半：
  - OS 投递（资源管理器 → 窗口）走 GLFW 的 drop 回调，脚本里造不出来：
    跨进程 PostMessage(WM_DROPFILES) 在现代 Windows 无效，HDROP 是进程内句柄。
  - 「收到路径之后」的一半（去重、写 items.json、分区归位）用 --drop-test 钩子
    在进程内触发，可以自动验证，也就是这个脚本覆盖的部分。

手工验收（一次性）：把任意 .exe 从资源管理器拖进窗口，应出现新卡片，
且 `[drop] files=1` / `[drop] added=1` 两行日志齐全。

用法：python drop-probe.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EXE = os.path.normpath(os.path.join(
    HERE, "..", "PortableDesktop.Cubit", "bin", "Debug", "net9.0-windows", "PortableDesktop.Cubit.exe"))
LOG = os.path.join(os.path.dirname(EXE), "cubit-port.log")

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


def wait_log(pattern, timeout=8.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if re.search(pattern, read_log()):
            return True
        time.sleep(0.2)
    return False


def start(data, path):
    if os.path.exists(LOG):
        os.remove(LOG)
    args = [EXE, "--no-launch", "--topmost", "--no-state", "--data-dir", data, f"--drop-test={path}"]
    return subprocess.Popen(args, cwd=os.path.dirname(EXE))


def stop(process):
    process.kill()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass
    time.sleep(0.6)


def read_items(data):
    path = os.path.join(data, "items.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig") as handle:
        return json.load(handle)


def main():
    if not os.path.exists(EXE):
        print(f"FAIL exe-missing {EXE}")
        return 1

    data = tempfile.mkdtemp(prefix="cubit-drop-")
    payload = tempfile.mkdtemp(prefix="cubit-drop-file-")
    target = os.path.join(payload, "Cubit 拖入测试.exe")
    shutil.copyfile(r"C:\Windows\System32\notepad.exe", target)

    try:
        # 第一轮：空数据目录，拖进来一条
        process = start(data, target)
        try:
            check("拖放自检触发", wait_log(r"\[drop-test\] trigger", timeout=15))
            check("日志确认添加了一条", wait_log(r"\[drop\] added=1"))
            items = read_items(data)
            check("items.json 里出现这条 item",
                  any(os.path.normcase(item.get("TargetPath", "")) == os.path.normcase(target) for item in items),
                  f"{len(items)} 条")
            check("名字取自文件名（去扩展名）",
                  any(item.get("Name") == "Cubit 拖入测试" for item in items))
            check("没有原文件就不建 .bak", not os.path.exists(os.path.join(data, "items.json.bak")))
        finally:
            stop(process)

        # 第二轮：同一个目标再拖一次，不该重复
        process = start(data, target)
        try:
            check("第二轮启动", wait_log(r"\[drop-test\] trigger", timeout=15))
            check("重复拖入被挡住", wait_log(r"\[drop\] added=0"))
            items = read_items(data)
            check("条目数没有增加", len(items) == 1, f"{len(items)} 条")
        finally:
            stop(process)

        print(f"\n[probe] 结论：{'全部通过' if not failures else str(len(failures)) + ' 项失败'}")
        return 1 if failures else 0
    finally:
        shutil.rmtree(data, ignore_errors=True)
        shutil.rmtree(payload, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
