using System.Diagnostics;
using System.Numerics;
using Cubit.ImGui.Rendering;
using Hexa.NET.ImGui;
using PortableDesktop.Models;
using PortableDesktop.Services;
using ImGuiApi = global::Hexa.NET.ImGui.ImGui;

namespace Cubit.Apps.PortableDesktop;

/// <summary>
/// 卡片网格与卡片本身。
///
/// 几何照旧版 <c>ItemCard.xaml</c>：槽位 108×120、卡片 98×110（四周 5）、
/// 图标底板 56（圆角 18）里放 32 的图标、名称 12 号贴底。
/// 动效也照搬：悬停放大到 1.055（160ms）、按下缩到 0.94（70ms）、
/// 松手回弹、入场按序号每 30ms 错峰淡入 + 上浮 10。
/// </summary>
internal sealed partial class PortableDesktopNode
{
    private const float CardWidth = SlotWidth - CardInset * 2;
    private const float CardHeight = SlotHeight - CardInset * 2;

    /// <summary>
    /// 拖动时原位幽灵的阴影强度。旧版是整张卡片降到 0.26 不透明度（连阴影一起淡），
    /// 这里若连阴影都不画，浅色主题下就只剩一个"洞"——留一点阴影才看得出那儿还占着位。
    /// </summary>
    private const float GhostShadow = 0.45f;

    /// <summary>图标底板顶边（旧版：内容区 70 高，56 的底板垂直居中 → 15）。</summary>
    private const float PlateTop = 15;

    /// <summary>名称顶边（旧版：110 - 9 下边距 - 16 行高）。</summary>
    private const float NameTop = 85;

    /// <summary>卡片状态：0 = 常态，1 = 悬停 / 按下。</summary>
    private readonly Dictionary<string, float> _cardHover = new(StringComparer.Ordinal);
    private readonly Dictionary<string, float> _cardPress = new(StringComparer.Ordinal);

    /// <summary>
    /// 按下值的速度。松开时用欠阻尼弹簧把它拉回 0（旧版 ReleaseHover 的 BackEase amplitude 0.8）：
    /// 弹簧会冲过零点变成负值，<c>scale = 1 + 0.055*hover - 0.06*press</c> 于是弹过 1.055 再落定。
    /// 只做线性逼近的话，抬起只是"慢慢长回去"，少了那一下回弹。
    /// </summary>
    private readonly Dictionary<string, float> _cardPressVelocity = new(StringComparer.Ordinal);

    /// <summary>每张卡片连续悬停了多久（秒）。提示框用它延迟出现，不要一碰就弹。</summary>
    private readonly Dictionary<string, float> _cardHoverTime = new(StringComparer.Ordinal);

    /// <summary>启动后的累计时间，入场动画与空状态呼吸都按它算。</summary>
    private float _entranceTime;

    /// <summary>
    /// 本轮列表入场的起点（<see cref="_entranceTime"/> 的快照）。
    ///
    /// 旧版拖入文件后走 <c>ReloadItems()</c>：ObservableCollection 先 Clear 再重填，
    /// ItemsControl 因此把**每一张** ItemCard 都重建一遍，新控件的 Loaded 再次触发
    /// <c>PlayEntrance()</c>——整片按序号错峰淡入 + 上浮一轮，观感就是"所有图标刷新了一次"。
    /// ImGui 没有控件重建这回事，只能把入场起点推到当前时刻来复现同一次动画。
    /// </summary>
    private float _listEntranceStart;

    /// <summary>
    /// 下一次画网格时把入场起点推到现在（并清掉此标志）。
    /// 拖入正好发生在分区视图时网格不可见，旧版要等切回网格、新容器 Loaded 才播——
    /// 这里同样把重播推迟到网格真正开始画的那一帧，而不是在不可见时白白耗尽。
    /// </summary>
    private bool _listEntrancePending;

    /// <summary>点开右键菜单的条目；null 表示菜单没开。</summary>
    private DesktopItem? _menuItem;
    private bool _openCardMenu;
    private Vector2 _menuPosition;

    private DateTime _lastLaunch = DateTime.MinValue;

    /// <summary>解析 .lnk 的真实目标（与旧版共用同一个服务）。</summary>
    private readonly ShortcutParserService _shortcutParser = new();

    /// <summary>
    /// 自检用：启动后把这个路径当成"刚从资源管理器拖进来"处理。
    /// 跨进程 PostMessage(WM_DROPFILES) 在现代 Windows 上无效（HDROP 是进程内的），
    /// 真正的 OS 投递只能手工验收，这里单独把"收到路径之后"的半段做成可自动验证的。
    /// </summary>
    public string? DropTestPath { get; set; }

    /// <summary>
    /// 自检钩子的触发延迟（秒）。默认 0：等首批帧画完就触发。
    /// 探针要在"窗口早已稳定、入场动画早就播完"之后单独观察拖入重播，
    /// 就把这个调大（--drop-delay），避免和启动时的整窗淡入叠在一起。
    /// </summary>
    public float DropTestDelay { get; set; }

    private bool _dropTestDone;

    // ========== 网格 ==========

