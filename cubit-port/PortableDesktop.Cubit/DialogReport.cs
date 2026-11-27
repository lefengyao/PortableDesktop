using System.Runtime.InteropServices;
using Cubit.Desktop;

namespace Cubit.Apps.PortableDesktop;

/// <summary>
/// 原生文件对话框的自检：不需要人点鼠标，用消息把对话框自己关掉，验证
/// "COM 创建 → 显示 → 取消返回 null / 确认返回路径" 这条链路是通的。
/// </summary>
/// <remarks>
/// 会话停在屏保桌面时真实鼠标点不进来，所以这里用 <c>PostMessage</c> 直接给对话框发
/// <c>WM_CLOSE</c> 与回车键——对话框自己跑的是模态消息循环，收得到。
/// </remarks>
internal static class DialogReport
{
    private const uint WmClose = 0x0010;
    private const uint WmKeyDown = 0x0100;
    private const uint WmKeyUp = 0x0101;
    private const uint WmCommand = 0x0111;
    private const int VkReturn = 0x0D;
    private const int IdOk = 1;
    private const int IdCancel = 2;

    public static void Run()
    {
        var cancel = ProbeCancel();
        var accept = ProbeAccept();

        Console.WriteLine($"[DialogReport] 窗口句柄 folder={cancel.Hwnd} file={accept.Hwnd}");
        Console.WriteLine(
            $"[DialogReport] 结果 cancel={(cancel.Ok ? "PASS" : "FAIL")} accept={(accept.Ok ? "PASS" : "FAIL")} " +
            $"{(cancel.Ok && accept.Ok ? "PASS" : "FAIL")}");
    }

    private static (nint Hwnd, bool Ok) ProbeCancel()
    {
        var call = Task.Run(() => Win32FileDialog.OpenFolder(0, "自检：这个对话框会被自动取消"));
        var hwnd = WaitForDialogWindow(TimeSpan.FromSeconds(12));
        Dump(hwnd, "folder");

        if (hwnd != 0)
        {
            var closed = PostMessage(hwnd, WmClose, 0, 0);
            Console.WriteLine($"[DialogReport] folder WM_CLOSE posted={closed}");

            if (!call.Wait(TimeSpan.FromSeconds(3)))
            {
                var cancelled = PostMessage(hwnd, WmCommand, IdCancel, 0);
                Console.WriteLine($"[DialogReport] folder WM_COMMAND(IDCANCEL) posted={cancelled}");
            }
        }

        if (!call.Wait(TimeSpan.FromSeconds(10)))
        {
            Console.WriteLine("[DialogReport] cancel -> 超时（对话框没关掉）");
            return (hwnd, false);
        }

        var result = call.Result;
        var ok = result is null;
        Console.WriteLine($"[DialogReport] cancel -> returned={result ?? "<null>"} ok={ok}");
        return (hwnd, ok);
    }

    private static (nint Hwnd, bool Ok) ProbeAccept()
    {
        var target = Path.Combine(AppContext.BaseDirectory, "PortableDesktop.Cubit.exe");
        var call = Task.Run(() => Win32FileDialog.OpenFile(
            0, "自检：这个对话框会被自动确认", "可执行文件", "*.exe", target));

        var hwnd = WaitForDialogWindow(TimeSpan.FromSeconds(12));
        Dump(hwnd, "file");

        if (hwnd != 0)
        {
            _ = PostMessage(hwnd, WmKeyDown, VkReturn, 0);
            _ = PostMessage(hwnd, WmKeyUp, VkReturn, 0);
        }

        if (!call.Wait(TimeSpan.FromSeconds(4)) && hwnd != 0)
        {
            // 回车不生效时退一步：直接给默认按钮发 IDOK
            _ = PostMessage(hwnd, WmCommand, IdOk, 0);
        }

        if (!call.Wait(TimeSpan.FromSeconds(6)))
        {
            if (hwnd != 0)
            {
                _ = PostMessage(hwnd, WmClose, 0, 0);
            }

            _ = call.Wait(TimeSpan.FromSeconds(5));
        }

        if (!call.IsCompleted)
        {
            Console.WriteLine("[DialogReport] accept -> 超时（对话框没关掉）");
            return (hwnd, false);
        }

        if (call.IsFaulted)
        {
            Console.WriteLine($"[DialogReport] accept -> 异常 {call.Exception?.GetBaseException().Message}");
            return (hwnd, false);
        }

        var result = call.Result;
        var matches = string.Equals(result, target, StringComparison.OrdinalIgnoreCase);
        Console.WriteLine($"[DialogReport] accept -> path={result ?? "<null>"} expected={target} matches={matches}");
        return (hwnd, matches);
    }

    private static void Dump(nint hwnd, string label)
    {
        if (hwnd == 0)
        {
            Console.WriteLine($"[DialogReport] {label} 没找到对话框窗口");
            return;
        }

        var title = new char[256];
        var length = GetWindowText(hwnd, title, title.Length);
        var className = new char[128];
        var classLength = GetClassName(hwnd, className, className.Length);
        Console.WriteLine(
            $"[DialogReport] {label} hwnd={hwnd} class={new string(className, 0, Math.Max(0, classLength))} " +
            $"title=\"{new string(title, 0, Math.Max(0, length))}\" visible={IsWindowVisible(hwnd)} enabled={IsWindowEnabled(hwnd)}");
    }

    /// <summary>等我们自己进程的 <c>#32770</c> 顶层窗口出现（通用项对话框就是对话框类）。</summary>
    private static nint WaitForDialogWindow(TimeSpan timeout)
    {
        var deadline = DateTime.UtcNow + timeout;
        var pid = Environment.ProcessId;
        while (DateTime.UtcNow < deadline)
        {
            var found = nint.Zero;
            EnumWindows((hwnd, lParam) =>
            {
                _ = GetWindowThreadProcessId(hwnd, out var owner);
                if (owner != pid)
                {
                    return true;
                }

                var name = new char[64];
                var length = GetClassName(hwnd, name, name.Length);
                if (length > 0 && new string(name, 0, length) == "#32770")
                {
                    found = hwnd;
                    return false;
                }

                return true;
            }, 0);

            if (found != 0)
            {
                // 窗口刚创建时还没显示，等一下再往下走，避免消息发在初始化中间
                Thread.Sleep(400);
                return found;
            }

            Thread.Sleep(120);
        }

        return 0;
    }

    private delegate bool EnumWindowsProc(nint hwnd, nint lParam);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool EnumWindows(EnumWindowsProc callback, nint lParam);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetClassName(nint hwnd, char[] name, int count);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetWindowText(nint hwnd, char[] text, int count);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool IsWindowVisible(nint hwnd);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool IsWindowEnabled(nint hwnd);

    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(nint hwnd, out int processId);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool PostMessage(nint hwnd, uint message, nint wParam, nint lParam);
}
