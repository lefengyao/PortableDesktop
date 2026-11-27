using System.Numerics;
using Hexa.NET.ImGui;
using ImGuiApi = global::Hexa.NET.ImGui.ImGui;

namespace Cubit.Apps.PortableDesktop;

/// <summary>
/// 窗口外壳：标题栏与视图工具条。
///
/// 尺寸与结构照旧版 <c>MainWindow.xaml</c>：
/// 标题栏 48（左：Logo 24 + 标题 13 + 计数徽章；右：主题下拉 92 + 三个 32×32 窗口按钮），
/// 分隔线两侧留 14；工具条 34（左：24 高的「图标 / 分区」分段控件，中间一行说明，
/// 右侧 26 高的文字按钮）。旧版没有搜索框，这一版把它收进工具条右侧，
/// 免得占掉一整行、把标题栏和工具条的比例顶变形。
/// </summary>
internal sealed partial class PortableDesktopNode
{
    /// <summary>标题栏高度（旧版 WindowBorder 顶部那条 48）。</summary>
    private const float TitleBarHeight = 48;

    /// <summary>视图工具条高度（旧版 Grid Height=34，上下各 2 的外边距）。</summary>
    private const float ToolbarHeight = 34;

    /// <summary>内容区起点：标题栏 + 工具条 + 外边距。</summary>
    private const float ContentTop = TitleBarHeight + 2 + ToolbarHeight + 2;

    private const float SegmentHeight = 24;
    private const float ToolbarRowHeight = 26;

    /// <summary>分区视图是否处于「编辑布局」。旧版默认锁住，点「编辑」才允许拖分区。</summary>
    private bool _zoneEditing;

    /// <summary>主题按钮的矩形，弹层要贴着它展开。</summary>
    private (Vector2 Min, Vector2 Size) _themeRect;

    /// <summary>标题栏三个窗口按钮的中心（[hit] 日志用，探针按它点最小化/最大化/关闭）。</summary>
    private Vector2 _minButtonCenter;
    private Vector2 _maxButtonCenter;
    private Vector2 _closeButtonCenter;

    /// <summary>状态文案的年龄；超过 2.4 秒就退回默认说明（旧版 ShowTransientHint 的口径）。</summary>
    private float _statusAge = 99f;
    private string _lastStatus = string.Empty;

    /// <summary>默认说明文字：随视图与编辑态切换（旧版 RefreshModeHint）。</summary>
    private string DefaultHint => _zoneMode
        ? (_zoneEditing ? "拖标题移动 · 拖右下角缩放" : "点图标启动 · 右键管理")
        : "点图标启动 · 拖入文件添加快捷方式";

    // ========== 标题栏 ==========