    private void DrawGrid(float s, Vector2 display, float inset)
    {
        const float padding = 12;
        var available = display.X - padding * 2 * s - 2 * s;
        var slot = SlotWidth * s;
        var columns = Math.Max(1, (int)Math.Floor(available / slot));
        var rows = (int)Math.Ceiling(_filtered.Count / (double)columns);

        var top = inset + 10 * s;
        var height = Math.Max(80 * s, display.Y - top - 12 * s);

        ImGuiApi.SetCursorPos(new Vector2(padding * s, top));
        ImGuiApi.PushStyleVar(ImGuiStyleVar.WindowPadding, Vector2.Zero);
        ImGuiApi.PushStyleVar(ImGuiStyleVar.ItemSpacing, Vector2.Zero);
        // 滚动条也吃主题：默认灰条放在粉色/绿色底上会很突兀
        ImGuiApi.PushStyleColor(ImGuiCol.ScrollbarBg, U32(_theme.ScrollTrack));
        ImGuiApi.PushStyleColor(ImGuiCol.ScrollbarGrab, U32(_theme.ScrollThumb));
        ImGuiApi.PushStyleColor(ImGuiCol.ScrollbarGrabHovered, U32(_theme.Muted));
        ImGuiApi.PushStyleColor(ImGuiCol.ScrollbarGrabActive, U32(_theme.Accent));

        var flags = ImGuiWindowFlags.NoBackground;
        if (ImGuiApi.BeginChild("##grid", new Vector2(available, height), ImGuiChildFlags.None, flags))
        {
            // 整表重建的重播排在画之前：本帧的卡片就该从 0 开始淡入
            if (_listEntrancePending)
            {
                _listEntrancePending = false;
                _listEntranceStart = _entranceTime;
                Console.WriteLine($"[entrance] replay cards={_filtered.Count}");
            }

            // 内容原点必须在 Dummy 前取：Dummy 会移动光标，之后取到的就是内容右下角
            var origin = ImGuiApi.GetCursorScreenPos();
            ImGuiApi.Dummy(new Vector2(columns * slot, Math.Max(rows, 1) * SlotHeight * s));

            if (_filtered.Count == 0)
            {
                // 拖到一半列表被过滤空了（输入关键字）：直接收场，别留个浮层挂在那儿
                if (IsDragging)
                {
                    AbortGridDrag();
                }

                DrawEmptyState(s, origin, new Vector2(available, height));
            }
            else
            {
                // 先更新拖动（算落点、换位、边缘自动滚动）再画：同一帧里幽灵就已经在新格子上
                if (IsDragging)
                {
                    UpdateGridDrag(s, origin, columns);
                }

                for (var index = 0; index < _filtered.Count; index++)
                {
                    var column = index % columns;
                    var row = index / columns;
                    var slotOrigin = origin + new Vector2(column * slot, row * SlotHeight * s);
                    DrawCard(_filtered[index], s, slotOrigin, index);
                    if (index == 0)
                    {
                        MaybeLogCardHit(_filtered[index], slotOrigin, s);
                    }
                }
            }

            // 跟手的浮层最后画，才能在卡片之上
            if (IsDragging)
            {
                DrawDragProxy(s, origin, columns);
            }

            // 松手：在拖就落位（写盘 + 滑入），只是单击就清掉"拖动候选"
            if (ImGuiApi.IsMouseReleased(ImGuiMouseButton.Left))
            {
                if (IsDragging)
                {
                    FinishGridDrag(s, origin, columns);
                }
                else
                {
                    ClearDragArm();
                }
            }
            else if (IsDragging && ImGuiApi.IsKeyPressed(ImGuiKey.Escape))
            {
                AbortGridDrag();
            }

            // 右键菜单必须在本窗口内开、本窗口内画（ImGui 的弹层挂当前窗口的 ID 栈）
            DrawCardContextMenu(s);
        }

        ImGuiApi.EndChild();
        ImGuiApi.PopStyleColor(4);
        ImGuiApi.PopStyleVar(2);
    }

