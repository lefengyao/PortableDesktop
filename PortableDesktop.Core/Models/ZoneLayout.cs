namespace PortableDesktop.Models;

/// <summary>
/// 分区内部的网格度量与摆放算法。纯函数、无 UI 依赖，方便单测。
///
/// 尺寸契约必须与 Controls/ZonePanel.xaml 保持一致：
/// 标题栏 32px、图标画布四周内边距 4px、卡片槽位 108×120（卡片 98×110 + 外边距 5×2）。
/// 改这里就要同步看一眼 ZonePanel 的 RowDefinition 与 IconLayer 的 Margin。
/// </summary>
public static class ZoneLayout
{
    public const double HeaderHeight = 32;
    public const double InnerPadding = 4;
    public const double CardSlotWidth = 108;
    public const double CardSlotHeight = 120;

    /// <summary>分区之间的最小间距（也是拖动时的吸附距离）。</summary>
    public const double ZoneGap = 12;

    /// <summary>分区里真正能放卡片的区域尺寸（扣掉标题栏与内边距）。</summary>
    public static (double Width, double Height) IconArea(double zoneWidth, double zoneHeight) => (
        Math.Max(0, zoneWidth - InnerPadding * 2),
        Math.Max(0, zoneHeight - HeaderHeight - InnerPadding * 2));

    public static int Columns(double areaWidth) =>
        Math.Max(1, (int)Math.Floor(areaWidth / CardSlotWidth));

    public static int Rows(double areaHeight) =>
        Math.Max(1, (int)Math.Floor(areaHeight / CardSlotHeight));

    /// <summary>第 index 格左上角在图标画布内的坐标。</summary>
    public static (double X, double Y) CellPosition(int index, double areaWidth)
    {
        if (index < 0) index = 0;
        var columns = Columns(areaWidth);
        var col = index % columns;
        var row = index / columns;
        return (col * CardSlotWidth, row * CardSlotHeight);
    }

    /// <summary>把坐标收敛进图标画布，卡片不会被拖到分区外面看不见。</summary>
    public static (double X, double Y) ClampPosition(double x, double y, double areaWidth, double areaHeight)
    {
        var maxX = Math.Max(0, areaWidth - CardSlotWidth);
        var maxY = Math.Max(0, areaHeight - CardSlotHeight);
        return (Math.Clamp(x, 0, maxX), Math.Clamp(y, 0, maxY));
    }

    /// <summary>
    /// 已有图标占住的格子编号（行优先）。按「四舍五入到最近格子」判断占用，
    /// 这样手动拖过的图标也算占了它落点的格子，新图标不会叠上去。
    /// </summary>
    private static HashSet<int> OccupiedCells(
        IEnumerable<(double X, double Y)> existing, int columns, int rows)
    {
        var occupied = new HashSet<int>();

        foreach (var (x, y) in existing)
        {
            var col = (int)Math.Round(x / CardSlotWidth);
            var row = (int)Math.Round(y / CardSlotHeight);
            col = Math.Clamp(col, 0, columns - 1);
            row = Math.Clamp(row, 0, rows - 1);
            occupied.Add(row * columns + col);
        }

        return occupied;
    }

    /// <summary>
    /// 找第一个空格子。已有图标按「四舍五入到最近格子」判断占用，
    /// 这样手动拖过的图标也算占了它落点的格子，新图标不会叠上去。
    /// 格子全满时退化为循环叠放（宁可叠一层，也不能把图标丢掉）。
    /// </summary>
    public static (double X, double Y) FindFreeSlot(
        IEnumerable<(double X, double Y)> existing, double areaWidth, double areaHeight)
    {
        var columns = Columns(areaWidth);
        var rows = Rows(areaHeight);
        var occupied = OccupiedCells(existing, columns, rows);

        var total = columns * rows;
        for (var i = 0; i < total; i++)
        {
            if (occupied.Contains(i))
                continue;

            var (x, y) = CellPosition(i, areaWidth);
            return ClampPosition(x, y, areaWidth, areaHeight);
        }

        var overflow = CellPosition(occupied.Count, areaWidth);
        return ClampPosition(overflow.X, overflow.Y, areaWidth, areaHeight);
    }