    private void DrawTitleBar(float s, Vector2 display)
    {
        var draw = ImGuiApi.GetWindowDrawList();
        var frame = _frame!;
        var inset = _translucent ? PanelInset * s : 0f;
        var height = TitleBarHeight * s;
        var maximized = frame.IsMaximized;
        var rounding = maximized ? 0f : PanelRounding * s;

        // 亚克力模式不再单独铺一层：面板底色已经是半透的，再叠一层会把两层 alpha 合成到近不透明
        if (!_acrylic)
        {
            if (_translucent)
            {
                draw.AddRectFilled(
                    new Vector2(inset, inset), new Vector2(display.X - inset, height),
                    U32(_theme.TitleBar),
                    rounding,
                    ImDrawFlags.RoundCornersTopLeft | ImDrawFlags.RoundCornersTopRight);
            }
            else
            {
                draw.AddRectFilled(Vector2.Zero, new Vector2(display.X, height), U32(_theme.TitleBar));
            }
        }

        // 分隔线：两侧各留 14，与旧版 Rectangle Margin="14,0" 一致
        draw.AddLine(
            new Vector2(14 * s + inset, height - 1 * s),
            new Vector2(display.X - 14 * s - inset, height - 1 * s),
            U32(_theme.Separator),
            1 * s);

        DrawLogo(new Vector2(14 * s + inset, (height - 24 * s) * 0.5f), s);

        // 旧版：13 号 SemiBold（MainWindow.xaml 标题 TextBlock）
        PushSemiboldFont(13 * s);
        var titleSize = ImGuiApi.CalcTextSize("便携桌面");
        var titleX = 14 * s + 24 * s + 9 * s + inset;
        draw.AddText(
            new Vector2(titleX, (height - titleSize.Y) * 0.5f),
            U32(_theme.Foreground),
            "便携桌面");
        ImGuiApi.PopFont();

        DrawCountChip(new Vector2(titleX + titleSize.X + 9 * s, 0), height, s);

        // 右侧：主题下拉 + 三个窗口按钮（旧版从右到左：关闭、最大化、最小化，最左是下拉）
        var button = 32 * s;
        var buttonY = (height - button) * 0.5f;
        var closeMin = new Vector2(display.X - 8 * s - button - inset, buttonY);
        var maxMin = new Vector2(closeMin.X - button, buttonY);
        var minMin = new Vector2(maxMin.X - button, buttonY);
        _minButtonCenter = minMin + new Vector2(button, button) * 0.5f;
        _maxButtonCenter = maxMin + new Vector2(button, button) * 0.5f;
        _closeButtonCenter = closeMin + new Vector2(button, button) * 0.5f;

        var comboWidth = 92 * s;
        var comboHeight = 32 * s;
        _themeRect = (
            new Vector2(minMin.X - 8 * s - comboWidth, (height - comboHeight) * 0.5f),
            new Vector2(comboWidth, comboHeight));

        DrawThemeCombo(_themeRect.Min, _themeRect.Size, s);

        if (TitleBarButton("##btn-min", minMin, new Vector2(button, button), TitleGlyph.Minimize, s, false))
        {
            frame.Minimize();
        }

        var glyph = frame.IsMaximized ? TitleGlyph.Restore : TitleGlyph.Maximize;
        if (TitleBarButton("##btn-max", maxMin, new Vector2(button, button), glyph, s, false))
        {
            frame.ToggleMaximize();
        }

        if (TitleBarButton("##btn-close", closeMin, new Vector2(button, button), TitleGlyph.Close, s, true))
        {
            frame.Close();
        }

        DrawThemePopup(s);
    }

    /// <summary>Logo：强调色圆角方块里四个小白点，右下那颗更淡（旧版 24×24 的 2×2 标记）。</summary>
    private void DrawLogo(Vector2 min, float s)
    {
        var draw = ImGuiApi.GetWindowDrawList();
        var size = 24 * s;
        draw.AddRectFilled(min, min + new Vector2(size, size), U32(_theme.Accent), 8 * s);

        var dot = 5 * s;
        var gap = 2 * s;
        var grid = dot * 2 + gap;
        var origin = min + new Vector2((size - grid) * 0.5f, (size - grid) * 0.5f);
        var alphas = new[] { 1f, 0.72f, 0.72f, 0.48f };
        for (var index = 0; index < 4; index++)
        {
            var x = origin.X + (index % 2) * (dot + gap);
            var y = origin.Y + (index / 2) * (dot + gap);
            draw.AddRectFilled(
                new Vector2(x, y),
                new Vector2(x + dot, y + dot),
                Col(Vector4.One, alphas[index]),
                1.6f * s);
        }
    }

    /// <summary>标题右侧的计数徽章：AccentSoft 底 + Accent 字，分区视图多带一个「N 区」。</summary>
    private void DrawCountChip(Vector2 anchor, float height, float s)
    {
        var text = _zoneMode ? $"{_items.Count} 项 · {_zones.Count} 区" : $"{_items.Count} 项";
        ImGuiApi.PushFont(ImGuiApi.GetFont(), 10.5f * s);
        var textSize = ImGuiApi.CalcTextSize(text);
        var chipHeight = 18 * s;
        var chipWidth = textSize.X + 14 * s;
        var min = new Vector2(anchor.X, (height - chipHeight) * 0.5f);
        var max = min + new Vector2(chipWidth, chipHeight);

        var draw = ImGuiApi.GetWindowDrawList();
        draw.AddRectFilled(min, max, U32(_theme.AccentSoft), 7 * s);
        draw.AddText(
            new Vector2(min.X + 7 * s, min.Y + (chipHeight - textSize.Y) * 0.5f),
            U32(_theme.Accent),
            text);
        ImGuiApi.PopFont();
    }

