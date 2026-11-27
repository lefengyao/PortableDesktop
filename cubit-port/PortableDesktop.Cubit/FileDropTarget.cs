using System.Runtime.InteropServices;
using System.Text;

namespace Cubit.Apps.PortableDesktop;

/// <summary>
/// 文件拖放的 OLE 接收器。
///
/// 为什么不用 Silk.NET 的 <c>FileDrop</c>：GLFW 走的是老协议（<c>DragAcceptFiles</c> +
/// <c>WM_DROPFILES</c>），那条通路**只在松手那一刻**回调一次。旧版的「整片遮罩」要在
/// 文件还悬在窗口上时就亮起来，只能自己往窗口上挂一个 <c>IDropTarget</c>——
/// <c>DragEnter</c> / <c>DragOver</c> / <c>DragLeave</c> 是拖放过程中同步回调的。
///
/// 两条通路可以并存：注册成功时 OLE 接管，失败时 <c>WM_DROPFILES</c> 仍然有效，
/// 只是没有悬停提示（Program 里按 <see cref="IsRegistered"/> 决定要不要让老通路也处理）。
/// </summary>
internal sealed class FileDropTarget : IDisposable
{
    private const uint DropEffectNone = 0;
    private const uint DropEffectCopy = 1;
    private const ushort CfHdrop = 15;
    private const uint TymedHGlobal = 1;
    private const uint DvaspectContent = 1;

    private readonly nint _hwnd;
    private readonly DropTargetImpl _impl;

    /// <summary>挂上的接收器在 COM 侧有自己的引用；这里也留一份，免得被 GC 提前回收。</summary>
    private bool _oleInitialized;
    private bool _registered;

    private FileDropTarget(nint hwnd, DropTargetImpl impl, bool oleInitialized)
    {
        _hwnd = hwnd;
        _impl = impl;
        _oleInitialized = oleInitialized;
    }

    /// <summary>OLE 接收器是否真的挂在了窗口上（挂上了才有悬停通知）。</summary>
    public bool IsRegistered => _registered;

    /// <summary>
    /// 给窗口挂接收器。<paramref name="hoverChanged"/> 在文件进入/离开窗口时回调，
    /// <paramref name="dropped"/> 在松手时回调（参数已是解好的本地路径）。
    /// 失败时返回 null，调用方继续用老的 <c>WM_DROPFILES</c> 通路即可。
    /// </summary>
    public static FileDropTarget? TryAttach(
        nint hwnd,
        Action<bool> hoverChanged,
        Action<IReadOnlyList<string>> dropped)
    {
        if (hwnd == 0 || OperatingSystem.IsWindows() is false)
        {
            return null;
        }

        // COM 必须先初始化：OLE 拖放要靠它把回调列集到我们这个线程。
        // 已经有别的组件初始化过时返回 S_FALSE（1）或 RPC_E_CHANGED_MODE——后者说明
        // 线程已在 MTA，回调会落到 RPC 线程上，界面状态就不能在里面直接改。
        var hr = OleInitialize(0);
        var oleInitialized = hr is 0 or 1;
        if (hr < 0)
        {
            Console.WriteLine($"[drop-target] OleInitialize=0x{hr:X8}（线程可能已在 MTA）");
        }

        var impl = new DropTargetImpl(hoverChanged, dropped);
        var result = RegisterDragDrop(hwnd, impl);
        if (result != 0)
        {
            Console.WriteLine($"[drop-target] RegisterDragDrop=0x{result:X8}（退回 WM_DROPFILES，只有松手通知）");
            if (oleInitialized)
            {
                OleUninitialize();
            }

            return null;
        }

        Console.WriteLine($"[drop-target] registered hwnd=0x{hwnd:X} ole=0x{hr:X8}");

        // GLFW 建窗口时调过 DragAcceptFiles(TRUE)（老协议）。两种机制同时挂在一个窗口上时，
        // 资源管理器的拖动有可能只走 WM_DROPFILES、跳过我们的 DragEnter——那样遮罩永远不亮。
        // 注册成功就把老协议关掉，drop 改由 Drop 回调交回给同一段处理逻辑。
        DragAcceptFiles(hwnd, false);
        Console.WriteLine("[drop-target] legacy-accept-files=off");

        // RegisterDragDrop 的实质动作就是给窗口挂上 OleDropTargetInterface 这个属性；
        // 系统在拖放时读的也正是它。这里读回来确认一句，省得"注册成功但挂错窗口"这种哑火。
        var target = GetProp(hwnd, "OleDropTargetInterface");
        Console.WriteLine($"[drop-target] target-prop=0x{target:X}");

        return new FileDropTarget(hwnd, impl, oleInitialized) { _registered = true };
    }

