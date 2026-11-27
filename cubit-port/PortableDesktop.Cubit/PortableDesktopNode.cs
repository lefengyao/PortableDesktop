using System.Diagnostics;
using System.Numerics;
using System.Runtime.InteropServices;
using Cubit.Desktop;
using Cubit.ImGui.Rendering;
using Hexa.NET.ImGui;
using PortableDesktop.Models;
using PortableDesktop.Services;
using ImGuiApi = global::Hexa.NET.ImGui.ImGui;

namespace Cubit.Apps.PortableDesktop;

/// <summary>
/// 便携桌面的 Cubit 版 UI。第一版只做「看」和「点」：
/// 读旧版 items.json、用 ImGui 画网格、点图标启动目标程序。
/// 刻意不写任何数据 —— 旧版仍是主力，这里只验证引擎够不够用。
/// </summary>
internal sealed partial class PortableDesktopNode : IDisposable
{
    private const float SlotWidth = 108;
    private const float SlotHeight = 120;
    private const float CardInset = 5;
    private const float PlateSize = 56;

    /// <summary>透明面板四周留白与圆角（逻辑像素）。</summary>
    private const float PanelInset = 8;
    private const float PanelRounding = 14;

    /// <summary>标题栏关闭按钮的红（旧版 CloseButtonForegroundBrush / HoverBackgroundBrush）。</summary>
    private static readonly Vector4 CloseRed = Rgb(0xE5484D);

    /// <summary>状态栏报错色。旧版没有这个键，沿用之前实践版选定的深红。</summary>
    private static readonly Vector4 Danger = Rgb(0xC0392B);

    private readonly ImGuiRenderer _imgui;
    private readonly ImFontPtr _iconFont;
    private readonly bool _hasIconFont;

    /// <summary>半粗字体：旧版 FontWeight="SemiBold" 的标题与强调文案用它。</summary>
    private readonly ImFontPtr _semiboldFont;
    private readonly bool _hasSemiboldFont;
    private readonly float _scale;
    private readonly string _dataDir;
    private readonly IconTextureLoader _icons;
    private readonly List<DesktopItem> _items;
    private readonly List<DesktopItem> _filtered = [];
    private readonly Win32WindowFrame? _frame;
    private readonly nint _owner;

    /// <summary>透明面板：窗口内容四周留空让桌面透出来（对应旧版 WPF 的 AllowsTransparency）。</summary>
    private readonly bool _translucent;

    /// <summary>是否允许点击启动目标程序。自检/抓图时关掉，避免探针误点把真实应用拉起来。</summary>
    private readonly bool _allowLaunch;

    private string _search = string.Empty;
    private bool _focusSearchOnFirstFrame;
    private string _status;
    private bool _disposed;
    private bool _loggedHitAreas;
    private bool _loggedCardHit;
    private int _frames;
    private Vector2 _lastDisplay;

    /// <summary>上一帧的时长（秒）。卡片动画按它推进，帧率变化时速度才不变。</summary>
    private float _deltaSeconds = 1f / 60f;

    /// <summary>上一次记下的"跟随系统"行中心，用来判断弹层位置有没有变（变了才重新落日志）。</summary>
    private Vector2 _lastFollowCenter;

    /// <summary>分区数据只在进入分区视图时才用得到，但要在构造时读一次（数据目录可能不存在）。</summary>
    private bool _zoneBuilt;

    /// <summary>当前配色。运行时可切换（旧版是下拉框换资源字典，这里换调色板）。</summary>
    private ThemePalette _theme;

    /// <summary>实践版自己的界面状态（主题 / 视图）；旧版 settings.json 始终不写。</summary>
    private readonly PortState _state;

    /// <summary>
    /// 当前主题是否由系统深浅色决定。用户手动选过（含把"跟随系统"给的那套固定下来）就为 false。
    /// 只影响弹层里的勾选状态与下次启动的判定，不影响绘制。
    /// </summary>
    private bool _followsSystem;

    /// <summary>
    /// 系统当前深浅色。启动时读一次，运行中收到 WM_SETTINGCHANGE 会更新它，
    /// 跟着一起改的还有弹层里"跟随系统 · 深色/浅色"那行文案。
    /// </summary>
    private bool _systemDark;

    /// <summary>
    /// 待生效的系统深浅色。窗口过程里不能直接改界面状态（那一帧可能正画到一半），
    /// 先记下来，下一帧的 Update 再切。
    /// </summary>
    private bool? _pendingSystemDark;