    /// <summary>主题下拉：92×32 的圆角块，右端一个下箭头；点击展开弹层（旧版是 ComboBox）。</summary>
    private void DrawThemeCombo(Vector2 min, Vector2 size, float s)
    {
        ImGuiApi.SetCursorScreenPos(min);
        ImGuiApi.InvisibleButton("##theme", size);
        var hovered = ImGuiApi.IsItemHovered();
        var clicked = ImGuiApi.IsItemClicked(ImGuiMouseButton.Left);
        if (hovered)
        {
            ImGuiApi.SetMouseCursor(ImGuiMouseCursor.Hand);
            ShowTooltip(_followsSystem
                ? $"主题：跟随系统（{(_systemDark ? "深色" : "浅色")}）"
                : $"主题：{_theme.DisplayName}", s);
        }

        var draw = ImGuiApi.GetWindowDrawList();
        draw.AddRectFilled(min, min + size, U32(_theme.ComboBg), 9 * s);
        draw.AddRect(
            min, min + size,
            U32(hovered ? _theme.Accent : _theme.ComboBorder),
            9 * s,
            ImDrawFlags.RoundCornersAll,
            1 * s);

        ImGuiApi.PushFont(ImGuiApi.GetFont(), 11.5f * s);
        var label = _followsSystem ? "跟随系统" : _theme.DisplayName;
        var labelSize = ImGuiApi.CalcTextSize(label);
        draw.AddText(
            new Vector2(min.X + 10 * s, min.Y + (size.Y - labelSize.Y) * 0.5f),
            U32(_theme.Foreground),
            label);
        ImGuiApi.PopFont();

        // 下箭头：两条斜线，比字体图标在不同 DPI 下稳
        var arrow = new Vector2(min.X + size.X - 12 * s, min.Y + size.Y * 0.5f - 1 * s);
        var color = U32(hovered ? _theme.Accent : _theme.Muted);
        draw.AddLine(arrow + new Vector2(-4 * s, -2 * s), arrow, color, 1.4f * s);
        draw.AddLine(arrow, arrow + new Vector2(4 * s, -2 * s), color, 1.4f * s);

        if (clicked)
        {
            ImGuiApi.OpenPopup("##theme-picker");
        }
    }

    private enum TitleGlyph
    {
        Minimize,
        Maximize,
        Restore,
        Close,
    }

    /// <summary>32×32 的窗口按钮（旧版 TitleBarButton：圆角 8，悬停淡底）。</summary>
    private bool TitleBarButton(string id, Vector2 min, Vector2 size, TitleGlyph glyph, float s, bool danger)
    {
        ImGuiApi.SetCursorScreenPos(min);
        ImGuiApi.InvisibleButton(id, size);
        var hovered = ImGuiApi.IsItemHovered();
        var clicked = ImGuiApi.IsItemClicked(ImGuiMouseButton.Left);

        var draw = ImGuiApi.GetWindowDrawList();
        if (hovered)
        {
            ImGuiApi.SetMouseCursor(ImGuiMouseCursor.Hand);
            draw.AddRectFilled(
                min, min + size,
                U32(danger ? CloseRed : _theme.TitleBarButtonHover),
                8 * s);
        }

        // 关闭按钮常态就是红色，悬停时反白
        var color = U32(danger ? (hovered ? Vector4.One : CloseRed) : _theme.Muted);
        var center = min + size * 0.5f;

        // 旧版这三个按钮是 Segoe MDL2 的字符（MinButton=E921 / MaxButton=E922 /
        // Restore=E923 / Close=E8BB），字号 10。以前是照着形状手画的，
        // 引擎把图标字体接进来之后直接画字符，和 XAML 同源。
        var icon = glyph switch
        {
            TitleGlyph.Minimize => "\uE921",
            TitleGlyph.Maximize => "\uE922",
            TitleGlyph.Restore => "\uE923",
            _ => "\uE8BB",
        };
        PushIconFont(10 * s);
        var iconSize = ImGuiApi.CalcTextSize(icon);
        draw.AddText(new Vector2(center.X - iconSize.X * 0.5f, center.Y - iconSize.Y * 0.5f), color, icon);
        ImGuiApi.PopFont();

        return clicked;
    }

    // ========== 工具条 ==========