    /// <summary>
    /// 把坐标吸附到「最近的格子」，越界会被收进最近的有效格。
    /// 拖动图标松手时用它落位：无论手里歪了几像素，图标永远落在格点上。
    /// </summary>
    public static (double X, double Y) NearestCell(double x, double y, double areaWidth, double areaHeight)
    {
        var columns = Columns(areaWidth);
        var rows = Rows(areaHeight);

        var col = Math.Clamp((int)Math.Round(x / CardSlotWidth), 0, columns - 1);
        var row = Math.Clamp((int)Math.Round(y / CardSlotHeight), 0, rows - 1);

        return (col * CardSlotWidth, row * CardSlotHeight);
    }

    /// <summary>
    /// 找「最近的空格子」，被别的图标占住就顺延到次近的，避免落点把已有图标盖掉。
    /// 格子全满时返回 false（<paramref name="cell"/> 给出最近格），调用方决定撑大分区还是就地叠放。
    /// 距离用格点欧氏距离比较，所以斜方向上也符合直觉。
    /// </summary>
    public static bool TryNearestFreeCell(
        double x, double y, double areaWidth, double areaHeight,
        IEnumerable<(double X, double Y)> existing, out (double X, double Y) cell)
    {
        var columns = Columns(areaWidth);
        var rows = Rows(areaHeight);
        var occupied = OccupiedCells(existing, columns, rows);

        var best = -1;
        var bestDistance = double.MaxValue;

        for (var i = 0; i < columns * rows; i++)
        {
            if (occupied.Contains(i))
                continue;

            var (cx, cy) = CellPosition(i, areaWidth);
            var dx = cx - x;
            var dy = cy - y;
            var distance = dx * dx + dy * dy;

            // 距离相同时留编号小的（阅读顺序靠前），结果稳定可预测
            if (distance < bestDistance - 0.001)
            {
                bestDistance = distance;
                best = i;
            }
        }

        if (best < 0)
        {
            cell = NearestCell(x, y, areaWidth, areaHeight);
            return false;
        }

        cell = CellPosition(best, areaWidth);
        return true;
    }

    /// <summary>按网格重排一批图标，返回与输入等长的坐标序列。</summary>
    public static IReadOnlyList<(double X, double Y)> Arrange(int count, double areaWidth, double areaHeight)
    {
        var result = new List<(double X, double Y)>(Math.Max(0, count));
        for (var i = 0; i < count; i++)
        {
            var (x, y) = CellPosition(i, areaWidth);
            result.Add(ClampPosition(x, y, areaWidth, areaHeight));
        }
        return result;
    }

    /// <summary>这个尺寸的分区最多能放下几张卡片（不重叠的前提下）。</summary>
    public static int Capacity(double zoneWidth, double zoneHeight)
    {
        var (width, height) = IconArea(zoneWidth, zoneHeight);
        return Columns(width) * Rows(height);
    }

    /// <summary>
    /// 让分区至少能装下 count 个图标：先往下长，长到可用高度上限再往右长。
    /// 只增不减 —— 用户手动缩小的分区不会因为载入数据被强行放大，
    /// 但新增图标时一定会腾出位置（宁可分区变大，也不能让图标叠成一堆）。
    /// </summary>
    public static (double Width, double Height) SizeFor(
        int count, double width, double height, double maxWidth, double maxHeight)
    {
        var limitW = Math.Max(Zone.MinWidth, maxWidth);
        var limitH = Math.Max(Zone.MinHeight, maxHeight);

        var w = Math.Clamp(Math.Max(Zone.MinWidth, width), Zone.MinWidth, limitW);
        var h = Math.Clamp(Math.Max(Zone.MinHeight, height), Zone.MinHeight, limitH);

        if (count <= Capacity(w, h))
            return (Math.Round(w, 1), Math.Round(h, 1));

        while (Capacity(w, h) < count && h + 0.5 < limitH)
            h = Math.Min(limitH, h + CardSlotHeight);

        while (Capacity(w, h) < count && w + 0.5 < limitW)
            w = Math.Min(limitW, w + CardSlotWidth);

        return (Math.Round(w, 1), Math.Round(h, 1));
    }

    // ========== 分区之间：不允许重叠 ==========