    /// <summary>窗口是否挂了系统亚克力材质（--acrylic）。材质画在窗口之下，只有留白处看得见。</summary>
    private readonly bool _acrylic;

    /// <summary>亚克力的染色强度；探针换几档比效果时用。</summary>
    private readonly byte _acrylicAlpha;

    public PortableDesktopNode(
        ImGuiRenderer imgui,
        float scale,
        string dataDir,
        Win32WindowFrame? frame = null,
        nint owner = 0,
        bool translucent = false,
        bool allowLaunch = true,
        string? initialSearch = null,
        string? themeId = null,
        bool zones = false,
        PortState? state = null,
        bool followsSystem = false,
        bool systemDark = false,
        bool acrylic = false,
        byte acrylicAlpha = 0x99,
        bool zoneWrite = true)
    {
        _imgui = imgui ?? throw new ArgumentNullException(nameof(imgui));
        _scale = scale <= 0 ? 1f : scale;
        _dataDir = dataDir;
        _frame = frame;
        _owner = owner;
        _translucent = translucent;
        _allowLaunch = allowLaunch;
        _theme = ThemePalette.For(themeId);
        _state = state ?? PortState.Load(string.Empty);
        _followsSystem = followsSystem;
        _systemDark = systemDark;
        _acrylic = acrylic;
        _acrylicAlpha = acrylicAlpha;
        _zoneWriteEnabled = zoneWrite;
        _icons = new IconTextureLoader(imgui);
        // 图标字体由引擎提供（Segoe MDL2，44px 独立字体）。界面里的图标字符都走它，
        // 和旧版 XAML 里的 Text="&#xE8E5;" 同源；系统没有这个字体时退回普通字体，字符缺失但不崩
        _iconFont = imgui.IconFont;
        _hasIconFont = imgui.HasIconFont;

        // 半粗字体（Segoe UI Semibold + 雅黑 Bold），对应旧版 FontWeight="SemiBold"
        _semiboldFont = imgui.SemiboldFont;
        _hasSemiboldFont = imgui.HasSemiboldFont;

        _items = LoadItems(dataDir);
        _zones = LoadZones(dataDir);
        _zoneMode = zones;
        _search = initialSearch ?? string.Empty;
        _focusSearchOnFirstFrame = initialSearch is not null;
        _status = _items.Count == 0
            ? $"没有读到条目（{dataDir}）"
            : zones
                ? $"分区视图 · {_zones.Count} 个分区 / {_items.Count} 项"
                : $"已加载 {_items.Count} 项 · 经典网格只读，分区改动才写盘";
        RefreshFilter();
        Console.WriteLine(
            $"[theme] id={_theme.Id} name={_theme.DisplayName} " +
            $"follow={(_followsSystem ? $"system(系统{(_systemDark ? "深色" : "浅色")})" : "manual")}");
        RefreshBackdrop();
    }

    /// <summary>
    /// 按当前主题重设亚克力染色。材质在 DWM 里，换主题不重设的话玻璃色调会留在上一套颜色上。
    /// 没开 --acrylic、或窗口句柄无效时什么都不做。
    /// </summary>
    private void RefreshBackdrop()
    {
        if (!_acrylic || _owner == 0)
        {
            return;
        }

        var tint = _theme.BackdropTint(_acrylicAlpha);
        var applied = WindowBackdrop.TryApply(_owner, WindowBackdropKind.Acrylic, tint);
        Console.WriteLine(
            $"[backdrop] acrylic={(applied ? "on" : "failed")} tint=0x{tint:X8} " +
            $"alpha={_acrylicAlpha} theme={_theme.Id}" +
            (applied || WindowBackdrop.IsSupported ? "" : " supported=false"));
    }

    public int ItemCount => _items.Count;

    public int TextureCount => _icons.CachedCount;

    public string ThemeId => _theme.Id;

    public string DataDirectory => _dataDir;

    /// <summary>当前是否由系统深浅色决定主题（弹层勾选状态、状态栏文案都看它）。</summary>
    public bool FollowsSystem => _followsSystem;