    public void Dispose()
    {
        if (!_registered)
        {
            return;
        }

        _registered = false;
        var revoked = RevokeDragDrop(_hwnd);
        Console.WriteLine($"[drop-target] revoked=0x{revoked:X8}");
        // 把老协议还回去：万一还有别的代码路径靠 WM_DROPFILES 收文件
        DragAcceptFiles(_hwnd, true);
        if (_oleInitialized)
        {
            OleUninitialize();
            _oleInitialized = false;
        }

        GC.KeepAlive(_impl);
    }

    /// <summary>
    /// 从数据对象里解出文件列表。只有带 <c>CF_HDROP</c> 的拖放（资源管理器里的文件/快捷方式）才算数：
    /// 拖一段文字进来时 <c>GetData</c> 会失败，这时给 <c>DROPEFFECT_NONE</c>，光标显示禁止符号。
    /// </summary>
    private static string[]? ReadFiles(INativeDataObject? dataObject)
    {
        if (dataObject is null)
        {
            return null;
        }

        var format = new NativeFormatEtc
        {
            cfFormat = CfHdrop,
            ptd = 0,
            dwAspect = DvaspectContent,
            lindex = -1,
            tymed = TymedHGlobal,
        };

        if (dataObject.GetData(ref format, out var medium) != 0)
        {
            return null;
        }

        try
        {
            if (medium.tymed != TymedHGlobal || medium.unionmember == 0)
            {
                return null;
            }

            var count = DragQueryFileW(medium.unionmember, 0xFFFFFFFF, null, 0);
            if (count == 0 || count > 4096)
            {
                return null;
            }

            var files = new string[count];
            var buffer = new StringBuilder(1024);
            for (uint index = 0; index < count; index++)
            {
                var length = DragQueryFileW(medium.unionmember, index, null, 0);
                if (length == 0)
                {
                    continue;
                }

                buffer.EnsureCapacity((int)length + 1);
                if (DragQueryFileW(medium.unionmember, index, buffer, length + 1) == 0)
                {
                    continue;
                }

                files[index] = buffer.ToString(0, (int)length);
            }

            return files;
        }
        finally
        {
            ReleaseStgMedium(ref medium);
        }
    }

    private sealed class DropTargetImpl : IDropTarget
    {
        private readonly Action<bool> _hoverChanged;
        private readonly Action<IReadOnlyList<string>> _dropped;

        /// <summary>本次拖放过程中 DragOver 被调了几次——探针判断"续期"是否真的在发生。</summary>
        public int Overs;

        public DropTargetImpl(Action<bool> hoverChanged, Action<IReadOnlyList<string>> dropped)
        {
            _hoverChanged = hoverChanged;
            _dropped = dropped;
        }

        public int DragEnter(INativeDataObject dataObject, uint keyState, NativePoint point, ref uint effect)
        {
            var files = ReadFiles(dataObject);
            if (files is null || files.Length == 0)
            {
                effect = DropEffectNone;
                Console.WriteLine($"[drop-target] enter files=0 at={point.X},{point.Y}（不是文件，拒收）");
                _hoverChanged(false);
                return 0;
            }

            effect = DropEffectCopy;
            Overs = 0;
            Console.WriteLine($"[drop-target] enter files={files.Length} at={point.X},{point.Y}");
            _hoverChanged(true);
            return 0;
        }