    /// <summary>
    /// 空状态：252×158 的虚线圆角框 + 呼吸的图标与两行说明（旧版 EmptyState）。
    /// 这里不落任何 ImGui 控件，只是画——拖放本身走窗口层的 WM_DROPFILES。
    /// </summary>
    private void DrawEmptyState(float s, Vector2 origin, Vector2 area)
    {
        var width = 252 * s;
        var height = 158 * s;
        var min = origin + new Vector2((area.X - width) * 0.5f, Math.Max(0, (area.Y - height) * 0.5f - 20 * s));
        var max = min + new Vector2(width, height);
        var draw = ImGuiApi.GetWindowDrawList();

        AddDashedRoundRect(draw, min, max, 18 * s, U32(_theme.EmptyBorder), 1.5f * s, 5 * s, 4 * s);

        // 呼吸：0.40 → 1，1.7 秒一个来回（旧版 EmptyStatePulse）
        var pulse = 0.4f + 0.6f * (0.5f + 0.5f * MathF.Sin(_entranceTime * MathF.PI / 1.7f));

        var centerX = (min.X + max.X) * 0.5f;
        var iconTop = min.Y + 34 * s;
        // 旧版空状态图标是 Segoe MDL2 的 E896（34 号），不是文件夹——这里照字符画
        DrawIconGlyph(draw, "\uE896", 34 * s, new Vector2(centerX, iconTop), Col(_theme.EmptyForeground, pulse));

        PushSemiboldFont(13.5f * s);
        var title = _items.Count == 0 ? "把文件或快捷方式拖到这里" : "没有匹配的条目";
        var titleSize = ImGuiApi.CalcTextSize(title);
        draw.AddText(
            new Vector2(centerX - titleSize.X * 0.5f, iconTop + 38 * s),
            Col(_theme.EmptyTitle, pulse),
            title);
        ImGuiApi.PopFont();

        ImGuiApi.PushFont(ImGuiApi.GetFont(), 11.5f * s);
        var subtitle = _items.Count == 0
            ? "支持 .exe / .lnk / 文件夹 · 可切到「分区」"
            : "清空搜索框试试";
        var subtitleSize = ImGuiApi.CalcTextSize(subtitle);
        draw.AddText(
            new Vector2(centerX - subtitleSize.X * 0.5f, iconTop + 38 * s + titleSize.Y + 6 * s),
            Col(_theme.EmptyForeground, pulse),
            subtitle);
        ImGuiApi.PopFont();
    }

    // ========== 卡片 ==========

    /// <summary>
    /// 画一张卡片。<paramref name="slotOrigin"/> 是 108×120 槽位的左上角，
    /// 卡片本体在槽位内缩进 5（旧版 ItemCard 的 Margin）——网格与分区共用同一套几何。
    /// </summary>
    private void DrawCard(DesktopItem item, float s, Vector2 slotOrigin, int order = 0, Zone? zone = null)
    {
        var hover = _cardHover.TryGetValue(item.Id, out var savedHover) ? savedHover : 0f;
        var press = _cardPress.TryGetValue(item.Id, out var savedPress) ? savedPress : 0f;

        // 入场：前 14 张按 30ms 错峰，淡入 240ms、上浮 10（旧版 PlayEntrance）
        // 用"距本轮起点多久"而不是开机多久：拖入文件后旧版整表重建，会重播一轮。
        var sinceRound = _entranceTime - _listEntranceStart;
        var delay = Math.Min(order, 14) * 0.03f;
        var entrance = Math.Clamp((sinceRound - delay) / 0.24f, 0f, 1f);
        var eased = 1f - MathF.Pow(1f - entrance, 3f);
        var rise = (1f - eased) * 10 * s;

        var size = new Vector2(CardWidth, CardHeight) * s;

        // 换位让路 / 落点滑入：偏移参与几何，动画结束后自动归零
        SampleGlide(item.Id, out var glide, out var glideScale);
        var anchor = slotOrigin + new Vector2(CardInset, CardInset) * s + new Vector2(0, rise) + glide * s;
        var center = anchor + size * 0.5f;

        // 正在被拖的那一枚：原位留一枚 0.26 不透明的幽灵（旧版 SetGhost），它停在哪格就是哪格
        if (IsDragGhost(item) || IsZoneDragGhost(item))
        {
            DrawCardVisual(item, s, center, 1f, 0.26f, 0f, GhostShadow);
            _cardHover[item.Id] = 0f;
            _cardPress[item.Id] = 0f;
            _cardPressVelocity[item.Id] = 0f;
            MaybeLogCardHit(item, slotOrigin, s);
            return;
        }

        var scale = (1f + 0.055f * hover - 0.06f * press) * glideScale;
        var half = size * 0.5f * scale;
        var min = center - half;
        var max = center + half;

        // 命中区按缩放后的矩形算：悬停放大时边缘也能点到，和 WPF 的 RenderTransform 一致
        ImGuiApi.SetCursorScreenPos(min);
        ImGuiApi.InvisibleButton("##card-" + item.Id, size * scale);
        var itemHovered = ImGuiApi.IsItemHovered();
        // IsItemClicked 的语义是「在悬停项上按下」，不是「点完」——用它会在按下的那一帧就启动，
        // 于是"拖一张卡片"会顺手把程序拉起来。真正的单击 = 这一帧刚失去 active 且仍在项上（松手）。
        var clicked = ImGuiApi.IsItemDeactivated() && itemHovered;
        var rightClicked = ImGuiApi.IsItemClicked(ImGuiMouseButton.Right);
        var active = ImGuiApi.IsItemActive();

        // 目标值：悬停 160ms 渐入 / 220ms 渐出；按下 70ms 回缩
        var hoverTarget = itemHovered ? 1f : 0f;
        var hoverSpeed = itemHovered ? 1f / 0.16f : 1f / 0.22f;
        hover = MoveTowards(hover, hoverTarget, hoverSpeed * _deltaSeconds);
        _cardHover[item.Id] = hover;

        var hoverTime = itemHovered ? (_cardHoverTime.TryGetValue(item.Id, out var elapsed) ? elapsed : 0f) + _deltaSeconds : 0f;
        _cardHoverTime[item.Id] = hoverTime;

        // 按下：70ms 直压到位（旧版 Press 是无缓动的 DoubleAnimation，本来就不过冲）
        // 松开：ω=26、ζ=0.42 的弹簧，约 25% 过冲 → 卡片弹过悬停尺寸再收回
        var pressTarget = active && itemHovered ? 1f : 0f;
        var pressVelocity = _cardPressVelocity.TryGetValue(item.Id, out var savedVelocity) ? savedVelocity : 0f;
        if (pressTarget > 0f)
        {
            press = MoveTowards(press, 1f, (1f / 0.07f) * _deltaSeconds);
            pressVelocity = 0f;
        }
        else if (press != 0f || pressVelocity != 0f)
        {
            const float stiffness = 676f;   // ω ≈ 26 rad/s
            const float damping = 21.8f;    // 2ζω，ζ ≈ 0.42
            pressVelocity += ((0f - press) * stiffness - pressVelocity * damping) * _deltaSeconds;
            press += pressVelocity * _deltaSeconds;

            if (MathF.Abs(press) < 0.0015f && MathF.Abs(pressVelocity) < 0.02f)
            {
                press = 0f;
                pressVelocity = 0f;
            }
        }

        _cardPress[item.Id] = press;
        _cardPressVelocity[item.Id] = pressVelocity;

        // 按住拖过 4 DIP 才算拖动；返回 true 说明这一帧刚进入拖动，立刻换成幽灵画法，
        // 否则实心卡片会和跟手的浮层叠成两层。
        // 两个视图各有一套落点规则：网格是「互换槽位」，分区是「落到最近的格、原占位的让开」。
        if (active && !_zoneEditing)
        {
            if (_zoneMode)
            {
                if (zone is not null && ArmZoneDrag(item, zone, anchor, s))
                {
                    DrawCardVisual(item, s, center, 1f, 0.26f, 0f, GhostShadow);
                    return;
                }
            }
            else if (ArmGridDrag(item, order, s, anchor))
            {
                DrawCardVisual(item, s, center, 1f, 0.26f, 0f, GhostShadow);
                return;
            }
        }

        DrawCardVisual(item, s, center, scale, eased, hover, 0.55f + 0.45f * hover);

        // 悬停 0.45 秒后才弹路径提示（旧版 ToolTip 的默认延迟），并且套上主题样式
        if (hoverTime > 0.45f && !_zoneEditing && !IsDragging && !IsZoneDragging
            && !string.IsNullOrWhiteSpace(item.TargetPath))
        {
            ShowTooltip(item.TargetPath, s);
        }

        if (rightClicked && !IsDragging && !IsZoneDragging)
        {
            _menuItem = item;
            _openCardMenu = true;
            _menuPosition = ImGuiApi.GetIO().MousePos;
            Console.WriteLine($"[card] id={item.Id} name={item.Name} action=menu");
        }

        // 拖动期间与刚拖动过的这一帧都不算单击
        if (clicked && !_zoneEditing && !IsDragging && !IsZoneDragging)
        {
            Launch(item);
        }
    }

