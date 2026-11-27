using System.Numerics;
using Cubit.Core.Engine;
using Cubit.Desktop;
using Cubit.ImGui.Rendering;
using PortableDesktop.Models;
using PortableDesktop.Services;
using Silk.NET.Input;
using Silk.NET.Maths;
using Silk.NET.Windowing;
using ImGuiApi = global::Hexa.NET.ImGui.ImGui;

namespace Cubit.Apps.PortableDesktop;

/// <summary>
/// 便携桌面 · Cubit 实践版启动器。
///
/// 定位：验证"引擎能不能当桌面工具的内核用"，不是替代旧版。
/// 因此旧版数据一律只读；唯一会写的是本版自己的 state.json（主题 / 视图记忆）。
/// </summary>
internal static class Program
{
    [System.Runtime.InteropServices.DllImport("user32.dll")]
    private static extern IntPtr GetWindowLongPtrW(IntPtr hwnd, int index);

    // GUI 子系统（OutputType=WinExe）下，进程的**第一个** ShowWindow 会被启动信息里的
    // nCmdShow 改写：从终端 / 后台任务启动时那是 SW_HIDE，于是窗口建好却不出现。
    // 控制台子系统时系统自己先 show 了控制台，把这条规则消耗掉，所以以前从没暴露。
    // 这里显式再点一次——第二次调用不受启动信息影响，一定生效。
    private const int SwShowNormal = 1;

    [System.Runtime.InteropServices.DllImport("user32.dll")]
    private static extern bool ShowWindow(IntPtr hwnd, int command);

    private static void ForceShowWindow(IWindow view)
    {
        try
        {
            if (view.Native?.Win32 is { } win32)
            {
                _ = ShowWindow(win32.Hwnd, SwShowNormal);
            }
        }
        catch (Exception ex) when (ex is DllNotFoundException or EntryPointNotFoundException)
        {
            // 没有 user32（或拿不到原生句柄）就交给 Silk.NET 自己的显示逻辑
        }
    }