    /// <summary>
    /// 在指定位置放一个分区是否会把 <paramref name="others"/> 里的分区压住。
    /// 「压住」的判定含 <see cref="ZoneGap"/> 间距：贴太近也算冲突，保证分区之间总有缝隙。
    /// </summary>
    public static bool Overlaps(ZoneRect candidate, IReadOnlyList<ZoneRect> others)
    {
        foreach (var other in others)
        {
            if (candidate.Collides(other, ZoneGap))
                return true;
        }
        return false;
    }

    /// <summary>
    /// 找一块能放下 <paramref name="width"/>×<paramref name="height"/> 的空地。
    /// 候选点取「每个分区的右缘+缝」和「下缘+缝」，所以结果总是紧贴已有分区，
    /// 不会出现明明旁边有空却放到很远的地方。找不到返回 null。
    /// </summary>
    public static (double X, double Y)? FindFreeSpot(
        double width, double height, IReadOnlyList<ZoneRect> occupied,
        double worldWidth, double worldHeight)
    {
        if (width > worldWidth || height > worldHeight)
            return null;

        var xs = new SortedSet<double> { ZoneGap };
        var ys = new SortedSet<double> { ZoneGap };

        foreach (var zone in occupied)
        {
            xs.Add(zone.X);
            xs.Add(zone.Right + ZoneGap);
            ys.Add(zone.Y);
            ys.Add(zone.Bottom + ZoneGap);
        }

        foreach (var y in ys)
        {
            if (y + height > worldHeight + 0.5)
                continue;

            foreach (var x in xs)
            {
                if (x + width > worldWidth + 0.5)
                    continue;

                var candidate = new ZoneRect(x, y, width, height);
                if (!Overlaps(candidate, occupied))
                    return (x, y);
            }
        }

        return null;
    }

    /// <summary>
    /// 拖动分区时的落点约束：从 <paramref name="target"/> 出发，被谁压住就往最小位移的方向推开，
    /// 直到四周都不冲突。推出去会撞世界边界、或反复推不开时返回 null，让调用方保持原位（表现为「卡住」）。
    /// </summary>
    public static ZoneRect? ResolveMove(
        ZoneRect target, IReadOnlyList<ZoneRect> others, double worldWidth, double worldHeight)
    {
        var rect = target.ClampInto(worldWidth, worldHeight);

        for (var iteration = 0; iteration < 8; iteration++)
        {
            ZoneRect? hit = null;
            foreach (var other in others)
            {
                if (rect.Collides(other, ZoneGap))
                {
                    hit = other;
                    break;
                }
            }

            if (hit is null)
                return rect;

            var zone = hit.Value;

            // 四个方向「刚好贴边」所需的位移，取绝对值最小的那个
            var dxLeft = zone.X - ZoneGap - rect.Right;
            var dxRight = zone.Right + ZoneGap - rect.X;
            var dyUp = zone.Y - ZoneGap - rect.Bottom;
            var dyDown = zone.Bottom + ZoneGap - rect.Y;

            var best = Math.Abs(dxLeft);
            var axis = 0;
            if (Math.Abs(dxRight) < best) { best = Math.Abs(dxRight); axis = 1; }
            if (Math.Abs(dyUp) < best) { best = Math.Abs(dyUp); axis = 2; }
            if (Math.Abs(dyDown) < best) { best = Math.Abs(dyDown); axis = 3; }

            rect = axis switch
            {
                0 => rect.Offset(dxLeft, 0),
                1 => rect.Offset(dxRight, 0),
                2 => rect.Offset(0, dyUp),
                _ => rect.Offset(0, dyDown)
            };

            var clamped = rect.ClampInto(worldWidth, worldHeight);
            if (Math.Abs(clamped.X - rect.X) > 0.01 || Math.Abs(clamped.Y - rect.Y) > 0.01)
                return null;  // 推开就要出界，说明这个位置根本放不下

            rect = clamped;
        }

        return null;
    }

