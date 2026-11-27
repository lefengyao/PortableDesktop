using System.Numerics;
using Hexa.NET.ImGui;
using PortableDesktop.Models;
using PortableDesktop.Services;
using ImGuiApi = global::Hexa.NET.ImGui.ImGui;

namespace Cubit.Apps.PortableDesktop;

/// <summary>
/// 分区视图（旧版「分区」模式的移植）。
///
/// 语义照旧版 <c>ZoneWorkspace</c>：分区是工作区里的圆角容器，卡片按
/// <see cref="ZoneLayout"/> 的网格摆在里面；分区之间不允许重叠，拖动时被邻居挡住就停住。
/// 拖动/缩放结束会把几何写回 zones.json（见 <c>PortableDesktopNode.ZoneEdit.cs</c>），
/// 与旧版一致：载入时把分区撑大/挪开的结果同样落盘，否则下次启动又要重算一遍。
/// </summary>
internal sealed partial class PortableDesktopNode
{
    private const float ZoneHeaderHeight = 32;
    /// <summary>分区圆角：旧版 ZonePanel 的 CornerRadius="14"（EditFrame 也用同一个值）。</summary>
    private const float ZoneRounding = 14;
    private const float ZoneGripSize = 24;
    private const float ZoneDeleteSize = 24;
    private const float ZoneGap = 12;

    private List<Zone> _zones = [];

    /// <summary>分区 Id → 归属条目（含被归位过来的未分区条目）。</summary>
    private readonly Dictionary<string, List<DesktopItem>> _zoneItems = new(StringComparer.Ordinal);

    /// <summary>分区 Id → 卡片在图标画布里的槽位（DIP）。</summary>
    private readonly Dictionary<string, List<(DesktopItem Item, float X, float Y)>> _zoneSlots =
        new(StringComparer.Ordinal);

    private bool _zoneMode;

    /// <summary>拖动分区标题栏：记住按下时的矩形与鼠标，位移从起点算，避免逐帧累加漂移。</summary>
    private string? _movingZoneId;
    private ZoneRect _moveStartRect;
    private Vector2 _moveStartMouse;

    /// <summary>拖右下角缩放：同样从起点算。</summary>
    private string? _resizingZoneId;
    private ZoneRect _resizeStartRect;
    private Vector2 _resizeStartMouse;

    private bool _loggedZoneScreen;

    // ========== 数据准备 ==========

    /// <summary>
    /// 读 zones.json。只在数据目录存在时构造存储服务——它的构造函数会 CreateDirectory，
    /// 这次实践不允许在用户磁盘上凭空建目录。
    /// </summary>
    private static List<Zone> LoadZones(string dataDir)
    {
        try
        {
            return Directory.Exists(dataDir)
                ? new JsonStorageService(dataDir).LoadZones()
                : [];
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            Console.WriteLine($"[zones] 读取失败 {exception.GetType().Name}: {exception.Message}");
            return [];
        }
    }