    private void DrawToolbar(float s, Vector2 display)
    {
        var top = (_frame is not null ? TitleBarHeight : 0) * s + 2 * s;
        var centerY = top + ToolbarHeight * s * 0.5f;
        var inset = _translucent ? PanelInset * s : 0f;

        // 左：分段控件
        var segMin = new Vector2(12 * s + inset, centerY - (SegmentHeight * 0.5f + 2) * s);
        var (classicWidth, zoneWidth) = MeasureSegments(s);
        var segWidth = classicWidth + zoneWidth + 4 * s;
        var segHeight = SegmentHeight * s + 4 * s;
        var classicRect = new Vector2(segMin.X + 2 * s, segMin.Y + 2 * s);
        var zoneRect = new Vector2(classicRect.X + classicWidth, segMin.Y + 2 * s);

        var draw = ImGuiApi.GetWindowDrawList();
        draw.AddRectFilled(segMin, segMin + new Vector2(segWidth, segHeight), U32(_theme.ComboBg), 10 * s);
        draw.AddRect(
            segMin, segMin + new Vector2(segWidth, segHeight),
            U32(_theme.ComboBorder), 10 * s, ImDrawFlags.RoundCornersAll, 1 * s);

        if (DrawSegment("##seg-classic", classicRect, new Vector2(classicWidth, SegmentHeight * s), "图标", !_zoneMode, s))
        {
            SetZoneMode(false);
        }

        if (DrawSegment("##seg-zones", zoneRect, new Vector2(zoneWidth, SegmentHeight * s), "分区", _zoneMode, s))
        {
            SetZoneMode(true);
        }

        // 右：动作按钮（分区视图才有），经典视图是「＋ 添加」；搜索框在按钮左边
        var right = display.X - 12 * s - inset;
        var order = new List<(string Text, string Id, Action Run, bool Strong)>();
        if (_zoneMode)
        {
            if (_zoneEditing)
            {
                order.Add(("整理", "##tidy", TidyZones, false));
            }

            order.Add((_zoneEditing ? "完成" : "编辑", "##edit", ToggleZoneEditing, true));
            order.Add(("＋ 新建", "##add", CreateZone, true));
        }
        else
        {
            order.Add(("＋ 添加", "##add", PickFiles, false));
        }

        var widths = order.Select(entry => MeasureToolbarButton(entry.Text, s)).ToList();
        var groupWidth = widths.Sum() + 6 * s * (order.Count - 1);
        var groupLeft = right - groupWidth;

        // 搜索框：经典视图才显示（分区视图展示完整布局，过滤在这里没有意义）
        var searchWidth = 156 * s;
        var searchMin = new Vector2(groupLeft - 8 * s - searchWidth, centerY - ToolbarRowHeight * s * 0.5f);
        if (!_zoneMode)
        {
            DrawSearchField(searchMin, new Vector2(searchWidth, ToolbarRowHeight * s), s);
        }

        var addCenter = new Vector2(right - widths[^1] * 0.5f, centerY);
        var editIndex = order.FindIndex(entry => entry.Id == "##edit");
        var editCenter = Vector2.Zero;
        var x = groupLeft;
        for (var index = 0; index < order.Count; index++)
        {
            var (text, id, run, strong) = order[index];
            var min = new Vector2(x, centerY - ToolbarRowHeight * s * 0.5f);
            if (id == "##edit")
            {
                editCenter = new Vector2(x + widths[index] * 0.5f, centerY);
            }

            if (ToolbarTextButton(id, min, text, s, strong, ghost: !_zoneMode))
            {
                run();
            }

            x += widths[index] + 6 * s;
        }

        // 说明文字：从分段控件右边到右侧动作区之间
        var hintLeft = segMin.X + segWidth + 10 * s;
        var hintRight = (_zoneMode ? groupLeft : searchMin.X) - 10 * s;
        ImGuiApi.PushFont(ImGuiApi.GetFont(), 10.5f * s);
        var hint = _statusAge < 2.4f && _status.Length > 0 ? _status : DefaultHint;
        var hintSize = ImGuiApi.CalcTextSize(hint);
        ImGuiApi.PushClipRect(
            new Vector2(hintLeft, centerY - hintSize.Y),
            new Vector2(Math.Max(hintLeft, hintRight), centerY + hintSize.Y),
            true);
        draw.AddText(
            new Vector2(hintLeft, centerY - hintSize.Y * 0.5f),
            U32(_statusAge < 2.4f ? _theme.Accent : _theme.Muted),
            Ellipsize(hint, Math.Max(0, hintRight - hintLeft)));
        ImGuiApi.PopClipRect();
        ImGuiApi.PopFont();

        // 探针按物理坐标点按钮，位置随 DPI/布局变，落一行日志比脚本重算可靠
        if (!_loggedHitAreas && _frames > 30)
        {
            _loggedHitAreas = true;
            var themeCenter = _themeRect.Min + _themeRect.Size * 0.5f;
            var zoneCenter = zoneRect + new Vector2(zoneWidth, SegmentHeight * s) * 0.5f;
            var classicCenter = classicRect + new Vector2(classicWidth, SegmentHeight * s) * 0.5f;
            var searchCenter = _zoneMode ? Vector2.Zero : searchMin + new Vector2(searchWidth, ToolbarRowHeight * s) * 0.5f;

            Console.WriteLine(
                $"[hit] theme={themeCenter.X:0},{themeCenter.Y:0} add={addCenter.X:0},{addCenter.Y:0} " +
                $"zones={zoneCenter.X:0},{zoneCenter.Y:0} classic={classicCenter.X:0},{classicCenter.Y:0} " +
                $"edit={editCenter.X:0},{editCenter.Y:0} search={searchCenter.X:0},{searchCenter.Y:0} " +
                $"min={_minButtonCenter.X:0},{_minButtonCenter.Y:0} max={_maxButtonCenter.X:0},{_maxButtonCenter.Y:0} " +
                $"close={_closeButtonCenter.X:0},{_closeButtonCenter.Y:0} " +
                $"row={ToolbarRowHeight * s:0} scale={s:0.##} display={display.X:0}x{display.Y:0}");
        }
    }