        public int DragOver(uint keyState, NativePoint point, ref uint effect)
        {
            effect = DropEffectCopy;
            Overs++;
            // 一次 DragOver 就是一次"还在窗口上"的续期；界面那边 140ms 收不到就自动淡出，
            // 免得在卡片与背景之间移动时忽明忽暗（旧版也是这么做的）
            _hoverChanged(true);
            return 0;
        }

        public int DragLeave()
        {
            Console.WriteLine($"[drop-target] leave overs={Overs}");
            _hoverChanged(false);
            return 0;
        }

        public int Drop(INativeDataObject dataObject, uint keyState, NativePoint point, ref uint effect)
        {
            var files = ReadFiles(dataObject);
            _hoverChanged(false);

            if (files is null || files.Length == 0)
            {
                effect = DropEffectNone;
                Console.WriteLine("[drop-target] drop files=0（不是文件，忽略）");
                return 0;
            }

            effect = DropEffectCopy;
            Console.WriteLine($"[drop-target] drop files={files.Length} at={point.X},{point.Y} overs={Overs}");
            _dropped(files);
            return 0;
        }
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct NativePoint
    {
        public int X;
        public int Y;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct NativeFormatEtc
    {
        public ushort cfFormat;
        public nint ptd;
        public uint dwAspect;
        public int lindex;
        public uint tymed;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct NativeStgMedium
    {
        public uint tymed;
        public nint unionmember;
        public nint pUnkForRelease;
    }

    /// <summary>
    /// 只声明到用得上的槽位（前三个）也必须按真实 vtable 顺序排：
    /// <c>GetData</c> / <c>GetDataHere</c> / <c>QueryGetData</c> …
    /// </summary>
    [ComImport]
    [Guid("0000010E-0000-0000-C000-000000000046")]
    [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface INativeDataObject
    {
        [PreserveSig] int GetData(ref NativeFormatEtc format, out NativeStgMedium medium);

        [PreserveSig] int GetDataHere(ref NativeFormatEtc format, ref NativeStgMedium medium);

        [PreserveSig] int QueryGetData(ref NativeFormatEtc format);

        [PreserveSig] int GetCanonicalFormatEtc(ref NativeFormatEtc format, out NativeFormatEtc formatOut);

        [PreserveSig] int SetData(ref NativeFormatEtc format, ref NativeStgMedium medium, int release);

        [PreserveSig] int EnumFormatEtc(uint direction, out nint enumFormatEtc);

        [PreserveSig] int DAdvise(ref NativeFormatEtc format, uint advf, nint advSink, out uint connection);

        [PreserveSig] int DUnadvise(uint connection);

        [PreserveSig] int EnumDAdvise(out nint enumAdvise);
    }

    [ComImport]
    [Guid("00000122-0000-0000-C000-000000000046")]
    [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IDropTarget
    {
        [PreserveSig] int DragEnter(
            [MarshalAs(UnmanagedType.Interface)] INativeDataObject dataObject,
            uint keyState,
            NativePoint point,
            ref uint effect);

        [PreserveSig] int DragOver(uint keyState, NativePoint point, ref uint effect);

        [PreserveSig] int DragLeave();

        [PreserveSig] int Drop(
            [MarshalAs(UnmanagedType.Interface)] INativeDataObject dataObject,
            uint keyState,
            NativePoint point,
            ref uint effect);
    }

    [DllImport("ole32.dll")]
    private static extern int OleInitialize(nint reserved);

    [DllImport("ole32.dll")]
    private static extern void OleUninitialize();

    [DllImport("ole32.dll")]
    private static extern int RegisterDragDrop(nint hwnd, IDropTarget target);

    [DllImport("ole32.dll")]
    private static extern int RevokeDragDrop(nint hwnd);

    [DllImport("ole32.dll")]
    private static extern void ReleaseStgMedium(ref NativeStgMedium medium);

    [DllImport("shell32.dll")]
    private static extern void DragAcceptFiles(nint hwnd, [MarshalAs(UnmanagedType.Bool)] bool accept);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern nint GetProp(nint hwnd, string name);

    [DllImport("shell32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
    private static extern uint DragQueryFileW(nint hDrop, uint iFile, StringBuilder? file, uint length);
}