    /// <summary>
    /// 按分区归组、补位、撑容量、纠正重叠。载入时对几何的修正（撑大/挪开）会写回 zones.json，
    /// 与旧版 <c>EnsureFits → UpdateGeometry</c> 的行为一致，否则每次启动都要重算一遍。
    /// 顺序与旧版 <c>ZoneWorkspace.Reload</c> 相同：先归组 → 撑大 → 解重叠 → 摆卡片。
    /// </summary>
    private void BuildZoneGroups()
    {
        _zoneItems.Clear();
        _zoneSlots.Clear();
        var geometryDirty = false;

        // 1) 去重与补默认值（等价于旧版 ZoneService.Sanitize）
        var seen = new HashSet<string>(StringComparer.Ordinal);
        var valid = new List<Zone>(_zones.Count);
        foreach (var zone in _zones)
        {
            if (zone is null || string.IsNullOrWhiteSpace(zone.Id) || !seen.Add(zone.Id))
            {
                Console.WriteLine("[zones] 丢掉一条非法或重复的分区记录");
                continue;
            }

            if (string.IsNullOrWhiteSpace(zone.Name))
            {
                zone.Name = $"分区 {valid.Count + 1}";
            }

            var (oldWidth, oldHeight) = (zone.Width, zone.Height);
            zone.ClampSize();
            if (Math.Abs(zone.Width - oldWidth) > 0.05 || Math.Abs(zone.Height - oldHeight) > 0.05)
            {
                geometryDirty = true;
            }

            valid.Add(zone);
        }

        var removed = valid.Count != _zones.Count;
        _zones = valid;
        geometryDirty |= removed;

        // 2) 没有分区时造一个默认分区（旧版 EnsureDefaultZone 的口径），并落盘
        if (_zones.Count == 0 && _items.Count > 0)
        {
            var zone = new Zone { Name = "分区 1", X = ZoneGap, Y = ZoneGap };
            var (width, height) = ZoneLayout.SizeFor(
                _items.Count, 4 * ZoneLayout.CardSlotWidth + ZoneLayout.InnerPadding * 2,
                Zone.DefaultHeight, 1200, 4000);
            zone.Width = width;
            zone.Height = height;
            _zones.Add(zone);
            geometryDirty = true;
            Console.WriteLine($"[zones] 没有 zones.json，建了默认分区 {width:0}x{height:0}");
        }

        foreach (var zone in _zones)
        {
            _zoneItems[zone.Id] = [];
        }

        // 3) 归组。指向不存在分区的条目按旧版注释「进入分区模式时由 UI 归位到第一个分区」处理
        var fallback = _zones.OrderBy(z => z.Y).ThenBy(z => z.X).FirstOrDefault();
        foreach (var item in _items)
        {
            var zoneId = item.ZoneId;
            if (zoneId is null || !_zoneItems.ContainsKey(zoneId))
            {
                if (fallback is null)
                {
                    continue;
                }

                Console.WriteLine($"[zones] 归位「{item.Name}」→ {fallback.Name}（ZoneId 无效）");
                zoneId = fallback.Id;
            }

            _zoneItems[zoneId].Add(item);
        }

        // 4) 装不下就撑大（只增不减，与旧版一致）
        foreach (var zone in _zones)
        {
            geometryDirty |= EnsureZoneFits(zone, _zoneItems[zone.Id].Count);
        }

        // 5) 撑大后可能压住邻居，统一纠正一次
        geometryDirty |= ResolveZoneOverlaps();

        // 6) 摆卡片
        foreach (var zone in _zones)
        {
            LayoutZoneCards(zone);
        }

        _loggedZoneScreen = false;

        // 载入时对几何的修正也要落盘：不然每次进分区视图都要重算、卡片位置也会跟着漂
        if (geometryDirty)
        {
            SaveZones("fit");
        }

        var total = _zoneItems.Values.Sum(list => list.Count);
        Console.WriteLine(
            $"[zones] 分区 {_zones.Count} 个，卡片 {total}/{_items.Count} 张，" +
            $"世界 {WorldWidth():0}x{WorldHeight():0}{(geometryDirty ? "（几何已修正并写盘）" : string.Empty)}");
        foreach (var zone in _zones)
        {
            Console.WriteLine(
                $"[zone] id={zone.Id} name={zone.Name} rect={zone.X:0},{zone.Y:0},{zone.Width:0},{zone.Height:0} " +
                $"cards={_zoneItems[zone.Id].Count} cap={ZoneLayout.Capacity(zone.Width, zone.Height)}");
        }
    }

    /// <summary>分区装不下就给空间：先长高，长到可用高度再长宽。只增不减。返回是否改过尺寸。</summary>
    private bool EnsureZoneFits(Zone zone, int itemCount)
    {
        if (itemCount <= 0)
        {
            return false;
        }

        var display = ImGuiApi.GetIO().DisplaySize / _scale;
        var availableWidth = Math.Max(Zone.MinWidth, display.X - zone.X - 24);
        var availableHeight = Math.Max(Zone.MinHeight, display.Y - zone.Y - 24);

        var (width, height) = ZoneLayout.SizeFor(
            itemCount, zone.Width, zone.Height,
            Math.Max(availableWidth, zone.Width),
            Math.Max(availableHeight, zone.Height));

        if (ZoneLayout.Capacity(width, height) < itemCount)
        {
            var wideLimit = Math.Max(width, 6 * ZoneLayout.CardSlotWidth + ZoneLayout.InnerPadding * 2);
            var tallLimit = Math.Max(height, 40 * ZoneLayout.CardSlotHeight);
            (width, height) = ZoneLayout.SizeFor(itemCount, width, height, wideLimit, tallLimit);
        }

        if (Math.Abs(width - zone.Width) < 0.5 && Math.Abs(height - zone.Height) < 0.5)
        {
            return false;
        }

        Console.WriteLine(
            $"[zone] 撑大 {zone.Name} {zone.Width:0}x{zone.Height:0} → {width:0}x{height:0}（{itemCount} 张卡片）");
        zone.Width = width;
        zone.Height = height;
        return true;
    }