    /// <summary>
    /// 窗口过程收到 WM_SETTINGCHANGE 后调这里。只记录，不立刻改状态——
    /// 那条消息是在消息泵里派发的，此刻界面可能正处于一帧中间。
    /// </summary>
    /// <remarks>
    /// 没在跟随（用户手动选过）时也记一笔日志：探针要能区分"消息没到"和"到了但不该跟"，
    /// 否则失败时只能猜。
    /// </remarks>
    public void NotifySystemTheme(bool dark)
    {
        Console.WriteLine(
            $"[theme] system={(dark ? "dark" : "light")} received follows={_followsSystem} current={_theme.Id}");
        if (!_followsSystem || dark == _systemDark)
        {
            return;
        }

        _pendingSystemDark = dark;
    }

    private static List<DesktopItem> LoadItems(string dataDir)
    {
        try
        {
            if (!Directory.Exists(dataDir))
            {
                return [];
            }

            // JsonStorageService 构造时会 CreateDirectory，这里先确认目录存在，
            // 保证这次实践不会在用户磁盘上凭空建出目录
            return new JsonStorageService(dataDir).LoadItems();
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            return [];
        }
    }

    public void Update(double delta)
    {
        var io = ImGuiApi.GetIO();
        var display = io.DisplaySize;
        if (display != _lastDisplay)
        {
            // 界面按 DisplaySize 排版，窗口比它小就会画到窗口外面（截图上表现为
            // 底部的状态栏"跑到面板外面"）。尺寸一变就记一笔，排查时能对上时间线。
            Console.WriteLine($"[size] display={display.X:0}x{display.Y:0} frame={_frames}");
            _lastDisplay = display;
        }

        // 帧长可能为 0（同帧重建）或异常大（窗口被拖动时阻塞）；夹一下，动画不会跳
        _deltaSeconds = (float)Math.Clamp(delta, 0d, 0.1d);
        if (_deltaSeconds <= 0f)
        {
            _deltaSeconds = 1f / 60f;
        }

        _entranceTime += _deltaSeconds;

        if (_contentAlpha < 1f)
        {
            _contentAlpha = Math.Min(1f, _contentAlpha + _deltaSeconds / 0.22f);
        }

        // 拖入遮罩的淡入淡出与"文件还悬着吗"一起在这里推进
        UpdateDropOverlay();

        // 状态文案只在工具栏说明位停留 2.4 秒（旧版 ShowTransientHint 的口径）
        if (!string.Equals(_status, _lastStatus, StringComparison.Ordinal))
        {
            _lastStatus = _status;
            _statusAge = 0f;
        }
        else
        {
            _statusAge += _deltaSeconds;
        }

        _imgui.NewFrame(io, delta);

        // 系统在这期间换过深浅色的话，切在开帧之前：这一帧整块按新配色画，
        // 不会出现"上半截浅色下半截深色"的过渡帧
        if (_pendingSystemDark is { } systemDark)
        {
            _pendingSystemDark = null;
            ApplyLiveSystemTheme(systemDark);
        }

        RunDropTestIfNeeded();
        BuildUi();
        _imgui.Render();
        _frames++;
    }