    /// <summary>
    /// 卡片本体（阴影 + 底板 + 图标 + 名称）。几何以 <paramref name="center"/> 为锚点、
    /// <paramref name="scale"/> 为倍数，<paramref name="alpha"/> 用来画拖动的幽灵。
    /// 悬停态由调用方算好传进来——同一套画法要被"网格卡片"和"跟手浮层"共用。
    /// </summary>
    private void DrawCardVisual(DesktopItem item, float s, Vector2 center, float scale, float alpha, float hover, float shadowStrength)
    {
        var draw = ImGuiApi.GetWindowDrawList();
        var half = new Vector2(CardWidth, CardHeight) * 0.5f * s * scale;
        var min = center - half;
        var max = center + half;
        var rounding = 16 * s;

        // 阴影：旧版 DropShadowEffect（常态 blur 11 / 12%，悬停 blur 20 / 26%）。
        // ImGui 没有模糊，用几层偏移的半透明圆角矩形堆出柔边。
        if (shadowStrength > 0.01f)
        {
            DrawCardShadow(draw, min, max, rounding, shadowStrength, s);
        }

        var body = Lerp(_theme.Card, _theme.CardHover, hover);
        var border = Lerp(_theme.CardBorder, _theme.CardHoverBorder, hover);
        draw.AddRectFilled(min, max, Col(body, alpha), rounding);
        draw.AddRect(min, max, Col(border, alpha), rounding, ImDrawFlags.RoundCornersAll, 1 * s);

        // 图标底板 56；悬停时换成 IconContainerHotBrush
        var plateSize = PlateSize * s * scale;
        var plateMin = new Vector2(center.X - plateSize * 0.5f, min.Y + PlateTop * s * scale);
        var plateMax = plateMin + new Vector2(plateSize, plateSize);
        draw.AddRectFilled(plateMin, plateMax, Col(Lerp(_theme.Plate, _theme.PlateHover, hover), alpha), 18 * s * scale);
        draw.AddRect(
            plateMin, plateMax,
            Col(_theme.PlateBorder, alpha),
            18 * s * scale,
            ImDrawFlags.RoundCornersAll,
            1 * s);

        var iconPath = string.IsNullOrWhiteSpace(item.IconPath) ? item.TargetPath : item.IconPath;
        var handle = _icons.Get(iconPath, item.IconIndex);
        var iconSize = 32 * s * scale * (1f + 0.08f * hover);
        if (handle is { } texture)
        {
            var iconMin = new Vector2(center.X - iconSize * 0.5f, plateMin.Y + (plateSize - iconSize) * 0.5f);
            // 带 tint 的重载：幽灵态要整张卡片一起淡，图标不能还是全不透明
            draw.AddImage(
                ImGuiRenderer.CreateExternalTextureRef(texture.TextureId),
                iconMin, iconMin + new Vector2(iconSize, iconSize),
                Col(new Vector4(1f, 1f, 1f, 1f), alpha));
        }
        else
        {
            var stub = 16 * s * scale;
            var stubMin = new Vector2(center.X - stub * 0.5f, plateMin.Y + (plateSize - stub) * 0.5f);
            draw.AddRectFilled(stubMin, stubMin + new Vector2(stub, stub), Col(_theme.PlateBorder, alpha), 4 * s);
        }

        // 名称：12 号、最宽 84、居中、单行截断
        ImGuiApi.PushFont(ImGuiApi.GetFont(), 12 * s * scale);
        var label = Ellipsize(item.Name, 84 * s * scale);
        var labelSize = ImGuiApi.CalcTextSize(label);
        var labelY = min.Y + NameTop * s * scale;
        draw.AddText(
            new Vector2(center.X - labelSize.X * 0.5f, labelY),
            Col(_theme.Foreground, alpha),
            label);
        ImGuiApi.PopFont();
    }