    /// <summary>把压在一起的分区挪开（历史数据允许错位叠放，载入后必须看得见全部卡片）。返回是否挪过。</summary>
    private bool ResolveZoneOverlaps()
    {
        if (_zones.Count < 2)
        {
            return false;
        }

        var moved = false;
        var placed = new List<ZoneRect>(_zones.Count);
        foreach (var zone in _zones.OrderBy(z => z.Y).ThenBy(z => z.X))
        {
            var rect = new ZoneRect(zone.X, zone.Y, zone.Width, zone.Height);
            if (ZoneLayout.Overlaps(rect, placed))
            {
                var spot = ZoneLayout.FindFreeSpot(
                    zone.Width, zone.Height, placed, WorldWidth(), WorldHeight());
                if (spot is { } position)
                {
                    rect = new ZoneRect(position.X, position.Y, zone.Width, zone.Height);
                }
                else
                {
                    var bottom = placed.Count == 0 ? 0 : placed.Max(p => p.Bottom) + ZoneGap;
                    rect = new ZoneRect(ZoneGap, bottom, zone.Width, zone.Height);
                }

                Console.WriteLine(
                    $"[zone] 挪开重叠的 {zone.Name} → {rect.X:0},{rect.Y:0}");
                zone.X = rect.X;
                zone.Y = rect.Y;
                moved = true;
            }

            placed.Add(rect);
        }

        return moved;
    }

    /// <summary>按网格给分区里的每张卡片找槽位。已有坐标优先，重复占格顺延到下一个空格。</summary>
    private void LayoutZoneCards(Zone zone)
    {
        var list = _zoneItems[zone.Id];
        var slots = new List<(DesktopItem, float, float)>(list.Count);
        _zoneSlots[zone.Id] = slots;

        var area = ZoneLayout.IconArea(zone.Width, zone.Height);
        var taken = new HashSet<int>();
        var used = new List<(double X, double Y)>(list.Count);

        foreach (var item in list)
        {
            double x;
            double y;

            if (item.X.HasValue && item.Y.HasValue)
            {
                (x, y) = ZoneLayout.ClampPosition(item.X.Value, item.Y.Value, area.Width, area.Height);
                if (!taken.Add(CellIndex(x, y, area.Width)))
                {
                    (x, y) = ZoneLayout.FindFreeSlot(used, area.Width, area.Height);
                    taken.Add(CellIndex(x, y, area.Width));
                }
            }
            else
            {
                (x, y) = ZoneLayout.FindFreeSlot(used, area.Width, area.Height);
                taken.Add(CellIndex(x, y, area.Width));
            }

            used.Add((x, y));
            slots.Add((item, (float)x, (float)y));
        }
    }

    /// <summary>与 ZoneLayout.OccupiedCells 同口径：四舍五入到最近格子。</summary>
    private static int CellIndex(double x, double y, double areaWidth)
    {
        var columns = Math.Max(1, ZoneLayout.Columns(areaWidth));
        var col = Math.Clamp((int)Math.Round(x / ZoneLayout.CardSlotWidth), 0, columns - 1);
        var row = Math.Max(0, (int)Math.Round(y / ZoneLayout.CardSlotHeight));
        return row * columns + col;
    }

    private double WorldWidth() =>
        _zones.Count == 0 ? 0 : _zones.Max(z => z.X + z.Width) + ZoneGap;

    private double WorldHeight() =>
        _zones.Count == 0 ? 0 : _zones.Max(z => z.Y + z.Height) + ZoneGap;

    private List<ZoneRect> OtherZoneRects(string exceptId)
    {
        var result = new List<ZoneRect>(_zones.Count);
        foreach (var zone in _zones)
        {
            if (string.Equals(zone.Id, exceptId, StringComparison.Ordinal))
            {
                continue;
            }

            result.Add(new ZoneRect(zone.X, zone.Y, zone.Width, zone.Height));
        }

        return result;
    }

    // ========== 绘制 ==========