    private void BuildUi()
    {
        var display = ImGuiApi.GetIO().DisplaySize;
        var s = _scale;

        ImGuiApi.SetNextWindowPos(Vector2.Zero);
        ImGuiApi.SetNextWindowSize(display);
        ImGuiApi.PushStyleVar(ImGuiStyleVar.WindowPadding, Vector2.Zero);
        ImGuiApi.PushStyleVar(ImGuiStyleVar.WindowBorderSize, 0f);

        const ImGuiWindowFlags flags =
            ImGuiWindowFlags.NoTitleBar | ImGuiWindowFlags.NoResize | ImGuiWindowFlags.NoMove |
            ImGuiWindowFlags.NoScrollbar | ImGuiWindowFlags.NoCollapse | ImGuiWindowFlags.NoBackground |
            ImGuiWindowFlags.NoBringToFrontOnFocus;

        if (ImGuiApi.Begin("##root", flags))
        {
            var draw = ImGuiApi.GetWindowDrawList();

            // 透明模式：只画面板本身，四周留给桌面（圆角与 DWM 的圆角一致，视觉上连成一体）
            var inset = _translucent ? PanelInset * s : 0f;
            if (_translucent)
            {
                // 圆角矩形没有渐变版本，取 WindowBackgroundBrush 起始色；
                // 渐变本身很淡，与不透明模式肉眼几乎无差
                draw.AddRectFilled(
                    new Vector2(inset, inset),
                    new Vector2(display.X - inset, display.Y - inset),
                    U32(Fade(_theme.WindowTop)),
                    PanelRounding * s);
            }
            else
            {
                draw.AddRectFilledMultiColor(
                    Vector2.Zero, display,
                    U32(Fade(_theme.WindowTop)), U32(Fade(_theme.WindowTop)),
                    U32(Fade(_theme.WindowBottom)), U32(Fade(_theme.WindowBottom)));
            }

            // ImGui 自己的控件（按钮、TextColored、弹层）走的是 style.Alpha，不经过 Col/U32。
            // 入场淡入要整窗一致，这里也压一份——否则卡片淡进来了、按钮还是实心。
            ImGuiApi.GetStyle().Alpha = DrawAlpha;

            // 所有内容裁进面板，免得圆角外侧露出直角
            if (_translucent)
            {
                ImGuiApi.PushClipRect(
                    new Vector2(inset, inset),
                    new Vector2(display.X - inset, display.Y - inset),
                    true);
            }

            // 自定义标题栏占顶部一条；系统标题栏模式下这一条不画，内容整体上移
            var topOffset = (_frame is not null ? TitleBarHeight : 0) * s;
            if (_frame is not null)
            {
                DrawTitleBar(s, display);
            }

            DrawToolbar(s, display);

            // 分区视图要读 DisplaySize 撑容量，必须等第一帧的尺寸稳定后再建：
            // 首帧 DisplaySize 还是 -1，按它算出来的可用空间会把分区全按最小尺寸处理
            if (_zoneMode && !_zoneBuilt && display.X > 0)
            {
                _zoneBuilt = true;
                BuildZoneGroups();
                Console.WriteLine($"[zones] mode=zones zones={_zones.Count}（启动即分区视图）");
            }

            // 内容区整体挂一层可变的 alpha：切主题时从 0.45 淡回 1（旧版 PlayThemeTransition）
            _inContent = true;
            if (_zoneMode)
            {
                DrawZones(s, display, (_frame is not null ? ContentTop : 34) * s);
            }
            else
            {
                DrawGrid(s, display, (_frame is not null ? ContentTop : 34) * s);
            }

            _inContent = false;

            // 拖入遮罩盖在内容之上、标题栏与工具条之下（旧版它就是 ContentBorder 里的最后一层）
            DrawDropOverlay(s, display, (_frame is not null ? ContentTop : 34) * s);

            if (_translucent)
            {
                ImGuiApi.PopClipRect();
            }
        }

        ImGuiApi.End();
        ImGuiApi.PopStyleVar(2);
    }