    /// <summary>卡片阴影：四层圆角矩形，越往外越淡、越往下偏移。</summary>
    private void DrawCardShadow(ImDrawListPtr draw, Vector2 min, Vector2 max, float rounding, float strength, float s)
    {
        var shadow = new Vector4(0f, 0f, 0f, 1f);
        for (var layer = 6; layer >= 1; layer--)
        {
            var grow = layer * 1.5f * s * strength;
            var drop = layer * 0.9f * s * strength;
            draw.AddRectFilled(
                new Vector2(min.X - grow, min.Y - grow + drop),
                new Vector2(max.X + grow, max.Y + grow + drop),
                Col(shadow, 0.038f * strength),
                rounding + grow);
        }
    }

    /// <summary>第一张卡片的中心坐标落一次日志，探针点它验证"启动"通路。</summary>
    private void MaybeLogCardHit(DesktopItem item, Vector2 slotOrigin, float s)
    {
        if (_loggedCardHit || _frames <= 30)
        {
            return;
        }

        _loggedCardHit = true;
        var center = slotOrigin + new Vector2(SlotWidth, SlotHeight) * 0.5f * s;
        Console.WriteLine($"[hit-card] id={item.Id} name={item.Name} center={center.X:0},{center.Y:0}");
    }

    // ========== 右键菜单 ==========

    /// <summary>
    /// 弹层的外阴影（旧版 ContextMenu 是 blur 18 / depth 4 / 20%，主题下拉是 blur 16 / depth 3 / 20%）。
    /// </summary>
    /// <remarks>
    /// ImGui 的 popup 画在同一个渲染目标里，没有"窗口外"可以投阴影，所以用几层外扩的
    /// 半透明圆角描边堆出柔边——外圈淡、内圈浓，往下偏一点模拟 ShadowDepth。
    /// 画到前景列表：popup 自己的绘制列表被裁在窗口内，而且它的背景已经先画好了，
    /// 只有前景列表能在外面补这一圈。
    /// </remarks>
    private void DrawPopupShadow(ImDrawListPtr draw, Vector2 min, Vector2 max, float rounding, float blur, float depth, float opacity, float s)
    {
        const int layers = 6;
        var step = blur * s / layers;
        for (var layer = layers; layer >= 1; layer--)
        {
            var spread = step * layer;
            var alpha = opacity * (1f - (layer - 0.5f) / layers) * 0.55f;
            var offset = new Vector2(0f, depth * s * 0.5f * (layer / (float)layers));
            draw.AddRect(
                min - new Vector2(spread, spread) + offset,
                max + new Vector2(spread, spread) + offset,
                Col(new Vector4(0f, 0f, 0f, 1f), alpha),
                rounding + spread,
                ImDrawFlags.RoundCornersAll,
                step * 1.9f);
        }
    }