    /// <summary>搜索框：26 高、圆角 9，底与分段控件同一档（旧版没有搜索，这里是新增的入口）。</summary>
    private void DrawSearchField(Vector2 min, Vector2 size, float s)
    {
        ImGuiApi.SetCursorScreenPos(min);
        ImGuiApi.PushFont(ImGuiApi.GetFont(), 11.5f * s);
        ImGuiApi.PushStyleColor(ImGuiCol.FrameBg, U32(_theme.ComboBg));
        ImGuiApi.PushStyleColor(ImGuiCol.Text, U32(_theme.Foreground));
        ImGuiApi.PushStyleColor(ImGuiCol.TextDisabled, U32(_theme.Muted));
        ImGuiApi.PushStyleColor(ImGuiCol.Border, U32(_theme.ComboBorder));
        ImGuiApi.PushStyleVar(ImGuiStyleVar.FrameBorderSize, 1 * s);
        ImGuiApi.PushStyleVar(ImGuiStyleVar.FrameRounding, 9 * s);
        ImGuiApi.PushStyleVar(ImGuiStyleVar.FramePadding, new Vector2(9 * s, 5 * s));

        if (_focusSearchOnFirstFrame)
        {
            ImGuiApi.SetKeyboardFocusHere();
            _focusSearchOnFirstFrame = false;
        }

        ImGuiApi.SetNextItemWidth(size.X);
        if (ImGuiApi.InputTextWithHint("##search", "搜索名称或路径…", ref _search, 256))
        {
            RefreshFilter();
        }

        ImGuiApi.PopStyleVar(3);
        ImGuiApi.PopStyleColor(4);
        ImGuiApi.PopFont();
    }

    private (float Classic, float Zone) MeasureSegments(float s)
    {
        ImGuiApi.PushFont(ImGuiApi.GetFont(), 11.5f * s);
        var classic = Math.Max(46 * s, ImGuiApi.CalcTextSize("图标").X + 18 * s);
        var zone = Math.Max(46 * s, ImGuiApi.CalcTextSize("分区").X + 18 * s);
        ImGuiApi.PopFont();
        return (classic, zone);
    }