    private void DrawThemePopup(float s)
    {
        ImGuiApi.PushStyleColor(ImGuiCol.PopupBg, U32(_theme.Card));
        ImGuiApi.PushStyleColor(ImGuiCol.Text, U32(_theme.Foreground));
        ImGuiApi.PushStyleColor(ImGuiCol.Header, U32(_theme.AccentSoft));
        ImGuiApi.PushStyleColor(ImGuiCol.HeaderHovered, U32(_theme.AccentSoft));
        ImGuiApi.PushStyleColor(ImGuiCol.HeaderActive, U32(_theme.AccentSoft));
        ImGuiApi.PushStyleColor(ImGuiCol.Border, U32(_theme.CardBorder));
        ImGuiApi.PushStyleVar(ImGuiStyleVar.PopupRounding, 12 * s);
        ImGuiApi.PushStyleVar(ImGuiStyleVar.PopupBorderSize, 1 * s);
        ImGuiApi.PushStyleVar(ImGuiStyleVar.WindowPadding, new Vector2(8 * s, 8 * s));
        ImGuiApi.PushStyleVar(ImGuiStyleVar.ItemSpacing, new Vector2(2 * s, 3 * s));

        // 贴在主题下拉的正下方、右边缘对齐（旧版 ComboBox 的弹层也是这样下来的）。
        // 只在出现的那一帧定位，之后让 ImGui 自己管，免得每帧把它按回原位。
        var popupWidth = 168 * s;
        ImGuiApi.SetNextWindowPos(
            new Vector2(_themeRect.Min.X + _themeRect.Size.X - popupWidth - 8 * s, _themeRect.Min.Y + _themeRect.Size.Y + 6 * s),
            ImGuiCond.Appearing);

        if (ImGuiApi.BeginPopup("##theme-picker"))
        {
            var popupMin = ImGuiApi.GetWindowPos();
            var popupMax = popupMin + ImGuiApi.GetWindowSize();
            DrawPopupShadow(ImGuiApi.GetForegroundDrawList(), popupMin, popupMax, 12 * s, 16, 3, 0.20f, s);

            ImGuiApi.PushFont(ImGuiApi.GetFont(), 11.5f * s);
            foreach (var info in PortThemes.All)
            {
                if (ImGuiApi.Selectable(info.DisplayName, info.Id == _theme.Id, ImGuiSelectableFlags.None, new Vector2(152 * s, 26 * s)))
                {
                    ApplyTheme(info.Id);
                }

                // 每行右侧点一个该主题的强调色，选单本身就说明了"点下去会变成什么样"
                var itemMin = ImGuiApi.GetItemRectMin();
                var itemMax = ImGuiApi.GetItemRectMax();
                ImGuiApi.GetWindowDrawList().AddCircleFilled(
                    new Vector2(itemMax.X - 12 * s, (itemMin.Y + itemMax.Y) * 0.5f),
                    Math.Max(3f * s, 2f),
                    U32(ThemePalette.For(info.Id).Accent),
                    14);
            }

            // 退路：手动选过之后想回到"系统深色就深色"。选中它等于清掉本版记住的主题。
            // 这一行不画实心点——它的颜色会和"深色/浅色"那两行撞色，探针按色找行时会选错，
            // 改用空心环表示"由系统决定"。
            ImGuiApi.Separator();
            if (ImGuiApi.Selectable(
                    $"跟随系统 · {(_systemDark ? "深色" : "浅色")}",
                    _followsSystem,
                    ImGuiSelectableFlags.None,
                    new Vector2(152 * s, 0)))
            {
                ApplySystemTheme();
            }

            var followMin = ImGuiApi.GetItemRectMin();
            var followMax = ImGuiApi.GetItemRectMax();
            var followCenter = new Vector2(
                (followMin.X + followMax.X) * 0.5f,
                (followMin.Y + followMax.Y) * 0.5f);
            ImGuiApi.GetWindowDrawList().AddCircle(
                new Vector2(followMax.X - 12 * s, (followMin.Y + followMax.Y) * 0.5f),
                Math.Max(3f * s, 2f),
                U32(ThemePalette.For(_systemDark ? PortThemes.DarkId : "Light").Accent),
                14,
                Math.Max(1.2f * s, 1f));

            // 弹层位置跟着鼠标走、还会被夹到窗口边界内，坐标没法在脚本里算。
            // 位置变了就落一行日志，探针读最后一条直接点（和 [hit] 同一套思路）。
            if (Math.Abs(followCenter.X - _lastFollowCenter.X) > 0.5f
                || Math.Abs(followCenter.Y - _lastFollowCenter.Y) > 0.5f)
            {
                _lastFollowCenter = followCenter;
                Console.WriteLine($"[hit-follow] center={followCenter.X:0},{followCenter.Y:0}");
            }

            ImGuiApi.PopFont();
            ImGuiApi.EndPopup();
        }

        ImGuiApi.PopStyleVar(4);
        ImGuiApi.PopStyleColor(6);
    }

    /// <summary>切主题后让内容区从 0.45 淡回 1（旧版 PlayThemeTransition，220ms）。</summary>
    private void BeginThemeTransition() => _contentAlpha = 0.45f;

    private void ApplyTheme(string? id)
    {
        var next = ThemePalette.For(id);

        // 点在当前这一行：本来就在跟随系统时，这一下等于"把系统给的这套固定下来"，要写盘；
        // 否则真的什么都没变，直接返回（免得探针多点一下就以为"切过"）
        if (next.Id == _theme.Id && !_followsSystem)
        {
            return;
        }

        _followsSystem = false;
        if (next.Id != _theme.Id)
        {
            _theme = next;
            BeginThemeTransition();
            Console.WriteLine($"[theme] id={_theme.Id} name={_theme.DisplayName} switched=ui");
        }

        _status = $"主题：{_theme.DisplayName} · 已记住";

        // 只写本版 state.json：旧版 settings.json 一个字节都不动
        _state.Theme = _theme.Id;
        _state.Save();
        Console.WriteLine($"[state] saved theme={_theme.Id} zones={_state.ZoneMode?.ToString() ?? "(未记)"} file={_state.FilePath}");
        RefreshBackdrop();
    }