    private void DrawCardContextMenu(float s)
    {
        if (_openCardMenu)
        {
            _openCardMenu = false;
            ImGuiApi.SetNextWindowPos(_menuPosition);
            ImGuiApi.OpenPopup("##card-menu");
        }

        ImGuiApi.PushStyleColor(ImGuiCol.PopupBg, U32(_theme.Card));
        ImGuiApi.PushStyleColor(ImGuiCol.Text, U32(_theme.Foreground));
        ImGuiApi.PushStyleColor(ImGuiCol.Header, U32(_theme.AccentSoft));
        ImGuiApi.PushStyleColor(ImGuiCol.HeaderHovered, U32(_theme.AccentSoft));
        ImGuiApi.PushStyleColor(ImGuiCol.HeaderActive, U32(_theme.AccentSoft));
        ImGuiApi.PushStyleColor(ImGuiCol.Border, U32(_theme.CardBorder));
        // 弹层用的是 PopupRounding / PopupBorderSize，不是 Window 那两个——
        // 推错了的表现是「圆角没生效、外面一圈黑边」
        ImGuiApi.PushStyleVar(ImGuiStyleVar.PopupRounding, 10 * s);
        ImGuiApi.PushStyleVar(ImGuiStyleVar.PopupBorderSize, 1 * s);
        ImGuiApi.PushStyleVar(ImGuiStyleVar.WindowPadding, new Vector2(4 * s, 4 * s));
        ImGuiApi.PushStyleVar(ImGuiStyleVar.ItemSpacing, new Vector2(0, 2 * s));

        if (ImGuiApi.BeginPopup("##card-menu"))
        {
            // 阴影要在内容之前、用前景列表画：它落在弹层矩形之外，不会盖住文字
            var popupMin = ImGuiApi.GetWindowPos();
            var popupMax = popupMin + ImGuiApi.GetWindowSize();
            DrawPopupShadow(ImGuiApi.GetForegroundDrawList(), popupMin, popupMax, 10 * s, 18, 4, 0.20f, s);

            // 菜单几何照 Shared.xaml 的 MenuItem 模板：图标列 20、内边距 9,6、外边距 4,1、
            // 圆角 7、字号 12；宽度按最宽的一项自动算（WPF 也是自动宽）
            ImGuiApi.PushFont(ImGuiApi.GetFont(), 12 * s);
            var rowWidth = 29 * s + MathF.Max(
                ImGuiApi.CalcTextSize("打开所在文件夹").X,
                MathF.Max(ImGuiApi.CalcTextSize("打开").X, ImGuiApi.CalcTextSize("从面板移除").X)) + 9 * s;
            ImGuiApi.PopFont();

            if (DrawMenuRow("\uE8E5", "打开", s, rowWidth, danger: false))
            {
                if (_menuItem is { } item)
                {
                    Launch(item);
                }
            }

            if (DrawMenuRow("\uE838", "打开所在文件夹", s, rowWidth, danger: false))
            {
                if (_menuItem is { } item)
                {
                    Reveal(item);
                }
            }

            ImGuiApi.Separator();
            if (DrawMenuRow("\uE74D", "从面板移除", s, rowWidth, danger: true))
            {
                if (_menuItem is { } item)
                {
                    RemoveFromPanel(item);
                }
            }

            ImGuiApi.EndPopup();
        }

        ImGuiApi.PopStyleVar(4);
        ImGuiApi.PopStyleColor(6);
    }

    /// <summary>
    /// 右键菜单的一行：左列图标（Segoe MDL2 字符）+ 右侧文字，整行悬停高亮。
    /// </summary>
    /// <remarks>
    /// 不用 <c>Selectable("打开")</c> 直接带文字，是因为 WPF 的模板是「20 宽的图标列 + 文字」，
    /// 而 Selectable 只会把文字贴在内边距上。这里让它铺满整行只管命中，
    /// 高亮、图标、文字都自己画——高亮才能是 7 圆角（Selectable 画的是直角）。
    /// </remarks>
    private bool DrawMenuRow(string icon, string label, float s, float width, bool danger)
    {
        var height = 28 * s;
        var transparent = U32(new Vector4(0f, 0f, 0f, 0f));
        ImGuiApi.PushStyleColor(ImGuiCol.Header, transparent);
        ImGuiApi.PushStyleColor(ImGuiCol.HeaderHovered, transparent);
        ImGuiApi.PushStyleColor(ImGuiCol.HeaderActive, transparent);
        ImGuiApi.PushFont(ImGuiApi.GetFont(), 12 * s);

        var clicked = ImGuiApi.Selectable(
            "##menu-" + label, false, ImGuiSelectableFlags.None, new Vector2(width, height));
        var min = ImGuiApi.GetItemRectMin();
        var hovered = ImGuiApi.IsItemHovered();
        var draw = ImGuiApi.GetWindowDrawList();
        var max = new Vector2(min.X + width, min.Y + height);

        if (hovered)
        {
            draw.AddRectFilled(min, max, U32(_theme.AccentSoft), 7 * s);
        }

        var color = danger ? U32(CloseRed) : U32(_theme.Foreground);
        // 图标走 44px 的图标字体（缩到 12 号仍然清晰），文字仍用中文字体
        PushIconFont(12 * s);
        var glyphSize = ImGuiApi.CalcTextSize(icon);
        draw.AddText(
            new Vector2(min.X + 9 * s + (20 * s - glyphSize.X) * 0.5f, min.Y + (height - glyphSize.Y) * 0.5f),
            color,
            icon);
        ImGuiApi.PopFont();

        var textSize = ImGuiApi.CalcTextSize(label);
        draw.AddText(
            new Vector2(min.X + 29 * s, min.Y + (height - textSize.Y) * 0.5f),
            color,
            label);

        ImGuiApi.PopFont();
        ImGuiApi.PopStyleColor(3);
        return clicked;
    }

