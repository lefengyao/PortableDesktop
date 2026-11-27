using System.Numerics;

namespace Cubit.Apps.PortableDesktop;

/// <summary>
/// 一套主题的绘制用颜色。
///
/// 取值来自旧版 `PortableDesktop/Themes/{Id}Theme.xaml`，键名写在每个属性上——
/// 旧版改色时这里要跟着改，`probes/theme-check.py` 会逐值比对两边的十六进制，
/// 漏改会直接报出来（不然两版颜色就悄悄分叉了）。
///
/// 与旧版的两处已知差异：
/// 1. 旧版窗口底色/卡片底色是 <c>LinearGradientBrush</c>，ImGui 画渐变要两色；
///    这里保留渐变两端，卡片只取起始色（纯白），视觉几乎看不出差别。
/// 2. 旧版 AcrylicTheme 只是"蓝灰配色"，并没有真的毛玻璃（窗口透明是
///    MainWindow 的 AllowsTransparency，跟主题无关）。这里照实复刻颜色，
///    真正的半透明/毛玻璃仍由 `--translucent` + 交换链 alpha 管。
/// </summary>
internal sealed class ThemePalette
{
    private ThemePalette(string id)
    {
        Id = id;
        DisplayName = PortThemes.DisplayName(id);
    }

    public string Id { get; }

    public string DisplayName { get; }

    /// <summary>WindowBackgroundBrush 起始色。</summary>
    public Vector4 WindowTop { get; private init; } = default!;

    /// <summary>WindowBackgroundBrush 结束色。</summary>
    public Vector4 WindowBottom { get; private init; } = default!;

    /// <summary>TitleBarBackgroundBrush。</summary>
    public Vector4 TitleBar { get; private init; } = default!;

    /// <summary>WindowForegroundBrush。</summary>
    public Vector4 Foreground { get; private init; } = default!;

    /// <summary>TitleBarButtonForegroundBrush（次要文字、状态栏用）。</summary>
    public Vector4 Muted { get; private init; } = default!;

    /// <summary>SeparatorBrush。</summary>
    public Vector4 Separator { get; private init; } = default!;

    /// <summary>CardBackgroundBrush 起始色。</summary>
    public Vector4 Card { get; private init; } = default!;

    /// <summary>CardHoverBackgroundBrush。</summary>
    public Vector4 CardHover { get; private init; } = default!;

    /// <summary>CardBorderBrush。</summary>
    public Vector4 CardBorder { get; private init; } = default!;

    /// <summary>CardHoverBorderBrush。</summary>
    public Vector4 CardHoverBorder { get; private init; } = default!;

    /// <summary>IconContainerBrush 起始色。</summary>
    public Vector4 Plate { get; private init; } = default!;

    /// <summary>IconContainerHotBrush 起始色。</summary>
    public Vector4 PlateHover { get; private init; } = default!;

    /// <summary>IconPlateBorderBrush。</summary>
    public Vector4 PlateBorder { get; private init; } = default!;

    /// <summary>AccentBrush。</summary>
    public Vector4 Accent { get; private init; } = default!;

    /// <summary>AccentHoverBrush。</summary>
    public Vector4 AccentHover { get; private init; } = default!;

    /// <summary>AccentSoftBrush（强调色的浅底，用于选中/悬停）。</summary>
    public Vector4 AccentSoft { get; private init; } = default!;

    /// <summary>TitleBarButtonHoverBrush。</summary>
    public Vector4 TitleBarButtonHover { get; private init; } = default!;

    /// <summary>ComboBoxBackgroundBrush（分段控件/主题下拉/搜索框的底）。</summary>
    public Vector4 ComboBg { get; private init; } = default!;

    /// <summary>ComboBoxBorderBrush。</summary>
    public Vector4 ComboBorder { get; private init; } = default!;

    /// <summary>EmptyStateBorderBrush（空状态虚线框）。</summary>
    public Vector4 EmptyBorder { get; private init; } = default!;