    /// <summary>
    /// 系统在运行中换了深浅色、而当前正在跟随时，悄悄把配色换过去。
    /// **不写 state.json**：跟随状态的约定就是"只记跟不跟，不记跟到哪"，
    /// 下次系统换回来这边也要能自动换回去。
    /// </summary>
    private void ApplyLiveSystemTheme(bool dark)
    {
        _systemDark = dark;
        var next = ThemePalette.For(dark ? PortThemes.DarkId : "Light");
        if (next.Id == _theme.Id)
        {
            return;
        }

        _theme = next;
        BeginThemeTransition();
        _status = $"系统切到{(dark ? "深色" : "浅色")} · 已自动跟随";
        Console.WriteLine($"[theme] follow=system live dark={dark} id={_theme.Id}");
        RefreshBackdrop();
    }

    /// <summary>
    /// 交给系统深浅色决定：清掉本版记住的主题，下次启动重新跟随。
    /// 立即切到系统当前对应的那套，用户不用重启就能看到"跟随"是什么效果。
    /// </summary>
    private void ApplySystemTheme()
    {
        var already = _followsSystem;
        _followsSystem = true;
        _state.Theme = null;
        _state.Save();

        var next = ThemePalette.For(_systemDark ? PortThemes.DarkId : "Light");
        if (next.Id != _theme.Id)
        {
            _theme = next;
            BeginThemeTransition();
            Console.WriteLine($"[theme] id={_theme.Id} name={_theme.DisplayName} switched=ui");
        }

        _status = $"主题：跟随系统（{(_systemDark ? "深色" : "浅色")}）· 已记住";
        if (!already)
        {
            Console.WriteLine($"[theme] follow=system dark={_systemDark} id={_theme.Id}");
        }

        Console.WriteLine($"[state] saved theme=(null) zones={_state.ZoneMode?.ToString() ?? "(未记)"} file={_state.FilePath}");
        RefreshBackdrop();
    }

    /// <summary>
    /// 右上角的"+"：调系统原生文件选择器。这一版只把选中的路径写进状态栏，
    /// 不入库也不落盘——旧版数据仍然是唯一权威。
    /// </summary>
    private void PickFiles()
    {
        try
        {
            var paths = Win32FileDialog.OpenFiles(_owner, "添加程序或快捷方式", "程序与快捷方式", "*.exe;*.lnk;*.url;*.bat");
            if (paths is null)
            {
                _status = "已取消";
                return;
            }

            _status = paths.Length switch
            {
                0 => "没有选择文件",
                1 => $"已选择 {Path.GetFileName(paths[0])}（只读演示，未入库）",
                _ => $"已选择 {paths.Length} 个文件（只读演示，未入库）",
            };

            foreach (var path in paths)
            {
                Console.WriteLine($"[cubit-port] 选中 {path}");
            }
        }
        catch (Exception exception) when (exception is COMException or InvalidOperationException or PlatformNotSupportedException)
        {
            _status = $"对话框失败：{exception.Message}";
        }
    }

    private void Launch(DesktopItem item)
    {
        if (string.IsNullOrWhiteSpace(item.TargetPath))
        {
            _status = "该条目没有目标路径";
            return;
        }

        if (!_allowLaunch)
        {
            _status = $"只读自检：已拦下 {item.Name} 的启动";
            Console.WriteLine($"[cubit-port] launch-blocked {item.TargetPath}");
            return;
        }

        try
        {
            Console.WriteLine($"[cubit-port] launch {item.TargetPath}");
            Process.Start(new ProcessStartInfo(item.TargetPath) { UseShellExecute = true });
            _status = $"已启动 {item.Name}";
        }
        catch (Exception exception) when (exception is InvalidOperationException or System.ComponentModel.Win32Exception)
        {
            _status = $"启动失败：{exception.Message}";
        }
    }

    private void RefreshFilter()
    {
        _filtered.Clear();
        var keyword = _search.Trim();
        foreach (var item in _items)
        {
            if (keyword.Length == 0 ||
                item.Name.Contains(keyword, StringComparison.OrdinalIgnoreCase) ||
                item.TargetPath.Contains(keyword, StringComparison.OrdinalIgnoreCase))
            {
                _filtered.Add(item);
            }
        }

        // 自检口径：搜索是一条输入通路（WM_CHAR → GLFW char 回调 → ImGui），
        // 光看界面看不出字符到底有没有进来，落一条日志最省事
        Console.WriteLine($"[search] keyword=\"{keyword}\" matched={_filtered.Count}/{_items.Count}");

        // 过滤结果是"临时提示"：显示 2.4 秒后回到常规说明（旧版 ShowTransientHint 的口径）
        if (keyword.Length > 0)
        {
            _status = $"{_filtered.Count} / {_items.Count} 项匹配";
        }
    }