    private void Reveal(DesktopItem item)
    {
        if (string.IsNullOrWhiteSpace(item.TargetPath))
        {
            _status = "该条目没有目标路径";
            return;
        }

        try
        {
            Process.Start(new ProcessStartInfo("explorer.exe", $"/select,\"{item.TargetPath}\"") { UseShellExecute = true });
            _status = $"已定位 {item.Name}";
            Console.WriteLine($"[card] reveal {item.TargetPath}");
        }
        catch (Exception exception) when (exception is InvalidOperationException or System.ComponentModel.Win32Exception)
        {
            _status = $"定位失败：{exception.Message}";
        }
    }

    /// <summary>
    /// 从面板移除：删 items.json 里的这一条，分区里也一起摘掉。
    /// 写之前备份一份 items.json（每次运行只备一次），避免手滑之后无法回退。
    /// </summary>
    private void RemoveFromPanel(DesktopItem item)
    {
        if (!_items.Remove(item))
        {
            return;
        }

        _filtered.Remove(item);
        _cardHover.Remove(item.Id);
        _cardPress.Remove(item.Id);
        _cardPressVelocity.Remove(item.Id);
        _cardHoverTime.Remove(item.Id);

        if (_zoneMode)
        {
            foreach (var list in _zoneItems.Values)
            {
                list.RemoveAll(candidate => string.Equals(candidate.Id, item.Id, StringComparison.Ordinal));
            }

            _zoneBuilt = false;
            SaveZones("remove-item");
        }

        SaveItems("remove-item");
        _status = $"已移除 {item.Name}";
        Console.WriteLine($"[card] id={item.Id} name={item.Name} action=remove items={_items.Count}");
    }

    // ========== 拖入文件 ==========

    /// <summary>
    /// 从资源管理器拖进来的文件/快捷方式（GLFW 的 drop 回调，见 Program）。
    /// 与旧版 TryAdd 同口径：.lnk 解析出真实目标，其余直接取文件名；目标已存在就跳过。
    /// </summary>
    private void RunDropTestIfNeeded()
    {
        if (_dropTestDone || string.IsNullOrEmpty(DropTestPath) || _frames < 40
            || _entranceTime < DropTestDelay)
        {
            return;
        }

        _dropTestDone = true;
        Console.WriteLine($"[drop-test] trigger path={DropTestPath}");
        HandleFilesDropped([DropTestPath]);
    }

    public void HandleFilesDropped(IReadOnlyList<string> paths)
    {
        var added = 0;
        foreach (var path in paths)
        {
            if (TryAddPath(path) is null)
            {
                continue;
            }

            added++;
        }

        if (added == 0)
        {
            _status = "这些文件已经在面板里了";
            Console.WriteLine($"[drop] added=0 total={paths.Count}");
            return;
        }

        RefreshFilter();
        SaveItems("drop");

        // 旧版这里还要 ReloadItems()：清空重填，所有 ItemCard 重建、整片再淡入一轮。
        // 网格才是那张表的宿主；分区视图下先记着，等切回网格再播。
        _listEntrancePending = true;

        if (_zoneMode)
        {
            // 新条目没有归属，重建分组会把它们放进第一个分区（与旧版 Reload 同口径）
            _zoneBuilt = false;
            BuildZoneGroups();
            _zoneBuilt = true;
        }

        _status = $"已添加 {added} 个";
        Console.WriteLine($"[drop] added={added} total={paths.Count} items={_items.Count}");
    }

    private DesktopItem? TryAddPath(string path)
    {
        if (string.IsNullOrWhiteSpace(path))
        {
            return null;
        }

        if (_items.Any(item => string.Equals(item.TargetPath, path, StringComparison.OrdinalIgnoreCase)))
        {
            return null;
        }

        DesktopItem? created;
        if (path.EndsWith(".lnk", StringComparison.OrdinalIgnoreCase))
        {
            created = _shortcutParser.Parse(path);
            if (created is null)
            {
                Console.WriteLine($"[drop] parse-failed {path}");
                return null;
            }
        }
        else
        {
            created = new DesktopItem
            {
                Name = Path.GetFileNameWithoutExtension(path),
                TargetPath = path,
                IconPath = path,
            };
        }

        _items.Add(created);
        return created;
    }

    /// <summary>上一次打印过提示框尺寸的文本，避免悬停期间每帧刷日志。</summary>
    private string? _lastTooltipText;