    /// <summary>EmptyStateForegroundBrush（空状态图标与副标题）。</summary>
    public Vector4 EmptyForeground { get; private init; } = default!;

    /// <summary>EmptyStateTitleBrush（空状态主标题）。</summary>
    public Vector4 EmptyTitle { get; private init; } = default!;

    /// <summary>DropOverlayBrush（拖入文件时的遮罩与虚线框）。</summary>
    public Vector4 DropOverlay { get; private init; } = default!;

    /// <summary>OnAccentForegroundBrush（强调色底上的字）。四套旧主题都是白色。</summary>
    public Vector4 OnAccent { get; private init; } = new(1f, 1f, 1f, 1f);

    /// <summary>ScrollBarTrackBrush。</summary>
    public Vector4 ScrollTrack { get; private init; } = default!;

    /// <summary>ScrollBarThumbBrush。</summary>
    public Vector4 ScrollThumb { get; private init; } = default!;

    /// <summary>ZoneBackgroundBrush（分区本体底色）。</summary>
    public Vector4 ZoneBackground { get; private init; } = default!;

    /// <summary>ZoneBorderBrush。</summary>
    public Vector4 ZoneBorder { get; private init; } = default!;

    /// <summary>ZoneHeaderBrush（分区标题栏）。</summary>
    public Vector4 ZoneHeader { get; private init; } = default!;

    /// <summary>ZoneTextBrush（分区标题文字）。</summary>
    public Vector4 ZoneText { get; private init; } = default!;

    /// <summary>ZoneMutedTextBrush（分区标题栏的握把/次要图形）。</summary>
    public Vector4 ZoneMutedText { get; private init; } = default!;

    /// <summary>任意（含非法/空）主题标识 → 对应调色板；非法值回落到浅色。</summary>
    public static ThemePalette For(string? id) => id?.Trim().ToLowerInvariant() switch
    {
        "pink" => Pink(),
        "acrylic" => Acrylic(),
        "green" => Green(),
        "dark" => Dark(),
        _ => Light(),
    };

    private static ThemePalette Light() => new("Light")
    {
        WindowTop = Rgb(0xFBFCFF),
        WindowBottom = Rgb(0xF1F3FB),
        TitleBar = Rgb(0xFFFFFF),
        Foreground = Rgb(0x1A1A2E),
        Muted = Rgb(0x6B6B85),
        Separator = Rgb(0xE6E6F0),
        Card = Rgb(0xFFFFFF),
        CardHover = Rgb(0xF5F3FF),
        CardBorder = Rgb(0xE9E9F3),
        CardHoverBorder = Rgb(0xD6CFFF),
        Plate = Rgb(0xF5F2FF),
        PlateHover = Rgb(0xE6DEFF),
        PlateBorder = Rgb(0xE4DDFF),
        Accent = Rgb(0x6C5CE7),
        AccentHover = Rgb(0x5A4BD1),
        AccentSoft = Rgb(0xEFECFF),
        TitleBarButtonHover = Rgb(0xEDEDF7),
        ComboBg = Rgb(0xF2F3FA),
        ComboBorder = Rgb(0xDDDEEB),
        EmptyBorder = Rgb(0xDCDCE8),
        EmptyForeground = Rgb(0x9A9AB0),
        EmptyTitle = Rgb(0x1A1A2E),
        DropOverlay = Rgb(0x6C5CE7),
        ScrollTrack = Rgb(0xF1F1F8),
        ScrollThumb = Rgb(0xC9C9DC),
        ZoneBackground = Rgb(0xF8F8FD),
        ZoneBorder = Rgb(0xE4E4F1),
        ZoneHeader = Rgb(0xEFECFF),
        ZoneText = Rgb(0x1A1A2E),
        ZoneMutedText = Rgb(0x9A9AB0),
    };