    /// <summary>
    /// 单文件发布时，托管部分打进 exe，原生库（glfw3 / cimgui）由宿主解压到
    /// %TEMP%\.net\&lt;应用名&gt;\&lt;哈希&gt; 再按需加载。但 Silk.NET 与 Hexa.NET 都是
    /// <c>NativeLibrary.Load("glfw3")</c> 按裸名找，搜索路径只有 exe 所在目录和系统目录，
    /// 解压目录不在里面——于是 <c>Window.Create</c> 直接报
    /// "Couldn't find a suitable window platform"。
    /// 这里在启动时把宿主给的 app-local 目录里那几个库按绝对路径先载进进程，
    /// 之后按裸名查找就会命中已加载的模块。非单文件运行时整段空转。
    /// </summary>
    private static void PreloadBundledNativeLibraries()
    {
        // 单文件下这是宿主解压出来的临时目录；普通发布下它就是输出目录，
        // 此时原生库本来就在旁边，预载一次没有副作用
        if (AppContext.GetData("NATIVE_DLL_SEARCH_DIRECTORIES") is not string raw || raw.Length == 0)
        {
            Console.WriteLine("[bundle] 宿主没给出原生库目录");
            return;
        }

        string[] names = ["glfw3.dll", "cimgui.dll"];
        // 宿主给的目录列表里同一个目录可能出现不止一次（写法也可能差一个尾斜杠），
        // 所以按"解析后的文件全路径"去重，而不是按目录字符串
        var loaded = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var directory in raw.Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries))
        {
            foreach (var name in names)
            {
                var candidate = Path.Combine(directory, name);
                if (!File.Exists(candidate))
                {
                    continue;
                }

                if (!loaded.Add(Path.GetFullPath(candidate)))
                {
                    continue;
                }

                if (System.Runtime.InteropServices.NativeLibrary.TryLoad(candidate, out var handle) && handle != IntPtr.Zero)
                {
                    Console.WriteLine($"[bundle] 预载原生库 {name} <- {directory}");
                }
                else
                {
                    Console.WriteLine($"[bundle] 预载原生库失败 {name} <- {directory}");
                }
            }
        }
    }

    /// <summary>
    /// 日志写到哪：优先 exe 旁边（免安装版、开发时都是这样，探针脚本也在那儿找），
    /// 写不了就退到 %LocalAppData%\PortableDesktop.Cubit\cubit-port.log。
    /// 装进 Program Files 之后普通用户对安装目录没有写权限——原来直接往 exe 旁边写，
    /// 结果是 UnauthorizedAccessException 让程序连窗口都起不来。
    /// 两处都不行时退回静默 writer：日志可以没有，程序不能因此不启动。
    /// </summary>
    private static TextWriter OpenLogWriter(out string logPath)
    {
        string[] candidates =
        [
            AppContext.BaseDirectory,
            Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "PortableDesktop.Cubit"),
        ];

        foreach (var directory in candidates)
        {
            var candidate = Path.Combine(directory, "cubit-port.log");
            try
            {
                Directory.CreateDirectory(directory);
                var writer = new StreamWriter(candidate, append: false) { AutoFlush = true };
                logPath = candidate;
                return writer;
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                // 换下一个位置
            }
        }

        logPath = "(不可写)";
        return TextWriter.Null;
    }

    // STA 是拖放必需的：RegisterDragDrop 只在单线程套间里成功。.NET 默认让主线程
    // 以 MTA 起（首次碰 COM 时自动 CoInitializeEx(MULTITHREADED)），那样 OleInitialize
    // 会返回 RPC_E_CHANGED_MODE，接收器直接挂不上——遮罩就永远等不到 DragOver。
    [STAThread]
    private static void Main(string[] args)
    {
        var log = OpenLogWriter(out var logPath);
        Console.SetOut(log);
        Console.SetError(log);
        Console.WriteLine($"[cubit-port] 启动 {DateTime.Now:yyyy-MM-dd HH:mm:ss}");
        Console.WriteLine($"[cubit-port] 日志 {logPath}");
        PreloadBundledNativeLibraries();

        var dataDirectory = ResolveDataDirectory(args);
        Console.WriteLine($"[cubit-port] 数据目录 {dataDirectory}");

        // 自检用：跑一遍原生文件对话框（自动取消 + 自动确认）后退出，不创建窗口
        if (HasFlag(args, "--dialog-report"))
        {
            DialogReport.Run();
            log.Flush();
            return;
        }

        // 无边框外壳：旧版用 WPF WindowChrome 做的自定义标题栏，这里用原生外壳复刻。
        // --frame=system 退回系统标题栏，用来对照排查。
        var borderless = !HasFrameSystemFlag(args);
        Console.WriteLine($"[cubit-port] 窗口外壳 {(borderless ? "自定义标题栏" : "系统标题栏")}");

        // 自检用：跑完一轮样式/命中/最大化/还原的检查后退出，断言不依赖鼠标
        var frameReport = HasFlag(args, "--frame-report");

        // 自检用：交换链按预乘 alpha 合成，清屏 alpha=0、不画 UI，
        // 由外部截图判断窗口位置是否透出桌面（验证 per-pixel 透明是否真的生效）
        var alphaReport = HasFlag(args, "--alpha-report");
        var alphaOpaque = HasFlag(args, "--alpha=opaque");

        // 透明外观：内容之外让桌面透出来（旧版 WPF 用 AllowsTransparency 达到的效果）
        var translucent = HasFlag(args, "--translucent");

        // 真毛玻璃：给窗口挂系统亚克力（DWM 层模糊 + 染色）。材质画在窗口**之下**，
        // 只有界面留白处看得见，所以它隐含 --translucent——否则整块面板不透明，
        // 材质被完全盖住，开了也没有任何变化。
        // --acrylic-alpha=0..255 调染色强度（探针比效果用），默认 0x99。
        var acrylicAlphaText = ValueOf(args, "--acrylic-alpha");
        var acrylic = HasFlag(args, "--acrylic") || acrylicAlphaText is not null;
        var acrylicAlpha = byte.TryParse(acrylicAlphaText, out var parsedAlpha) ? parsedAlpha : (byte)0x99;
        if (acrylic)
        {
            translucent = true;
            Console.WriteLine($"[cubit-port] 亚克力 开（染色 alpha={acrylicAlpha}，隐含 --translucent）");
        }

        // 自检/抓图时禁止启动目标程序：探针会移动鼠标、抢前台，误点一次就会把真实应用拉起来
        var allowLaunch = !HasFlag(args, "--no-launch");

        // 自检用：给搜索框一个初始关键字，验证过滤与渲染（不需要鼠标点中输入框）
        var initialSearch = ValueOf(args, "--search");

        // 启动即进入分区视图（旧版的「分区」模式）；不给就是经典网格
        var wantsZones = HasFlag(args, "--zones");
        var wantsTransparency = translucent || alphaReport;

        // 分区几何写盘的开关：默认写回旧版 zones.json（用户已授权）。
        // --no-zone-write 给探针/演示保留只读路径，验证"不碰用户数据"这一档。
        var zoneWrite = !HasFlag(args, "--no-zone-write");

        // 自检用：把某个路径当成"刚拖进来"处理。OS 的拖放投递没法在脚本里伪造
        // （HDROP 是进程内句柄），这里把"收到路径之后"的一半单独验掉。
        var dropTest = ValueOf(args, "--drop-test");
        var dropDelay = ValueOf(args, "--drop-delay") is { } delayText
            && float.TryParse(delayText, System.Globalization.NumberStyles.Float,
                System.Globalization.CultureInfo.InvariantCulture, out var delaySeconds)
            ? delaySeconds
            : 0f;

        // 自检用：直接把拖入遮罩点亮。OLE 拖放无法在脚本里伪造（要在另一个进程里真按住鼠标），
        // 样式这一半先自动验掉，"什么时候亮"由 [drop-target] 日志守。
        var dropHover = HasFlag(args, "--drop-hover");
        Console.WriteLine(
            $"[cubit-port] 写入范围 zones.json={(zoneWrite ? "可写（首次写前备份 .bak）" : "只读 --no-zone-write")}" +
            $"，items.json={(zoneWrite ? "仅删除分区时写归属" : "只读")}");

        // 复用旧版的窗口位置/尺寸与主题：面板应该出现在用户上次放的地方、用户选的颜色上，
        // 而不是屏幕左上角 + 默认浅色
        var settings = LoadSettings(dataDirectory);

        // 实践版自己的界面状态（主题 / 视图）。旧版 settings.json 始终只读，
        // 这边只写 %LOCALAPPDATA%\PortableDesktop.Cubit\state.json；
        // --no-state 用于"就当第一次运行"的对照测试，探针另有环境变量把路径挪到临时目录。
        var statePath = ValueOf(args, "--state-file") ?? PortState.DefaultPath();
        var state = HasFlag(args, "--no-state") ? PortState.Load(string.Empty) : PortState.Load(statePath);
        Console.WriteLine($"[state] file={statePath} theme={(state.Theme ?? "(未记)")} zones={(state.ZoneMode?.ToString() ?? "(未记)")}");

        // 上次用的视图也沿用：实践版自己的状态优先，没切过才回到旧版 settings.ZonesEnabled
        var zones = wantsZones || (state.ZoneMode ?? settings.ZonesEnabled);
        Console.WriteLine(
            $"[cubit-port] 视图 {(zones ? "分区" : "经典网格")}" +
            $"（来源 {(wantsZones ? "--zones" : state.ZoneMode is null ? "旧版 settings.ZonesEnabled" : "本版 state.json")}）");
        var left = (int)Math.Round(settings.MainWindowLeft);
        var top = (int)Math.Round(settings.MainWindowTop);
        var width = Math.Clamp((int)Math.Round(settings.MainWindowWidth), 320, 2400);
        var height = Math.Clamp((int)Math.Round(settings.MainWindowHeight), 400, 2000);
        Console.WriteLine($"[cubit-port] 窗口位置 {left},{top} 尺寸 {width}x{height}");

        // 系统深浅色。--system-dark=true|false 给探针固定输入：本机当前是深是浅不可控，
        // 不固定就没法断言"系统深色时默认用深色"。正常运行读注册表的 AppsUseLightTheme。
        //
        // 运行中跟随也是走这个函数：探针把环境变量指到一个写着 dark/light 的文件，
        // 改文件内容再发 WM_SETTINGCHANGE，就能模拟"系统换了深浅色"，
        // 而不用去动用户真实的系统主题（改注册表会影响整台机器，不能这么测）。
        var systemDarkOverride = ValueOf(args, "--system-dark");
        var fixedSystemDark = systemDarkOverride?.ToLowerInvariant() switch
        {
            "true" or "1" or "dark" => true,
            "false" or "0" or "light" => false,
            _ => (bool?)null,
        };
        var systemThemeFile = Environment.GetEnvironmentVariable("PORTABLE_DESKTOP_CUBIT_SYSTEM_THEME");
        bool ReadSystemDark() => fixedSystemDark ?? ReadOverrideFile(systemThemeFile) ?? SystemAppearance.IsDarkMode;

        var systemDark = ReadSystemDark();
        var followSystemAllowed = !HasFlag(args, "--no-follow-system");
        var systemSource = fixedSystemDark is not null
            ? "--system-dark"
            : ReadOverrideFile(systemThemeFile) is not null
                ? $"环境变量 PORTABLE_DESKTOP_CUBIT_SYSTEM_THEME（{systemThemeFile}）"
                : "注册表 AppsUseLightTheme";
        Console.WriteLine(
            $"[cubit-port] 系统主题 {(systemDark ? "深色" : "浅色")}（来源 {systemSource}）" +
            $" · 允许跟随 {(followSystemAllowed ? "是" : "否")}");

        // 主题优先级：--theme= > 本版 state.json（手动选过）> 跟随系统 > 旧版设置。
        // "跟随系统"只在谁都没手动选过时接管：旧版把默认主题记成 Light，记成别的说明旧版用户选过，
        // 那边的显式选择比系统深浅色更该被尊重（否则正式版选了粉色，这边一开就变深色）
        var themeArgument = ValueOf(args, "--theme");
        var legacyTheme = settings.Theme;
        var legacyPicked = !string.IsNullOrWhiteSpace(legacyTheme)
            && !string.Equals(legacyTheme, "Light", StringComparison.OrdinalIgnoreCase);
        // --theme= 也算"手动选"，指定了就不再跟随系统，否则日志会说"跟随生效"而界面是别的颜色
        var followsSystem = themeArgument is null
            && followSystemAllowed
            && state.Theme is null
            && !legacyPicked;

        var (themeId, themeSource) = themeArgument is not null
            ? (themeArgument, "--theme")
            : state.Theme is not null
                ? (state.Theme, "本版 state.json")
                : followsSystem
                    ? (systemDark ? PortThemes.DarkId : "Light",
                        $"跟随系统（{(systemDark ? "深色" : "浅色")}）")
                    : (legacyTheme ?? "Light", "旧版 settings.json");
        Console.WriteLine($"[cubit-port] 主题来源 {themeSource}：{themeId}");
        Console.WriteLine(
            $"[cubit-port] 跟随系统 {(followsSystem ? "生效" : "未生效")}" +
            $"（手动选择 {(state.Theme ?? "(无)")} / 旧版 {legacyTheme ?? "(无)"}）");

        var windowOptions = WindowOptions.DefaultVulkan with
        {
            Title = "便携桌面 · Cubit 实践",
            Position = new Vector2D<int>(left, top),
            Size = new Vector2D<int>(width, height),
            VSync = true,
            WindowBorder = borderless ? WindowBorder.Hidden : WindowBorder.Resizable,
            // 只有自检窗口需要盖在别的窗口之上（跨进程抢前台不可靠）；正常外观保持普通层叠。
            // --topmost 给抓图探针用：不置顶的话截图里可能被别的窗口挡住。
            TopMost = alphaReport || HasFlag(args, "--topmost"),
            // 先不显示：从创建到第一帧之间要初始化 Vulkan，露着只会看到一块空白。
            // 真正显示放在 Load 末尾，和上浮的起点在同一处定好（见下）
            IsVisible = false,
        };

        using var view = Window.Create(windowOptions);
        Console.WriteLine($"[cubit-port] 窗口已创建 api={view.API.API} size={view.Size.X}x{view.Size.Y}");

        var window = new GlfwGameWindow(view);

        // 必须在 Engine.Run 建交换链之前设置，否则首批交换链还是不带 alpha 的
        window.WantsTransparentSurface = wantsTransparency;
        Console.WriteLine($"[cubit-port] 透明合成请求 {(wantsTransparency ? "开" : "关")}");

        using var engine = new Engine(window);
        Console.WriteLine("[cubit-port] 引擎已构造，准备 Run");

        PortableDesktopNode? node = null;
        ImGuiRenderer? imgui = null;
        IInputContext? input = null;
        Win32WindowFrame? frame = null;
        // 文件拖放的 OLE 接收器：只有在它挂上之后，遮罩才知道"文件正悬在窗口上"
        FileDropTarget? dropTarget = null;
        // 系统设置监听：跟着"自定义外壳"一起子类化窗口过程，靠链式调用互不干扰
        SystemThemeWatcher? themeWatcher = null;
        var scale = 1f;
        var closeHandled = 0;
        var frameIndex = 0;
        var baseline = (X: 0, Y: 0, Width: 0, Height: 0);

        // 实测结论（200% 缩放）：Silk.NET 的 mouse.Position 已经是客户区物理像素，
        // 与 ImGui 的 DisplaySize（交换链像素）同一坐标系，不能再乘一次缩放。
        // 乘了会偏一整格——第一张卡的位置命中的是第二张。
        Vector2 ToFramebuffer(Vector2 position) => position;

        // 启动上浮：旧版 PlayWindowEntrance 把根 Border 从 Y=14 浮到 0（340ms，CubicEase EaseOut）。
        // WPF 是分层窗口，那 14 DIP 是窗口内的一块透明缝；这里是不透明窗口，窗口内没有
        // "面板之外"的画布，所以改由外壳层来做——整窗从 +14 滑到原位，观感一致。
        var riseDistance = 0;
        var riseStartX = 0;
        var riseStartY = 0;
        var riseElapsed = 0d;
        var riseRunning = false;

        engine.Load += () =>
        {
            scale = window.ContentScale <= 0 ? 1f : window.ContentScale;
            GlfwWindowMetrics.ApplyLogicalSize(view, scale, width, height);

            if (wantsTransparency)
            {
                // 预乘合成下 RGB 必须 <= alpha：(0,0,0,0) 才是合法的全透明。
                // 不透明对照用饱和红，两者靠"窗口区域是红/黑，还是与窗口外同色"来判定。
                engine.Vulkan!.SceneClearColor = alphaOpaque
                    ? new Vector4(1f, 0f, 0f, 1f)
                    : new Vector4(0f, 0f, 0f, 0f);
                Console.WriteLine(
                    $"[cubit-port] 交换链带 alpha={engine.Vulkan!.TransparentSurfaceActive} " +
                    $"clear={(alphaOpaque ? "红" : "全透明")}");
            }

            imgui = new ImGuiRenderer(engine.Vulkan!);
            Console.WriteLine(
                $"[icon-font] available={imgui.HasIconFont} px={(imgui.HasIconFont ? ImGuiRenderer.IconFontPixels : 0):0}");
            engine.Vulkan!.Overlay += (commandBuffer, framebuffer, extent, _, frameSlot) =>
                imgui.Draw(commandBuffer, framebuffer, extent, frameSlot);

            SystemAppearance.ApplyWindowIcon(window.NativeHandle);
            SystemAppearance.ApplyDarkTitleBar(window.NativeHandle, SystemAppearance.IsDarkMode);

            if (borderless)
            {
                // 外壳要在窗口可见后挂：样式变化会触发一次非客户区重算，早点挂能少闪一下
                frame = Win32WindowFrame.TryAttach(window.NativeHandle, new WindowFrameOptions
                {
                    ResizeBorder = 8,
                    MinimumWidth = 320,
                    MinimumHeight = 400,
                    // 与 UI 里的常量一致：标题栏 48，右侧「主题 92 + 三个 32」共 196 宽
                    TitleBarHeight = 48,
                    CaptionButtonsWidth = 8 + 92 + 8 + 32 * 3 + 8,
                });
                Console.WriteLine(
                    $"[cubit-port] frame={(frame is null ? "none" : "custom")} " +
                    $"resize-border={frame?.ResizeBorderPixels ?? 0}px maximized={frame?.IsMaximized}");
            }

            node = alphaReport
                ? null
                : new PortableDesktopNode(
                    imgui, scale, dataDirectory, frame, window.NativeHandle,
                    translucent, allowLaunch, initialSearch, themeId, zones, state,
                    followsSystem, systemDark, acrylic, acrylicAlpha, zoneWrite);

            if (node is not null && dropTest is not null)
            {
                node.DropTestPath = dropTest;
                node.DropTestDelay = dropDelay;
            }

            if (node is not null && dropHover)
            {
                node.DropHoverForTest = true;
            }

            // OLE 接收器要等窗口出来才挂得上（此时才有 HWND），且必须挂在界面线程
            dropTarget = FileDropTarget.TryAttach(
                window.NativeHandle,
                over => node?.NotifyFileDrag(over),
                paths => node?.HandleFilesDropped(paths));

            Console.WriteLine(
                $"[cubit-port] hwnd=0x{window.NativeHandle:X} scale={scale:0.##} " +
                $"fb={view.FramebufferSize.X}x{view.FramebufferSize.Y} items={node?.ItemCount ?? 0}");

            // 供 probes/alpha-shot.py 定位抓图区域（客户端矩形，物理像素）
            if (frame is not null)
            {
                var client = frame.ClientRectangle;
                if (client.Width > 0)
                {
                    Console.WriteLine(
                        $"[WindowRect] hwnd=0x{window.NativeHandle:X} " +
                        $"rect={client.X},{client.Y} {client.Width}x{client.Height}");
                }

                // 窗口此刻还在创建时的位置，这就是动画的落点。真正压低发生在 Load 末尾
                // （那时才拿得到真实缩放）。动画按绝对目标推进而不是逐帧增量：
                // 增量会累积取整误差，落定时可能差一两个像素，和保存的窗口位置对不上。
                riseDistance = HasFlag(args, "--no-rise") ? 0 : (int)Math.Round(14 * scale);
                riseStartX = client.X;
                riseStartY = client.Y;
                riseRunning = riseDistance > 0;
                if (riseRunning)
                {
                    Console.WriteLine(
                        $"[rise] from=+{riseDistance}px to={riseStartY} duration=340ms");
                }
            }

            // 系统设置变化监听。必须挂在 frame 之后：两边都是子类化窗口过程，
            // 后挂的那个链接到前一个，销毁顺序则相反（见 finally）——
            // 先挂后销毁会让链上留着一段已经释放的委托。
            if (followSystemAllowed && node is { } desktopNode)
            {
                themeWatcher = SystemThemeWatcher.TryAttach(window.NativeHandle);
                if (themeWatcher is null)
                {
                    Console.WriteLine("[theme] 系统设置监听 未挂上（非 Windows 或句柄无效）");
                }
                else
                {
                    themeWatcher.Changed += () =>
                    {
                        var dark = ReadSystemDark();
                        Console.WriteLine($"[theme] system-change={(dark ? "dark" : "light")}");
                        desktopNode.NotifySystemTheme(dark);
                    };
                    Console.WriteLine("[theme] 系统设置监听 已挂上（WM_SETTINGCHANGE）");
                }
            }

            // 上浮的起点：窗口此刻还在创建时的位置，先整体压低 14 DIP，再交给 engine.Update
            // 逐帧抬回去（旧版 PlayWindowEntrance：14 / 340ms / CubicEase EaseOut）。
            // 放在这里是因为只有到 Load 才拿得到真实缩放（ContentScale 在窗口刚建好时还是 1.0）。
            if (riseRunning)
            {
                frame?.MoveTo(riseStartX, riseStartY + riseDistance);
            }

            // 第一帧马上就要画了，这时候露出来正好是"面板在 +14 处、准备上浮"的那一瞬
            view.IsVisible = true;
            // WinExe 下上面这次就是进程的第一次 ShowWindow，可能被启动信息改写成 SW_HIDE
            // （从终端 / 后台启动时），所以再补一次原生调用兜底
            ForceShowWindow(view);

            input = view.CreateInput();
            Console.WriteLine($"[cubit-port] 输入设备 keyboards={input.Keyboards.Count} mice={input.Mice.Count} joysticks={input.Joysticks.Count}");
            foreach (var keyboard in input.Keyboards)
            {
                keyboard.KeyChar += (_, character) =>
                {
                    if (HasFlag(args, "--log-input"))
                    {
                        Console.WriteLine($"[input] char=0x{(int)character:X4}");
                    }

                    ImGuiApi.GetIO().AddInputCharacter(character);
                };

                // 字符只负责"插入文字"；退格/回车/方向键/修饰键都走 KeyEvent。
                // 缺这一条时，文本框能显示输入的字母，但退格、确认都按不动。
                keyboard.KeyDown += (_, key, _) =>
                {
                    if (PortKeys.TryMap(key, out var mapped))
                    {
                        ImGuiApi.GetIO().AddKeyEvent(mapped, true);
                    }
                };
                keyboard.KeyUp += (_, key, _) =>
                {
                    if (PortKeys.TryMap(key, out var mapped))
                    {
                        ImGuiApi.GetIO().AddKeyEvent(mapped, false);
                    }
                };
            }

            foreach (var mouse in input.Mice)
            {
                mouse.MouseMove += (_, position) =>
                {
                    var point = ToFramebuffer(position);
                    ImGuiApi.GetIO().AddMousePosEvent(point.X, point.Y);
                };
                mouse.MouseDown += (_, button) =>
                {
                    // 刚获得焦点就点击时可能还没有移动事件，先同步一次指针位置
                    var point = ToFramebuffer(mouse.Position);
                    ImGuiApi.GetIO().AddMousePosEvent(point.X, point.Y);
                    ImGuiApi.GetIO().AddMouseButtonEvent((int)button, true);
                };
                mouse.MouseUp += (_, button) => ImGuiApi.GetIO().AddMouseButtonEvent((int)button, false);
                mouse.Scroll += (_, wheel) => ImGuiApi.GetIO().AddMouseWheelEvent(0, wheel.Y);
            }
        };

        engine.Update += delta =>
        {
            if (riseRunning && frame is not null)
            {
                riseElapsed += Math.Clamp(delta, 0d, 0.1d);
                var t = Math.Clamp(riseElapsed / 0.34, 0d, 1d);
                // CubicEase EaseOut 就是 1-(1-t)^3
                var eased = 1d - Math.Pow(1d - t, 3d);
                frame.MoveTo(riseStartX, riseStartY + (int)Math.Round(riseDistance * (1d - eased)));
                if (t >= 1d)
                {
                    frame.MoveTo(riseStartX, riseStartY);
                    riseRunning = false;
                    Console.WriteLine("[rise] done");
                }
            }

            node?.Update(delta);

            if (alphaReport)
            {
                frameIndex++;
                if (frameIndex == 60)
                {
                    var rect = frame?.ClientRectangle ?? default;
                    Console.WriteLine(
                        $"[AlphaReport] hwnd=0x{window.NativeHandle:X} rect={rect.X},{rect.Y} {rect.Width}x{rect.Height} " +
                        $"alpha={(alphaOpaque ? 1 : 0)} exstyle=0x{(long)GetWindowLongPtrW(window.NativeHandle, -20):X} " +
                        $"layered={(GetWindowLongPtrW(window.NativeHandle, -20) & 0x80000) != 0}");
                }

                // 留足时间给外部截图（--alpha-report 由 probes/alpha-shot.py 配合）
                if (frameIndex >= 1800)
                {
                    view.Close();
                }

                return;
            }

            if (!frameReport || frame is null)
            {
                return;
            }

            frameIndex++;
            switch (frameIndex)
            {
                case 30:
                    baseline = frame.ClientRectangle;
                    Console.WriteLine(
                        $"[FrameReport] style=0x{frame.StyleFlags:X} thick-frame={frame.HasThickFrame} " +
                        $"popup={frame.HasPopupStyle} resize-border={frame.ResizeBorderPixels}px");
                    Console.WriteLine($"[FrameReport] corner-preference={frame.CornerPreference} (2=圆角)");
                    var (x, y, w, h) = baseline;
                    Console.WriteLine(
                        $"[FrameReport] client={x},{y} {w}x{h} " +
                        $"hit: center={frame.HitTestAt(x + w / 2, y + h / 2)} " +
                        $"left={frame.HitTestAt(x + 3, y + h / 2)} " +
                        $"top-right={frame.HitTestAt(x + w - 3, y + 3)} " +
                        $"bottom={frame.HitTestAt(x + w / 2, y + h - 3)}");
                    frame.ToggleMaximize();
                    break;

                case 50:
                    var maximized = frame.ClientRectangle;
                    var work = frame.MonitorWorkArea;
                    Console.WriteLine(
                        $"[FrameReport] maximize: zoomed={frame.IsMaximized} " +
                        $"client={maximized.Width}x{maximized.Height}+{maximized.X}+{maximized.Y} " +
                        $"work={work.Width}x{work.Height}+{work.X}+{work.Y} matches={maximized == work}");
                    frame.ToggleMaximize();
                    break;

                case 70:
                    var restored = frame.ClientRectangle;
                    Console.WriteLine(
                        $"[FrameReport] restore: zoomed={frame.IsMaximized} " +
                        $"client={restored.Width}x{restored.Height}+{restored.X}+{restored.Y} " +
                        $"back-to-baseline={restored == baseline}");
                    view.Close();
                    break;
            }
        };

        // Silk.NET 的输入上下文必须在原生窗口销毁前注销，否则回调落在死句柄上
        view.FileDrop += paths =>
        {
            if (paths.Length == 0)
            {
                return;
            }

            // OLE 挂上之后拖放由它接管；这里再来一遍会说"已经在面板里了"，把状态栏文案顶掉
            if (dropTarget?.IsRegistered == true)
            {
                Console.WriteLine($"[drop] wm_dropfiles ignored files={paths.Length}（OLE 已接管）");
                return;
            }

            Console.WriteLine($"[drop] files={paths.Length}");
            node?.HandleFilesDropped(paths);
        };

        view.Closing += () =>
        {
            Interlocked.Exchange(ref closeHandled, 1);
            var context = input;
            input = null;
            context?.Dispose();
        };

        try
        {
            engine.Run();
        }
        finally
        {
            if (Interlocked.Exchange(ref closeHandled, 1) == 0)
            {
                var context = input;
                input = null;
                context?.Dispose();
            }

            Console.WriteLine($"[cubit-port] 退出，图标纹理 {node?.TextureCount ?? 0} 个");
            node?.Dispose();
            // 接收器要撤在窗口销毁之前：RevokeDragDrop 认的是 HWND
            dropTarget?.Dispose();
            // 监听先于外壳释放：链是 watcher → frame → GLFW，反过来解链会留下一段悬空过程
            themeWatcher?.Dispose();
            frame?.Dispose();
            imgui?.Dispose();
            log.Flush();
        }
    }

    /// <summary>读旧版 settings.json（只读）；目录不存在或读失败时给出默认值。</summary>
    private static AppSettings LoadSettings(string dataDirectory)
    {
        try
        {
            return Directory.Exists(dataDirectory)
                ? new JsonStorageService(dataDirectory).LoadSettings()
                : new AppSettings();
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            return new AppSettings();
        }
    }

    private static bool HasFrameSystemFlag(string[] args) => HasFlag(args, "--frame=system");

    /// <summary>
    /// 从"假系统主题"文件读深浅色（探针用），读不到返回 null 表示"照常走注册表"。
    /// 文件里写 dark / light（大小写不敏感），其余内容视为无效——
    /// 探针写坏文件时程序应该退回真实注册表，而不是崩掉或猜一个值。
    /// </summary>
    private static bool? ReadOverrideFile(string? path)
    {
        if (string.IsNullOrWhiteSpace(path) || !File.Exists(path))
        {
            return null;
        }

        try
        {
            return File.ReadAllText(path).Trim().ToLowerInvariant() switch
            {
                "dark" or "true" or "1" => true,
                "light" or "false" or "0" => false,
                _ => null,
            };
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            return null;
        }
    }

    /// <summary>读 `--key=value` 形式的参数值；没有该参数时返回 null。</summary>
    private static string? ValueOf(string[] args, string key)
    {
        foreach (var argument in args)
        {
            if (argument.StartsWith(key + "=", StringComparison.OrdinalIgnoreCase))
            {
                return argument[(key.Length + 1)..];
            }
        }

        return null;
    }

    private static bool HasFlag(string[] args, string flag) =>
        Array.Exists(args, argument => argument.Equals(flag, StringComparison.OrdinalIgnoreCase));

    private static string ResolveDataDirectory(string[] args)
    {
        for (var index = 0; index < args.Length; index++)
        {
            if (args[index].Equals("--data-dir", StringComparison.OrdinalIgnoreCase) && index + 1 < args.Length)
            {
                return Path.GetFullPath(args[index + 1]);
            }
        }

        var overridden = Environment.GetEnvironmentVariable("PORTABLE_DESKTOP_DATA");
        if (!string.IsNullOrWhiteSpace(overridden))
        {
            return overridden.Trim();
        }

        return Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "PortableDesktop");
    }
}