    private void DrawZones(float s, Vector2 display, float inset)
    {
        // 工具条下面就是工作区（旧版 ContentBorder 直接铺满剩余高度）
        var top = inset + 2 * s;
        var height = Math.Max(80 * s, display.Y - top - 4 * s);
        var worldWidth = Math.Max(display.X / s, WorldWidth());
        var worldHeight = Math.Max(height / s, WorldHeight());

        ImGuiApi.SetCursorPos(new Vector2(0, top));
        ImGuiApi.PushStyleVar(ImGuiStyleVar.WindowPadding, new Vector2(10 * s, 10 * s));
        ImGuiApi.PushStyleVar(ImGuiStyleVar.ItemSpacing, Vector2.Zero);
        ImGuiApi.PushStyleColor(ImGuiCol.ScrollbarBg, U32(_theme.ScrollTrack));
        ImGuiApi.PushStyleColor(ImGuiCol.ScrollbarGrab, U32(_theme.ScrollThumb));
        ImGuiApi.PushStyleColor(ImGuiCol.ScrollbarGrabHovered, U32(_theme.Muted));
        ImGuiApi.PushStyleColor(ImGuiCol.ScrollbarGrabActive, U32(_theme.Accent));

        var flags = ImGuiWindowFlags.NoBackground | ImGuiWindowFlags.HorizontalScrollbar;
        if (ImGuiApi.BeginChild("##zones", new Vector2(display.X, height), ImGuiChildFlags.None, flags))
        {
            // 内容原点必须在 Dummy 前取：Dummy 会移动光标，之后取到的就是世界右下角
            var origin = ImGuiApi.GetCursorScreenPos();
            ImGuiApi.Dummy(new Vector2((float)worldWidth, (float)worldHeight) * s);

            if (_zones.Count == 0)
            {
                DrawZoneEmptyState(s);
            }
            else
            {
                // 先算落点再画：这一帧的虚线框、高亮描边与浮层都用同一份结果
                UpdateZoneDrag(origin, s);

                foreach (var zone in _zones.OrderBy(z => z.Y).ThenBy(z => z.X))
                {
                    DrawZone(zone, origin, s, worldWidth, worldHeight);
                }

                DrawZoneDragOverlay(origin, s);
                DrawZoneDragProxy(origin, s);
            }

            // 松手：在拖就落位写盘；只是点了一下就清掉"按下候选"
            if (ImGuiApi.IsMouseReleased(ImGuiMouseButton.Left))
            {
                if (IsZoneDragging)
                {
                    FinishZoneDrag(s);
                }
                else
                {
                    ClearZoneDragState();
                }
            }
            else if (IsZoneDragging && ImGuiApi.IsKeyPressed(ImGuiKey.Escape))
            {
                AbortZoneDrag();
            }

            // 探针要按物理坐标抓分区标题栏。位置随 DPI 与滚动变，落一次日志比脚本重算可靠
            if (!_loggedZoneScreen && _frames > 30 && _zones.Count > 0)
            {
                _loggedZoneScreen = true;
                foreach (var zone in _zones)
                {
                    var min = origin + new Vector2((float)zone.X, (float)zone.Y) * s;
                    Console.WriteLine(
                        $"[zone-screen] id={zone.Id} name={zone.Name} " +
                        $"rect={min.X:0},{min.Y:0},{zone.Width * s:0},{zone.Height * s:0} " +
                        $"header={min.X + zone.Width * s * 0.5f:0},{min.Y + ZoneHeaderHeight * s * 0.5f:0} " +
                        $"grip={min.X + zone.Width * s - ZoneGripSize * s * 0.5f:0},{min.Y + zone.Height * s - ZoneGripSize * s * 0.5f:0} " +
                        $"delete={min.X + zone.Width * s - 20 * s:0},{min.Y + ZoneHeaderHeight * s * 0.5f:0}");
                }
            }

            // 空白处双击新建分区（旧版 AddZoneButton 的 ToolTip 就写着这条）
            if (ImGuiApi.IsWindowHovered()
                && !ImGuiApi.IsAnyItemHovered()
                && ImGuiApi.IsMouseDoubleClicked(ImGuiMouseButton.Left))
            {
                var mouse = ImGuiApi.GetIO().MousePos;
                var inside = _zones.Any(zone =>
                {
                    var min = origin + new Vector2((float)zone.X, (float)zone.Y) * s;
                    var max = min + new Vector2((float)zone.Width, (float)zone.Height) * s;
                    return mouse.X >= min.X && mouse.X <= max.X && mouse.Y >= min.Y && mouse.Y <= max.Y;
                });

                if (!inside)
                {
                    Console.WriteLine("[zones] action=create-by-double-click");
                    CreateZone();
                }
            }

            // 删除确认弹层挂在这个 child 的 ID 栈里，必须在本窗口内开、在本窗口内画
            if (_openDeletePopup)
            {
                _openDeletePopup = false;
                ImGuiApi.OpenPopup("##zone-delete");
            }

            DrawZoneDeletePopup(display, s);
            DrawCardContextMenu(s);
        }

        ImGuiApi.EndChild();
        ImGuiApi.PopStyleColor(4);
        ImGuiApi.PopStyleVar(2);
    }