    /// <summary>主题化的提示框：卡片底色 + 细边 + 小字号，默认的深灰工具提示在这套配色里很突兀。</summary>
    /// <summary>
    /// 路径提示。旧版的 ToolTip 是**固定深色**（Shared.xaml：背景 #F21E1F2E、前景 #F5FFFFFF、
    /// 圆角 8、Padding 10,6、字号 11、最宽 320），五套主题共用一套，不跟配色走——
    /// 之前这里用了主题色，浅色主题下提示框和卡片糊在一起，反而不像。
    /// </summary>
    private void ShowTooltip(string text, float s)
    {
        ImGuiApi.PushStyleColor(ImGuiCol.PopupBg, U32(new Vector4(0x1E / 255f, 0x1F / 255f, 0x2E / 255f, 0.95f)));
        ImGuiApi.PushStyleColor(ImGuiCol.Text, U32(new Vector4(1f, 1f, 1f, 0.96f)));
        ImGuiApi.PushStyleVar(ImGuiStyleVar.WindowPadding, new Vector2(10 * s, 6 * s));
        ImGuiApi.PushStyleVar(ImGuiStyleVar.PopupRounding, 8 * s);
        ImGuiApi.PushStyleVar(ImGuiStyleVar.PopupBorderSize, 0f);
        ImGuiApi.PushFont(ImGuiApi.GetFont(), 11 * s);

        // 旧版 ToolTip 的 MaxWidth = 320（Shared.xaml）。SetTooltip 没有折行，
        // 长路径会一直往右长；这里换成 BeginTooltip + 折行位置，宽度封在 320 以内
        // （320 含左右各 10 的内边距，所以折行位置是 300）。短路径与旧版逐像素一致。
        //
        // 下面这行是给探针的：像素差分换字体后会把网格里的轻微重绘也算进来，
        // 量不出提示框边界，所以由界面自己报"折行后的文本尺寸 + 内边距"。
        if (!string.Equals(text, _lastTooltipText, StringComparison.Ordinal))
        {
            _lastTooltipText = text;
            var wrapped = ImGuiApi.CalcTextSize(text, false, 300 * s);
            Console.WriteLine(
                $"[tooltip] w={wrapped.X + 20 * s:0} h={wrapped.Y:0} text={text}");
        }

        ImGuiApi.BeginTooltip();
        ImGuiApi.PushTextWrapPos(300 * s);
        ImGuiApi.TextUnformatted(text);
        ImGuiApi.PopTextWrapPos();
        ImGuiApi.EndTooltip();

        ImGuiApi.PopFont();
        ImGuiApi.PopStyleVar(3);
        ImGuiApi.PopStyleColor(2);
    }

    private static float MoveTowards(float current, float target, float step) =>
        Math.Abs(target - current) <= step ? target : current + Math.Sign(target - current) * step;

    private static Vector4 Lerp(Vector4 from, Vector4 to, float t) => new(
        from.X + (to.X - from.X) * t,
        from.Y + (to.Y - from.Y) * t,
        from.Z + (to.Z - from.Z) * t,
        from.W + (to.W - from.W) * t);

    /// <summary>给颜色乘一个不透明度（保留 RGB，由固定管线做 src-alpha 混合）。</summary>
    private uint Col(Vector4 color, float alpha) =>
        U32(new Vector4(color.X, color.Y, color.Z, color.W * alpha));

    // ========== 虚线圆角框 ==========

    /// <summary>沿圆角矩形轮廓按「实线段 / 空隙」走一圈（旧版空状态的 StrokeDashArray="5 4"）。</summary>
    private static void AddDashedRoundRect(
        ImDrawListPtr draw, Vector2 min, Vector2 max, float radius,
        uint color, float thickness, float dash, float gap)
    {
        var points = new List<Vector2>(48);
        const int cornerSteps = 5;
        radius = Math.Min(radius, Math.Min(max.X - min.X, max.Y - min.Y) * 0.5f);

        // 顺时针：上边 → 右上角 → 右边 → 右下角 → 下边 → 左下角 → 左边 → 左上角
        void Corner(Vector2 center, float startAngle)
        {
            for (var index = 0; index <= cornerSteps; index++)
            {
                var angle = startAngle + index * (MathF.PI * 0.5f / cornerSteps);
                points.Add(center + new Vector2(MathF.Cos(angle), MathF.Sin(angle)) * radius);
            }
        }

        points.Add(new Vector2(min.X + radius, min.Y));
        points.Add(new Vector2(max.X - radius, min.Y));
        Corner(new Vector2(max.X - radius, min.Y + radius), -MathF.PI * 0.5f);
        points.Add(new Vector2(max.X, max.Y - radius));
        Corner(new Vector2(max.X - radius, max.Y - radius), 0);
        points.Add(new Vector2(min.X + radius, max.Y));
        Corner(new Vector2(min.X + radius, max.Y - radius), MathF.PI * 0.5f);
        points.Add(new Vector2(min.X, min.Y + radius));
        Corner(new Vector2(min.X + radius, min.Y + radius), MathF.PI);
        points.Add(new Vector2(min.X + radius, min.Y));

        var penDown = true;
        var remaining = dash;
        for (var index = 0; index < points.Count - 1; index++)
        {
            var from = points[index];
            var to = points[index + 1];
            var length = Vector2.Distance(from, to);
            var travelled = 0f;
            while (travelled < length)
            {
                var step = Math.Min(remaining, length - travelled);
                var start = Vector2.Lerp(from, to, travelled / length);
                var end = Vector2.Lerp(from, to, (travelled + step) / length);
                if (penDown)
                {
                    draw.AddLine(start, end, color, thickness);
                }

                travelled += step;
                remaining -= step;
                if (remaining <= 0.01f)
                {
                    penDown = !penDown;
                    remaining = penDown ? dash : gap;
                }
            }
        }
    }
}