    /// <summary>
    /// 拖动分区某个角/边时的结果矩形。
    ///
    /// <paramref name="west"/>/<paramref name="north"/> 表示拖的是左/上边（对边固定），
    /// <paramref name="east"/>/<paramref name="south"/> 表示拖右/下边。
    /// 返回的矩形已经收敛到：不小于最小尺寸、不出世界边界、不压住邻居（留 <see cref="ZoneGap"/>）。
    ///
    /// 注意这里返回的是**最终矩形**，不是「上限」。旧版 <c>ResolveResize</c> 返回的是
    /// 「还能涨到多大」，调用方却直接当成结果赋值，于是第一次拖动就把分区撑到世界边缘、
    /// 之后怎么拖都不再变化 —— 这就是「分区大小改不了」的真正原因。
    /// </summary>
    public static ZoneRect ResizeBy(
        ZoneRect start, double dx, double dy,
        bool west, bool north, bool east, bool south,
        IReadOnlyList<ZoneRect> others,
        double worldWidth, double worldHeight)
    {
        var left = start.X;
        var top = start.Y;
        var right = start.Right;
        var bottom = start.Bottom;

        if (west) left += dx;
        if (east) right += dx;
        if (north) top += dy;
        if (south) bottom += dy;

        // 1) 世界边界：越界的那条边夹回来，对边不动
        left = Math.Max(0, left);
        top = Math.Max(0, top);
        right = Math.Min(right, worldWidth);
        bottom = Math.Min(bottom, worldHeight);

        // 2) 邻居：被拖的那条边停在邻居外侧，留出 ZoneGap
        //    方向判定要用「起始矩形」而不是当前边：往右拖时 right 可能已经越过邻居左缘，
        //    用当前值判断就不再认为邻居在右边，分区会直接穿过去
        foreach (var zone in others)
        {
            var rowsOverlap = top < zone.Bottom + ZoneGap && zone.Y < bottom + ZoneGap;
            var colsOverlap = left < zone.Right + ZoneGap && zone.X < right + ZoneGap;

            if (east && rowsOverlap && zone.X >= start.Right - 0.5)
                right = Math.Min(right, zone.X - ZoneGap);

            if (west && rowsOverlap && zone.Right <= start.X + 0.5)
                left = Math.Max(left, zone.Right + ZoneGap);

            if (south && colsOverlap && zone.Y >= start.Bottom - 0.5)
                bottom = Math.Min(bottom, zone.Y - ZoneGap);

            if (north && colsOverlap && zone.Bottom <= start.Y + 0.5)
                top = Math.Max(top, zone.Bottom + ZoneGap);
        }

        // 3) 最小尺寸：不够就钉住「被拖的那条边」，对边保持不动
        if (right - left < Zone.MinWidth)
        {
            if (west)
                left = right - Zone.MinWidth;
            else
                right = left + Zone.MinWidth;
        }

        if (bottom - top < Zone.MinHeight)
        {
            if (north)
                top = bottom - Zone.MinHeight;
            else
                bottom = top + Zone.MinHeight;
        }

        // 4) 兜底再夹一次：世界小到放不下最小尺寸时，宁可露出一点，也不要给出负数坐标
        left = Math.Max(0, left);
        top = Math.Max(0, top);

        return new ZoneRect(
            Math.Round(left, 1), Math.Round(top, 1),
            Math.Round(Math.Max(Zone.MinWidth, Math.Min(right, worldWidth) - left), 1),
            Math.Round(Math.Max(Zone.MinHeight, Math.Min(bottom, worldHeight) - top), 1));
    }
}

/// <summary>分区在世界坐标里的矩形。</summary>
public readonly record struct ZoneRect(double X, double Y, double Width, double Height)
{
    public double Right => X + Width;
    public double Bottom => Y + Height;

    public bool Collides(ZoneRect other, double gap) =>
        X < other.Right + gap && other.X < Right + gap &&
        Y < other.Bottom + gap && other.Y < Bottom + gap;

    public ZoneRect Offset(double dx, double dy) => new(X + dx, Y + dy, Width, Height);

    /// <summary>把矩形收进世界范围（分区不能被拖到滚动区之外）。</summary>
    public ZoneRect ClampInto(double worldWidth, double worldHeight)
    {
        var maxX = Math.Max(0, worldWidth - Width);
        var maxY = Math.Max(0, worldHeight - Height);
        return new ZoneRect(Math.Clamp(X, 0, maxX), Math.Clamp(Y, 0, maxY), Width, Height);
    }
}