    private void DrawZoneEmptyState(float s)
    {
        ImGuiApi.SetCursorPos(new Vector2(16 * s, 16 * s));
        // 旧版 ZoneWorkspace.xaml：13.5 号 SemiBold
        PushSemiboldFont(13.5f * s);
        ImGuiApi.TextColored(_theme.Foreground, "还没有分区");
        ImGuiApi.PopFont();
        ImGuiApi.SetCursorPos(new Vector2(16 * s, 44 * s));
        ImGuiApi.PushFont(ImGuiApi.GetFont(), 12 * s);
        ImGuiApi.TextColored(_theme.Muted, "新建一个分区，未分区的卡片会自动归到里面。也可以去旧版里建，这里会读到。");
        ImGuiApi.PopFont();

        // 空状态必须留一个出口：否则用户只能在旧版里建分区，这版永远看不到分区视图
        ImGuiApi.SetCursorPos(new Vector2(16 * s, 74 * s));
        ImGuiApi.PushStyleColor(ImGuiCol.Button, U32(_theme.AccentSoft));
        ImGuiApi.PushStyleColor(ImGuiCol.ButtonHovered, U32(Fade(_theme.Accent, 0.22f)));
        ImGuiApi.PushStyleColor(ImGuiCol.ButtonActive, U32(Fade(_theme.Accent, 0.32f)));
        ImGuiApi.PushStyleColor(ImGuiCol.Text, U32(_theme.Accent));
        ImGuiApi.PushStyleVar(ImGuiStyleVar.FrameRounding, 10 * s);
        ImGuiApi.PushStyleVar(ImGuiStyleVar.FramePadding, new Vector2(16 * s, 10 * s));
        if (ImGuiApi.Button("＋ 新建分区", new Vector2(160 * s, 38 * s)))
        {
            CreateZone();
        }

        ImGuiApi.PopStyleVar(2);
        ImGuiApi.PopStyleColor(4);
    }