    private static ThemePalette Pink() => new("Pink")
    {
        WindowTop = Rgb(0xFFFAFC),
        WindowBottom = Rgb(0xFDEDF4),
        TitleBar = Rgb(0xFFFFFF),
        Foreground = Rgb(0x3A1F2B),
        Muted = Rgb(0x9A6B80),
        Separator = Rgb(0xF3DFE9),
        Card = Rgb(0xFFFFFF),
        CardHover = Rgb(0xFFF0F7),
        CardBorder = Rgb(0xF6DDE9),
        CardHoverBorder = Rgb(0xF5BBD6),
        Plate = Rgb(0xFFF1F7),
        PlateHover = Rgb(0xFFD9EA),
        PlateBorder = Rgb(0xF8D3E4),
        Accent = Rgb(0xEC4899),
        AccentHover = Rgb(0xDB2777),
        AccentSoft = Rgb(0xFDEBF4),
        TitleBarButtonHover = Rgb(0xFBEAF2),
        ComboBg = Rgb(0xFDF1F6),
        ComboBorder = Rgb(0xF2D5E2),
        EmptyBorder = Rgb(0xF0D7E3),
        EmptyForeground = Rgb(0xB08A9C),
        EmptyTitle = Rgb(0x3A1F2B),
        DropOverlay = Rgb(0xEC4899),
        ScrollTrack = Rgb(0xFDF1F6),
        ScrollThumb = Rgb(0xE8C0D3),
        ZoneBackground = Rgb(0xFFF7FB),
        ZoneBorder = Rgb(0xF7DDEA),
        ZoneHeader = Rgb(0xFDEBF4),
        ZoneText = Rgb(0x3A1F2B),
        ZoneMutedText = Rgb(0xB08A9C),
    };

    private static ThemePalette Acrylic() => new("Acrylic")
    {
        WindowTop = Rgb(0xF8FBFF),
        WindowBottom = Rgb(0xE9F2FB),
        TitleBar = Rgb(0xFFFFFF),
        Foreground = Rgb(0x16283C),
        Muted = Rgb(0x5B8AA0),
        Separator = Rgb(0xDCEBF6),
        Card = Rgb(0xFFFFFF),
        CardHover = Rgb(0xEAF6FC),
        CardBorder = Rgb(0xDCE9F7),
        CardHoverBorder = Rgb(0xB6E3F0),
        Plate = Rgb(0xEDFAFD),
        PlateHover = Rgb(0xD2EEF6),
        PlateBorder = Rgb(0xCBE8F1),
        Accent = Rgb(0x00A6C0),
        AccentHover = Rgb(0x0090A8),
        AccentSoft = Rgb(0xE6F7FA),
        TitleBarButtonHover = Rgb(0xE3F3FA),
        ComboBg = Rgb(0xEFF7FC),
        ComboBorder = Rgb(0xCDE2F0),
        EmptyBorder = Rgb(0xCFE3F0),
        EmptyForeground = Rgb(0x7FA0B4),
        EmptyTitle = Rgb(0x16283C),
        DropOverlay = Rgb(0x00A6C0),
        ScrollTrack = Rgb(0xEEF7FC),
        ScrollThumb = Rgb(0xB9D5E6),
        ZoneBackground = Rgb(0xF2FAFE),
        ZoneBorder = Rgb(0xD5E9F4),
        ZoneHeader = Rgb(0xE6F7FA),
        ZoneText = Rgb(0x16283C),
        ZoneMutedText = Rgb(0x7FA0B4),
    };