    /// <summary>按实际字宽二分截断，保证中文名也不会顶出卡片。</summary>
    private static string Ellipsize(string text, float maxWidth)
    {
        if (string.IsNullOrEmpty(text) || ImGuiApi.CalcTextSize(text).X <= maxWidth)
        {
            return text;
        }

        var low = 0;
        var high = text.Length;
        while (low < high)
        {
            var mid = (low + high + 1) / 2;
            if (ImGuiApi.CalcTextSize(string.Concat(text.AsSpan(0, mid), "…")).X <= maxWidth)
            {
                low = mid;
            }
            else
            {
                high = mid - 1;
            }
        }

        return low <= 0 ? "…" : string.Concat(text.AsSpan(0, low), "…");
    }

    private static Vector4 Rgb(uint hex) => new(
        ((hex >> 16) & 0xFF) / 255f,
        ((hex >> 8) & 0xFF) / 255f,
        (hex & 0xFF) / 255f,
        1f);

    /// <summary>
    /// 入场淡入：旧版 <c>PlayWindowEntrance</c> 的 Opacity 段（0 → 1，260ms，CubicEase）。
    /// ImGui 没有全局 transform，上浮 14px 那段做不了——逐坐标加偏移要改三百多处绘制，
    /// 收益只有启动时那 14 个像素，不值。淡入这一半保住，观感已经接近。
    /// </summary>
    private float UiAlpha => Math.Clamp(_entranceTime / 0.26f, 0f, 1f);

    /// <summary>切主题后内容区的短渐显（旧版 PlayThemeTransition：0.45 → 1，220ms）。</summary>
    private float _contentAlpha = 1f;

    /// <summary>当前是否在画内容区：主题渐显只作用于这一层，标题栏不动。</summary>
    private bool _inContent;

    /// <summary>所有绘制的不透明度乘子。颜色最终都从 Col/U32 出去，在这里统一乘最省事。</summary>
    private float DrawAlpha => UiAlpha * (_inContent ? _contentAlpha : 1f);

    /// <summary>压入图标字体（Segoe MDL2）。系统没有图标字体时退回当前字体：字符缺字，但不会乱码。</summary>
    private void PushIconFont(float size) =>
        ImGuiApi.PushFont(_hasIconFont ? _iconFont : ImGuiApi.GetFont(), size);

    /// <summary>
    /// 切到半粗字体。旧版 <c>FontWeight="SemiBold"</c> 只用在少数标题和强调文案上：
    /// 窗口标题、空状态标题、拖入遮罩文案、分区标题、「还没有分区」。
    /// 系统缺雅黑 Bold 时退回常规字体（偏细，但不会缺字）。
    /// </summary>
    private void PushSemiboldFont(float size) =>
        ImGuiApi.PushFont(_hasSemiboldFont ? _semiboldFont : ImGuiApi.GetFont(), size);

    private uint Col(int rgb)
    {
        var color = Rgb((uint)rgb);
        color.W *= DrawAlpha;
        return ImGuiApi.ColorConvertFloat4ToU32(color);
    }

    private uint U32(Vector4 color)
    {
        color.W *= DrawAlpha;
        return ImGuiApi.ColorConvertFloat4ToU32(color);
    }

    /// <summary>
    /// 大块表面的不透明度。挂了亚克力就让面板半透，让玻璃透上来——
    /// 否则整块底色不透明，材质只剩四周 12 像素的一圈，等于没开。
    /// 文字与图标底板不参与：它们要保持清晰。
    /// </summary>
    private float SurfaceAlpha => _acrylic ? 0.78f : 1f;

    /// <summary>给表面色乘一个不透明度。不透明模式下原样返回，不做无谓的浮点运算。</summary>
    private Vector4 Fade(Vector4 color, float extra = 1f)
    {
        if (!_acrylic)
        {
            return color;
        }

        return new Vector4(color.X, color.Y, color.Z, color.W * SurfaceAlpha * extra);
    }

    public void Dispose()
    {
        if (_disposed)
        {
            return;
        }

        _disposed = true;
        _icons.Dispose();
    }
}