    private void DrawZone(Zone zone, Vector2 origin, float s, double worldWidth, double worldHeight)
    {
        var min = origin + new Vector2((float)zone.X, (float)zone.Y) * s;
        var size = new Vector2((float)zone.Width, (float)zone.Height) * s;
        var max = min + size;
        var draw = ImGuiApi.GetWindowDrawList();
        var rounding = ZoneRounding * s;

        // 本体
        draw.AddRectFilled(min, max, U32(_theme.ZoneBackground), rounding);
        draw.AddRect(min, max, U32(_theme.ZoneBorder), rounding, ImDrawFlags.RoundCornersAll, 1 * s);

        // 编辑态描一圈强调色：一眼看出这个分区现在可以拖、可以拉（旧版 EditFrame）
        if (_zoneEditing)
        {
            draw.AddRect(min, max, U32(_theme.Accent), rounding, ImDrawFlags.RoundCornersAll, 1.5f * s);
        }

        // 标题栏（只圆上两角，否则会在分区圆角外侧补出直角）。
        // 半径比外框小 1：旧版 Shell 是 CornerRadius=14 + 1px 边框，Header 写的是 13,13,0,0，
        // 差这一像素才不会在边上露出一道缝
        var headerHeight = ZoneHeaderHeight * s;
        var headerMax = new Vector2(max.X, min.Y + headerHeight);
        draw.AddRectFilled(
            min, headerMax, U32(_theme.ZoneHeader), (ZoneRounding - 1) * s,
            ImDrawFlags.RoundCornersTopLeft | ImDrawFlags.RoundCornersTopRight);

        // 拖动握把：2×3 圆点（比字体图标可靠，旧版同款）
        var gripX = min.X + 12 * s;
        var gripY = min.Y + headerHeight * 0.5f;
        for (var row = 0; row < 3; row++)
        {
            for (var column = 0; column < 2; column++)
            {
                draw.AddCircleFilled(
                    new Vector2(gripX + column * 4 * s, gripY + (row - 1) * 4 * s),
                    Math.Max(1.1f * s, 1f),
                    U32(_theme.ZoneMutedText),
                    8);
            }
        }

        // 名称 / 重命名输入框，右侧计数徽章与删除按钮
        var renaming = string.Equals(_renamingZoneId, zone.Id, StringComparison.Ordinal);
        var deleteSize = ZoneDeleteSize * s;
        var deleteMin = new Vector2(
            max.X - 8 * s - deleteSize,
            min.Y + (headerHeight - deleteSize) * 0.5f);

        if (renaming)
        {
            DrawRenameEditor(zone, min, headerHeight, size.X, s);
        }
        else
        {
            // 旧版 ZonePanel.xaml：NameText 12 号 SemiBold
            PushSemiboldFont(12 * s);
            var nameMax = deleteMin.X - 22 * s;
            var label = Ellipsize(zone.Name, Math.Max(20 * s, nameMax - (min.X + 26 * s)));
            var labelSize = ImGuiApi.CalcTextSize(label);
            draw.AddText(
                new Vector2(min.X + 26 * s, min.Y + (headerHeight - labelSize.Y) * 0.5f),
                U32(_theme.ZoneText),
                label);
            ImGuiApi.PopFont();

            // 右侧计数徽章：AccentSoft 底 + Accent 字（旧版 ZonePanel 的 CountText）
            var count = _zoneItems[zone.Id].Count;
            var badgeText = count.ToString();
            ImGuiApi.PushFont(ImGuiApi.GetFont(), 11 * s);
            var badgeTextSize = ImGuiApi.CalcTextSize(badgeText);
            var badgeWidth = Math.Max(24 * s, badgeTextSize.X + 14 * s);
            var badgeHeight = 20 * s;
            var badgeMin = new Vector2(
                deleteMin.X - 4 * s - badgeWidth,
                min.Y + (headerHeight - badgeHeight) * 0.5f);
            draw.AddRectFilled(badgeMin, badgeMin + new Vector2(badgeWidth, badgeHeight), U32(_theme.AccentSoft), 7 * s);
            draw.AddText(
                new Vector2(badgeMin.X + (badgeWidth - badgeTextSize.X) * 0.5f, badgeMin.Y + (badgeHeight - badgeTextSize.Y) * 0.5f),
                U32(_theme.Accent),
                badgeText);
            ImGuiApi.PopFont();

            // 标题栏拖动区：右侧的徽章/删除按钮不参与拖动，两个命中区不重叠，
            // 免得点 × 的同时把分区也拖走（ImGui 默认不允许后提交的 item 盖住前一个）
            var dragWidth = Math.Max(40 * s, deleteMin.X - min.X - 4 * s);
            ImGuiApi.SetCursorScreenPos(min);
            ImGuiApi.InvisibleButton("##zone-header-" + zone.Id, new Vector2(dragWidth, headerHeight));
            if (ImGuiApi.IsItemHovered())
            {
                if (_zoneEditing)
                {
                    ImGuiApi.SetMouseCursor(ImGuiMouseCursor.ResizeAll);
                    ImGuiApi.SetTooltip($"{zone.Name} · {count} 项\n拖动移动，双击重命名，右下角圆点缩放");
                }
                else
                {
                    ImGuiApi.SetTooltip($"{zone.Name} · {count} 项\n点「编辑」才能拖动分区");
                }
            }

            // 双击标题栏重命名（旧版 Header_MouseDoubleClick → BeginRename）
            if (ImGuiApi.IsItemHovered() && ImGuiApi.IsMouseDoubleClicked(ImGuiMouseButton.Left))
            {
                BeginRename(zone);
            }

            // 旧版只在编辑态允许拖分区：平时锁住，免得拖图标时把整个分区带跑
            if (_zoneEditing && ImGuiApi.IsItemActivated())
            {
                _movingZoneId = zone.Id;
                _moveStartRect = new ZoneRect(zone.X, zone.Y, zone.Width, zone.Height);
                _moveStartMouse = ImGuiApi.GetIO().MousePos;
            }

            if (_movingZoneId == zone.Id && ImGuiApi.IsItemActive())
            {
                var delta = (ImGuiApi.GetIO().MousePos - _moveStartMouse) / s;
                var target = _moveStartRect.Offset(delta.X, delta.Y);
                var resolved = ZoneLayout.ResolveMove(target, OtherZoneRects(zone.Id), worldWidth, worldHeight);
                if (resolved is { } rect)
                {
                    zone.X = rect.X;
                    zone.Y = rect.Y;
                }
            }

            if (_movingZoneId == zone.Id && ImGuiApi.IsItemDeactivated())
            {
                _movingZoneId = null;
                Console.WriteLine(
                    $"[zone] id={zone.Id} name={zone.Name} action=move rect={zone.X:0},{zone.Y:0},{zone.Width:0},{zone.Height:0}");
                SaveZones("move");
            }

            if (DrawZoneDeleteButton(zone, deleteMin, deleteSize, s))
            {
                RequestDeleteZone(zone);
            }
        }

        // 卡片：裁进图标画布，超出的部分不会画到分区外面
        var contentMin = new Vector2(min.X + (float)ZoneLayout.InnerPadding * s, min.Y + headerHeight + (float)ZoneLayout.InnerPadding * s);
        var contentMax = new Vector2(max.X - (float)ZoneLayout.InnerPadding * s, max.Y - (float)ZoneLayout.InnerPadding * s);
        ImGuiApi.PushClipRect(contentMin, contentMax, true);
        foreach (var (item, x, y) in _zoneSlots[zone.Id])
        {
            DrawCard(item, s, contentMin + new Vector2(x, y) * s, 0, zone);
        }

        ImGuiApi.PopClipRect();

        // 右下角缩放手柄：实心圆点，比旧版那两条 1.3px 细线好抓（旧版自己也承认这个坑）。
        // 只在编辑态露出来——平时这块区域属于卡片区，画上去会像多出来一个按钮。
        if (!_zoneEditing)
        {
            return;
        }

        var gripSize = ZoneGripSize * s;
        var gripMin = new Vector2(max.X - gripSize, max.Y - gripSize);
        ImGuiApi.SetCursorScreenPos(gripMin);
        ImGuiApi.InvisibleButton("##zone-grip-" + zone.Id, new Vector2(gripSize, gripSize));
        var gripHovered = ImGuiApi.IsItemHovered() || ImGuiApi.IsItemActive();
        var dotCenter = gripMin + new Vector2(gripSize, gripSize) * 0.5f;
        draw.AddCircleFilled(
            dotCenter,
            Math.Max(7 * s, 4f) * (gripHovered ? 1.2f : 1f),
            U32(gripHovered ? _theme.AccentHover : _theme.Accent),
            18);
        draw.AddCircle(
            dotCenter,
            Math.Max(7 * s, 4f) * (gripHovered ? 1.2f : 1f),
            U32(_theme.ZoneBackground),
            18,
            Math.Max(2 * s, 1.5f));

        if (ImGuiApi.IsItemHovered())
        {
            ImGuiApi.SetMouseCursor(ImGuiMouseCursor.ResizeNwse);
        }

        if (ImGuiApi.IsItemActivated())
        {
            _resizingZoneId = zone.Id;
            _resizeStartRect = new ZoneRect(zone.X, zone.Y, zone.Width, zone.Height);
            _resizeStartMouse = ImGuiApi.GetIO().MousePos;
        }

        if (_resizingZoneId == zone.Id && ImGuiApi.IsItemActive())
        {
            var delta = (ImGuiApi.GetIO().MousePos - _resizeStartMouse) / s;
            var rect = ZoneLayout.ResizeBy(
                _resizeStartRect, delta.X, delta.Y,
                west: false, north: false, east: true, south: true,
                OtherZoneRects(zone.Id), worldWidth, worldHeight);

            if (Math.Abs(rect.Width - zone.Width) > 0.05 || Math.Abs(rect.Height - zone.Height) > 0.05)
            {
                zone.Width = rect.Width;
                zone.Height = rect.Height;
                LayoutZoneCards(zone);
            }
        }

        if (_resizingZoneId == zone.Id && ImGuiApi.IsItemDeactivated())
        {
            _resizingZoneId = null;
            Console.WriteLine(
                $"[zone] id={zone.Id} name={zone.Name} action=resize rect={zone.X:0},{zone.Y:0},{zone.Width:0},{zone.Height:0} " +
                $"cap={ZoneLayout.Capacity(zone.Width, zone.Height)}");
            SaveZones("resize");
        }
    }