    private static ThemePalette Green() => new("Green")
    {
        WindowTop = Rgb(0xFAFDFB),
        WindowBottom = Rgb(0xEAF6EE),
        TitleBar = Rgb(0xFFFFFF),
        Foreground = Rgb(0x16301F),
        Muted = Rgb(0x5E8A70),
        Separator = Rgb(0xDDEBE3),
        Card = Rgb(0xFFFFFF),
        CardHover = Rgb(0xEDF8F1),
        CardBorder = Rgb(0xDDEBE2),
        CardHoverBorder = Rgb(0xBCE3CD),
        Plate = Rgb(0xEEF9F2),
        PlateHover = Rgb(0xD5EEDF),
        PlateBorder = Rgb(0xCEE9DA),
        Accent = Rgb(0x2FA36B),
        AccentHover = Rgb(0x268A59),
        AccentSoft = Rgb(0xE8F6EE),
        TitleBarButtonHover = Rgb(0xE6F5EC),
        ComboBg = Rgb(0xF1F9F4),
        ComboBorder = Rgb(0xD2E7DA),
        EmptyBorder = Rgb(0xD3E5DA),
        EmptyForeground = Rgb(0x7FA38D),
        EmptyTitle = Rgb(0x16301F),
        DropOverlay = Rgb(0x2FA36B),
        ScrollTrack = Rgb(0xF0F9F3),
        ScrollThumb = Rgb(0xBCDAC8),
        ZoneBackground = Rgb(0xF5FBF7),
        ZoneBorder = Rgb(0xDCEBE2),
        ZoneHeader = Rgb(0xE8F6EE),
        ZoneText = Rgb(0x16301F),
        ZoneMutedText = Rgb(0x7FA38D),
    };

    /// <summary>
    /// 深色：本版新增（旧版没有 dark 主题，也没有对应 XAML）。
    /// 取值不抄任何文件，按 Windows 11 深色底 + 同一套紫色强调色设计：
    /// 正文 #E7E9EF 对卡片 #272A32 对比度约 11.9:1，次要文字 #9CA1AF 约 5.5:1。
    /// </summary>
    private static ThemePalette Dark() => new("Dark")
    {
        WindowTop = Rgb(0x212329),
        WindowBottom = Rgb(0x181A1F),
        TitleBar = Rgb(0x24262C),
        Foreground = Rgb(0xE7E9EF),
        Muted = Rgb(0x9CA1AF),
        Separator = Rgb(0x31343D),
        Card = Rgb(0x272A32),
        CardHover = Rgb(0x30343E),
        CardBorder = Rgb(0x343844),
        CardHoverBorder = Rgb(0x4C5266),
        Plate = Rgb(0x2D313B),
        PlateHover = Rgb(0x373C49),
        PlateBorder = Rgb(0x3B404E),
        Accent = Rgb(0x8B7BFF),
        AccentHover = Rgb(0xA79BFF),
        AccentSoft = Rgb(0x2E2B49),
        TitleBarButtonHover = Rgb(0x32363F),
        ComboBg = Rgb(0x2A2D36),
        ComboBorder = Rgb(0x3A3F4C),
        EmptyBorder = Rgb(0x3A4050),
        EmptyForeground = Rgb(0x9CA1AF),
        EmptyTitle = Rgb(0xE7E9EF),
        DropOverlay = Rgb(0x8B7BFF),
        ScrollTrack = Rgb(0x1F2126),
        ScrollThumb = Rgb(0x3E4350),
        ZoneBackground = Rgb(0x252A33),
        ZoneBorder = Rgb(0x3C4150),
        ZoneHeader = Rgb(0x2B2F39),
        ZoneText = Rgb(0xE7E9EF),
        ZoneMutedText = Rgb(0x848A98),
    };

    private static Vector4 Rgb(uint hex) => new(
        ((hex >> 16) & 0xFF) / 255f,
        ((hex >> 8) & 0xFF) / 255f,
        (hex & 0xFF) / 255f,
        1f);

    /// <summary>
    /// 窗口亚克力的染色值（0xAABBGGRR）。用窗口底色当玻璃色，所以浅色主题是"白玻璃"、
    /// 深色是"黑玻璃"、粉色是带粉的玻璃——不需要为每个主题再单列一个颜色键。
    /// </summary>
    /// <param name="alpha">染色强度，0 全透（只剩模糊）、255 完全遮住背景。</param>
    public uint BackdropTint(byte alpha = 0x99)
    {
        var red = ToByte(WindowTop.X);
        var green = ToByte(WindowTop.Y);
        var blue = ToByte(WindowTop.Z);
        return ((uint)alpha << 24) | ((uint)blue << 16) | ((uint)green << 8) | red;
    }

    private static byte ToByte(float value) =>
        (byte)Math.Clamp((int)Math.Round(value * 255f), 0, 255);
}
