using System.Numerics;
using Hexa.NET.ImGui;
using ImGuiApi = global::Hexa.NET.ImGui.ImGui;

namespace Cubit.Apps.PortableDesktop;

/// <summary>
/// 拖入文件时的整片遮罩（旧版 MainWindow.xaml 的 <c>DropOverlay</c>）。
///
/// 旧版由 WPF 的 <c>DragOver</c> 驱动：底层一层 0.13 的主题色染色（圆角 0,0,16,16），
/// 中间一个 236×152 的虚线框（圆角 18、描边 2、虚线 6 4，注意 WPF 的虚线长度是
/// **描边宽度的倍数**，所以实际是 12 / 8），框里一个下载图标 + 一行 14 号标题。
///
/// 这里拿不到 WPF 的 DragOver，改由 <see cref="FileDropTarget"/>（OLE <c>IDropTarget</c>）驱动：
/// 每次 <c>DragOver</c> 续期一次，140ms 收不到就认为文件已经离开——和旧版的
/// 「DragOver 续期 + 空闲即隐藏」是同一套判据，不会出现鼠标划过卡片时忽明忽暗。
/// </summary>
internal sealed partial class PortableDesktopNode
{
    /// <summary>淡入 140ms / 淡出 170ms（旧版 ShowDropOverlay / HideDropOverlay）。</summary>
    private const float DropFadeIn = 0.14f;
    private const float DropFadeOut = 0.17f;

    /// <summary>多久没收到 DragOver 就认为文件走了（旧版 DragOverlayIdleDelay = 140ms）。</summary>
    private const float DropIdleDelay = 0.14f;

    /// <summary>文件是否还悬在窗口上。</summary>
    private bool _dropHover;

    /// <summary>距上一次 DragOver 过了多久。</summary>
    private float _dropHoverIdle;

    /// <summary>遮罩当前不透明度（0 → 1）。</summary>
    private float _dropAlpha;

    private bool _dropLogged;

    /// <summary>
    /// 自检用：不走真实拖放，直接把遮罩点亮。OLE 拖放没法在脚本里伪造，
    /// 这样至少能自动验证"画得对不对"；"亮不亮"由 <c>[drop-target]</c> 日志守。
    /// </summary>
    public bool DropHoverForTest { get; set; }

    /// <summary>
    /// 拖放接收器回调（OLE 线程上同步到达，实际就在界面线程，因为消息泵是我们自己的）。
    /// DragOver 一次算一次续期。
    /// </summary>
    public void NotifyFileDrag(bool over)
    {
        if (over)
        {
            _dropHover = true;
            _dropHoverIdle = 0f;
            return;
        }

        _dropHover = false;
    }

    private void UpdateDropOverlay()
    {
        if (DropHoverForTest)
        {
            _dropHover = true;
            _dropHoverIdle = 0f;
        }
        else if (_dropHover)
        {
            _dropHoverIdle += _deltaSeconds;
            if (_dropHoverIdle > DropIdleDelay)
            {
                // 光标出了窗口却没收到 DragLeave（拖到别的窗口松手）时的兜底
                _dropHover = false;
            }
        }

        var target = _dropHover ? 1f : 0f;
        var step = _deltaSeconds / (_dropHover ? DropFadeIn : DropFadeOut);
        _dropAlpha = MoveTowards(_dropAlpha, target, step);

        if (_dropHover && !_dropLogged)
        {
            _dropLogged = true;
            Console.WriteLine("[drop-overlay] show");
        }
        else if (!_dropHover && _dropAlpha <= 0f && _dropLogged)
        {
            _dropLogged = false;
            Console.WriteLine("[drop-overlay] hide");
        }
    }

    /// <summary>
    /// 画遮罩。<paramref name="contentTop"/> 是内容区顶边：旧版遮罩在 <c>ContentBorder</c> 里，
    /// 只盖住工具条以下那一块，标题栏与工具条不参与。
    /// </summary>
    private void DrawDropOverlay(float s, Vector2 display, float contentTop)
    {
        if (_dropAlpha <= 0.001f)
        {
            return;
        }

        var alpha = _dropAlpha;
        var inset = _translucent ? PanelInset * s : 0f;
        var min = new Vector2(inset, contentTop);
        var max = new Vector2(display.X - inset, display.Y - inset);

        // 必须用前景绘制列表：卡片画在子窗口里，而子窗口的绘制列表是在根窗口**之后**才提交的，
        // 画进根窗口的会被整片卡片压住（第一版就是这样，只剩虚线框从卡片缝里露出来）。
        var draw = ImGuiApi.GetForegroundDrawList();

        // 底层染色：ContentCornerRadius = 0,0,16,16（上方与工具条相接，只圆下面两角）。
        // 透明模式下圆角收到面板自己的 14，免得 16 的弧从面板边缘外溢出去
        var tintRounding = (_translucent ? PanelRounding : 16) * s;
        draw.AddRectFilled(min, max, Col(_theme.DropOverlay, 0.13f * alpha), tintRounding, ImDrawFlags.RoundCornersBottom);

        var center = new Vector2((min.X + max.X) * 0.5f, (min.Y + max.Y) * 0.5f);
        var box = new Vector2(236 * s, 152 * s);
        var boxMin = center - box * 0.5f;
        var boxMax = center + box * 0.5f;

        // 虚线：WPF 的 StrokeDashArray="6 4" 以描边宽度为单位 → 6×2=12 / 4×2=8
        AddDashedRoundRect(draw, boxMin, boxMax, 18 * s, Col(_theme.DropOverlay, alpha), 2 * s, 12 * s, 8 * s);

        // 内容一列：图标 38 + 间距 8 + 标题 14，整列在框里居中
        const float glyphSize = 38;
        PushSemiboldFont(14 * s);
        const string title = "释放以添加到面板";
        var titleSize = ImGuiApi.CalcTextSize(title);
        ImGuiApi.PopFont();

        var column = glyphSize * s + 8 * s + titleSize.Y;
        var top = center.Y - column * 0.5f;
        DrawIconGlyph(draw, "\uE896", glyphSize * s, new Vector2(center.X, top), Col(_theme.DropOverlay, alpha));

        PushSemiboldFont(14 * s);
        draw.AddText(
            new Vector2(center.X - titleSize.X * 0.5f, top + glyphSize * s + 8 * s),
            Col(_theme.DropOverlay, alpha),
            title);
        ImGuiApi.PopFont();
    }

    /// <summary>
    /// 画一个 Segoe MDL2 图标字符，水平居中于 <paramref name="center"/>.X、顶边对齐 <paramref name="top"/>。
    /// </summary>
    /// <remarks>
    /// 图标字体由引擎并进了字体图集（Cubit.ImGui/ImGuiRenderer.MergeIconFont），
    /// 所以这里直接写字符本身，形状与旧版 XAML 里的 <c>Text="&#xE896;"</c> 逐像素同源，
    /// 不再需要手画矢量近似。
    /// </remarks>
    private void DrawIconGlyph(ImDrawListPtr draw, string glyph, float size, Vector2 topCenter, uint color)
    {
        PushIconFont(size);
        var textSize = ImGuiApi.CalcTextSize(glyph);
        // 字符的行盒比字形本身高，垂直方向按行盒居中（旧版 Button 的内容也是垂直居中）
        draw.AddText(
            new Vector2(topCenter.X - textSize.X * 0.5f, topCenter.Y + (size - textSize.Y) * 0.5f),
            color,
            glyph);
        ImGuiApi.PopFont();
    }

}