    /// <summary>进入/离开分区模式。进入时重建分组——旧版数据可能在这期间被改过。</summary>
    private void SetZoneMode(bool on)
    {
        _zoneMode = on;
        PersistViewMode();
        if (!on)
        {
            // 切走等于放弃进行中的操作：不清理的话，再切回来会突然弹出上次的删除确认框
            _movingZoneId = null;
            _resizingZoneId = null;
            _renamingZoneId = null;
            _pendingDeleteZoneId = null;
            _openDeletePopup = false;
            // 旧版切回图标网格会自动退出编辑布局，免得下次进来还是「锁着图标」的状态
            _zoneEditing = false;
            _status = $"经典网格 · {_filtered.Count}/{_items.Count} 项";
            Console.WriteLine("[zones] mode=grid");
            return;
        }

        // 拖到一半切视图 / 进出编辑态：把拖动整段撤销，别留个浮层挂在另一个坐标系里
        AbortGridDrag();
        AbortZoneDrag();

        BuildZoneGroups();
        _zoneBuilt = true;
        var cards = _zoneItems.Values.Sum(list => list.Count);
        _status = _zoneWriteEnabled
            ? $"分区视图 · {_zones.Count} 个分区 / {cards} 项（拖动/缩放会写回 zones.json）"
            : $"分区视图 · {_zones.Count} 个分区 / {cards} 项（--no-zone-write，不写盘）";
        Console.WriteLine($"[zones] mode=zones zones={_zones.Count} cards={cards}/{_items.Count}");
    }