    private bool DrawSegment(string id, Vector2 min, Vector2 size, string text, bool selected, float s)
    {
        ImGuiApi.SetCursorScreenPos(min);
        ImGuiApi.InvisibleButton(id, size);
        var hovered = ImGuiApi.IsItemHovered();
        var clicked = ImGuiApi.IsItemClicked(ImGuiMouseButton.Left);
        if (hovered)
        {
            ImGuiApi.SetMouseCursor(ImGuiMouseCursor.Hand);
        }

        var draw = ImGuiApi.GetWindowDrawList();
        if (selected)
        {
            draw.AddRectFilled(min, min + size, U32(_theme.Accent), 8 * s);
        }
        else if (hovered)
        {
            draw.AddRectFilled(min, min + size, U32(_theme.TitleBarButtonHover), 8 * s);
        }

        ImGuiApi.PushFont(ImGuiApi.GetFont(), 11.5f * s);
        var textSize = ImGuiApi.CalcTextSize(text);
        draw.AddText(
            new Vector2(min.X + (size.X - textSize.X) * 0.5f, min.Y + (size.Y - textSize.Y) * 0.5f),
            U32(selected ? _theme.OnAccent : _theme.Muted),
            text);
        ImGuiApi.PopFont();
        return clicked;
    }

    private float MeasureToolbarButton(string text, float s)
    {
        ImGuiApi.PushFont(ImGuiApi.GetFont(), 11 * s);
        var width = ImGuiApi.CalcTextSize(text).X + 20 * s;
        ImGuiApi.PopFont();
        return width;
    }

    /// <summary>26 高的文字按钮（旧版 ToolbarButton：圆角 9、AccentSoft 底、悬停描边）。</summary>
    private bool ToolbarTextButton(string id, Vector2 min, string text, float s, bool strong, bool ghost = false)
    {
        var width = MeasureToolbarButton(text, s);
        var size = new Vector2(width, ToolbarRowHeight * s);

        ImGuiApi.SetCursorScreenPos(min);
        ImGuiApi.InvisibleButton(id, size);
        var hovered = ImGuiApi.IsItemHovered();
        var clicked = ImGuiApi.IsItemClicked(ImGuiMouseButton.Left);
        if (hovered)
        {
            ImGuiApi.SetMouseCursor(ImGuiMouseCursor.Hand);
        }

        var draw = ImGuiApi.GetWindowDrawList();
        if (!ghost)
        {
            draw.AddRectFilled(min, min + size, U32(_theme.AccentSoft), 9 * s);
        }
        else if (hovered)
        {
            // 经典视图里「添加」不是主操作，平时只留文字，悬停才浮出底色
            draw.AddRectFilled(min, min + size, U32(_theme.TitleBarButtonHover), 9 * s);
        }

        if (hovered && !ghost)
        {
            draw.AddRect(min, min + size, U32(_theme.Accent), 9 * s, ImDrawFlags.RoundCornersAll, 1 * s);
        }

        ImGuiApi.PushFont(ImGuiApi.GetFont(), 11 * s);
        var textSize = ImGuiApi.CalcTextSize(text);
        draw.AddText(
            new Vector2(min.X + (size.X - textSize.X) * 0.5f, min.Y + (size.Y - textSize.Y) * 0.5f),
            U32(ghost ? _theme.Muted : strong ? _theme.Accent : _theme.Muted),
            text);
        ImGuiApi.PopFont();
        return clicked;
    }

    /// <summary>旧版「编辑 / 完成」：只有编辑态才允许拖分区、露出手柄。</summary>
    private void ToggleZoneEditing()
    {
        _zoneEditing = !_zoneEditing;
        Console.WriteLine($"[zones] editing={_zoneEditing}");
    }

    /// <summary>分区视图的「整理」：把每个分区里的卡片重新按网格排一遍，有变化才写盘。</summary>
    private void TidyZones()
    {
        var moved = 0;
        foreach (var zone in _zones)
        {
            if (!_zoneSlots.TryGetValue(zone.Id, out var before))
            {
                continue;
            }

            var snapshot = before.Select(slot => (slot.Item, slot.X, slot.Y)).ToList();
            LayoutZoneCards(zone);
            if (!_zoneSlots.TryGetValue(zone.Id, out var after))
            {
                continue;
            }

            for (var index = 0; index < after.Count && index < snapshot.Count; index++)
            {
                if (Math.Abs(after[index].X - snapshot[index].X) > 0.5f
                    || Math.Abs(after[index].Y - snapshot[index].Y) > 0.5f)
                {
                    moved++;
                }
            }
        }

        Console.WriteLine($"[zones] action=tidy moved={moved}");
        if (moved > 0)
        {
            SaveZones("tidy");
            SaveItems("tidy");
        }

        _status = moved > 0 ? $"已整理 {moved} 个图标" : "图标已经是整齐的";
    }
}