    /// <summary>视图模式落盘（只写本版 state.json），下次启动直接回到这里。</summary>
    private void PersistViewMode()
    {
        if (_state.ZoneMode == _zoneMode)
        {
            return;
        }

        _state.ZoneMode = _zoneMode;
        _state.Save();
        Console.WriteLine($"[state] saved zones={_zoneMode} theme={_state.Theme ?? "(未记)"} file={_state.FilePath}");
    }

    /// <summary>工具栏上的视图切换：2×2 方块表示分区，激活时整块用强调色。</summary>
    private bool DrawZoneModeButton(string id, Vector2 min, Vector2 size, float s)
    {
        ImGuiApi.SetCursorScreenPos(min);
        ImGuiApi.InvisibleButton(id, size);
        var hovered = ImGuiApi.IsItemHovered();
        var clicked = ImGuiApi.IsItemClicked(ImGuiMouseButton.Left);

        var draw = ImGuiApi.GetWindowDrawList();
        draw.AddRectFilled(min, min + size, U32(hovered ? _theme.AccentSoft : _theme.Card), 8 * s);
        draw.AddRect(
            min, min + size,
            U32(_zoneMode ? _theme.Accent : hovered ? _theme.AccentHover : _theme.CardBorder),
            8 * s,
            ImDrawFlags.RoundCornersAll,
            (_zoneMode ? 1.5f : 1f) * s);

        // 2×2 小方块，间距按按钮尺寸取比例（DPI 变了也不会糊成一坨）
        var cell = size.X * 0.19f;
        var spread = size.X * 0.105f;
        var center = min + size * 0.5f;
        var color = U32(_zoneMode ? _theme.Accent : hovered ? _theme.AccentHover : _theme.Muted);
        for (var row = 0; row < 2; row++)
        {
            for (var column = 0; column < 2; column++)
            {
                var cellMin = new Vector2(
                    center.X + (column == 0 ? -spread - cell : spread),
                    center.Y + (row == 0 ? -spread - cell : spread));
                draw.AddRectFilled(cellMin, cellMin + new Vector2(cell, cell), color, 1.5f * s);
            }
        }

        if (hovered)
        {
            ImGuiApi.SetTooltip(_zoneMode ? "当前：分区视图（点击切回经典网格）" : "当前：经典网格（点击切到分区）");
        }

        return clicked;
    }
}
