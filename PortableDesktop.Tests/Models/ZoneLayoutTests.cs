using PortableDesktop.Models;
using Xunit;

namespace PortableDesktop.Tests.Models;

public class ZoneLayoutTests
{
    [Fact]
    public void IconArea_ExcludesHeaderAndPadding()
    {
        var (width, height) = ZoneLayout.IconArea(244, 356);

        Assert.Equal(244 - ZoneLayout.InnerPadding * 2, width, 3);
        Assert.Equal(356 - ZoneLayout.HeaderHeight - ZoneLayout.InnerPadding * 2, height, 3);
    }

    [Fact]
    public void Capacity_RespectsCardSlots()
    {
        // 440 宽 -> 4 列；356 高 -> 图标区 316 -> 2 行
        Assert.Equal(8, ZoneLayout.Capacity(440, 356));
        // 默认分区至少能放两列
        Assert.Equal(2, ZoneLayout.Columns(ZoneLayout.IconArea(244, 132).Width));
    }

    [Fact]
    public void FindFreeSlot_SkipsOccupiedCells()
    {
        var area = ZoneLayout.IconArea(244, 356); // 2 列 x 2 行
        var existing = new List<(double X, double Y)> { (0, 0), (ZoneLayout.CardSlotWidth, 0) };

        var (x, y) = ZoneLayout.FindFreeSlot(existing, area.Width, area.Height);

        Assert.Equal(0, x, 3);
        Assert.Equal(ZoneLayout.CardSlotHeight, y, 3);
    }

    [Fact]
    public void FindFreeSlot_WhenFull_KeepsPositionInsideArea()
    {
        var area = ZoneLayout.IconArea(244, 236); // 2 列 x 1 行，满
        var existing = new List<(double X, double Y)> { (0, 0), (ZoneLayout.CardSlotWidth, 0) };

        var (x, y) = ZoneLayout.FindFreeSlot(existing, area.Width, area.Height);

        var (cx, cy) = ZoneLayout.ClampPosition(x, y, area.Width, area.Height);
        Assert.Equal(cx, x, 3);
        Assert.Equal(cy, y, 3);
        Assert.True(x <= area.Width - ZoneLayout.CardSlotWidth + 0.01);
        Assert.True(y <= area.Height - ZoneLayout.CardSlotHeight + 0.01);
    }

    [Fact]
    public void ClampPosition_KeepsCardsInsideZone()
    {
        var area = ZoneLayout.IconArea(244, 236);

        var (x, y) = ZoneLayout.ClampPosition(-40, 9999, area.Width, area.Height);

        Assert.Equal(0, x, 3);
        Assert.Equal(Math.Max(0, area.Height - ZoneLayout.CardSlotHeight), y, 3);
    }

    [Fact]
    public void SizeFor_GrowsHeightUntilItemsFit()
    {
        var (width, height) = ZoneLayout.SizeFor(
            count: 8, width: 440, height: 236, maxWidth: 480, maxHeight: 700);

        Assert.Equal(440, width, 3);
        Assert.True(ZoneLayout.Capacity(width, height) >= 8);
        Assert.True(height > 236);
    }

    [Fact]
    public void SizeFor_GrowsWidthWhenHeightIsCapped()
    {
        // 高度只能长到 260（1 行），要装 8 个只能加宽到 8 列
        var (width, height) = ZoneLayout.SizeFor(
            count: 8, width: 244, height: 236, maxWidth: 900, maxHeight: 260);

        Assert.True(ZoneLayout.Capacity(width, height) >= 8);
        Assert.Equal(260, height, 3);
        Assert.True(width > 244);
    }

    [Fact]
    public void SizeFor_NeverShrinksBelowGivenSize()
    {
        var (width, height) = ZoneLayout.SizeFor(
            count: 1, width: 440, height: 356, maxWidth: 480, maxHeight: 700);

        Assert.Equal(440, width, 3);
        Assert.Equal(356, height, 3);
    }

    [Fact]
    public void Arrange_ReturnsDistinctCellsInOrder()
    {
        var area = ZoneLayout.IconArea(440, 356); // 4 列 x 2 行
        var slots = ZoneLayout.Arrange(8, area.Width, area.Height);

        Assert.Equal(8, slots.Count);
        Assert.Equal((0d, 0d), slots[0]);
        Assert.Equal((ZoneLayout.CardSlotWidth * 3, 0d), slots[3]);
        Assert.Equal((0d, ZoneLayout.CardSlotHeight), slots[4]);
        Assert.Equal(8, slots.Distinct().Count());
    }

    // ========== 松手吸附到最近格子 ==========

    [Fact]
    public void NearestCell_RoundsToClosestGridPoint()
    {
        var area = ZoneLayout.IconArea(440, 356); // 4 列 x 2 行

        // 半格偏移以内归左边那一格，超过半格归右边
        Assert.Equal((0d, 0d), ZoneLayout.NearestCell(40, 50, area.Width, area.Height));
        Assert.Equal((ZoneLayout.CardSlotWidth, ZoneLayout.CardSlotHeight),
            ZoneLayout.NearestCell(61, 70, area.Width, area.Height));
    }

    [Fact]
    public void NearestCell_ClampsIntoArea()
    {
        var area = ZoneLayout.IconArea(440, 356);

        var (x, y) = ZoneLayout.NearestCell(9999, -9999, area.Width, area.Height);

        Assert.Equal(ZoneLayout.CardSlotWidth * 3, x, 3);
        Assert.Equal(0, y, 3);
    }

    [Fact]
    public void NearestCell_AlwaysLandsOnGrid()
    {
        var area = ZoneLayout.IconArea(440, 356);

        foreach (var (x, y) in new[] { (3.0, 7.0), (55.0, 61.0), (107.0, 119.0), (401.0, 233.0) })
        {
            var (cx, cy) = ZoneLayout.NearestCell(x, y, area.Width, area.Height);
            Assert.Equal(0, cx % ZoneLayout.CardSlotWidth, 3);
            Assert.Equal(0, cy % ZoneLayout.CardSlotHeight, 3);
        }
    }

    [Fact]
    public void TryNearestFreeCell_SkipsOccupiedCell()
    {
        var area = ZoneLayout.IconArea(440, 356);
        // 目标格（第 2 列第 1 行）已被占，应该让到相邻的空格
        var occupied = new List<(double X, double Y)> { (ZoneLayout.CardSlotWidth, 0) };

        var found = ZoneLayout.TryNearestFreeCell(120, 30, area.Width, area.Height, occupied, out var cell);

        Assert.True(found);
        Assert.NotEqual((ZoneLayout.CardSlotWidth, 0d), cell);
        Assert.Equal(0, cell.X % ZoneLayout.CardSlotWidth, 3);
        Assert.Equal(0, cell.Y % ZoneLayout.CardSlotHeight, 3);
    }

    [Fact]
    public void TryNearestFreeCell_PrefersClosestOne()
    {
        var area = ZoneLayout.IconArea(440, 356);
        var occupied = new List<(double X, double Y)> { (0, 0) };

        // 贴着第 2 列落点，最近的空格就是第 2 列第 1 行
        ZoneLayout.TryNearestFreeCell(ZoneLayout.CardSlotWidth + 6, 4, area.Width, area.Height, occupied, out var cell);

        Assert.Equal((ZoneLayout.CardSlotWidth, 0d), cell);
    }

    [Fact]
    public void TryNearestFreeCell_ReturnsFalse_WhenZoneIsFull()
    {
        var area = ZoneLayout.IconArea(244, 236); // 2 列 x 1 行
        var occupied = new List<(double X, double Y)> { (0, 0), (ZoneLayout.CardSlotWidth, 0) };

        var found = ZoneLayout.TryNearestFreeCell(150, 20, area.Width, area.Height, occupied, out var cell);

        Assert.False(found);
        // 满格时仍给出最近的格点，调用方用它兜底
        Assert.Equal((ZoneLayout.CardSlotWidth, 0d), cell);
    }

    // ========== 分区之间不重叠 ==========

    [Fact]
    public void FindFreeSpot_PutsNewZoneBesideExisting()
    {
        // 世界 1200x900，左上角已有 440x356 的分区
        var occupied = new List<ZoneRect> { new(12, 12, 440, 356) };

        var spot = ZoneLayout.FindFreeSpot(300, 250, occupied, 1200, 900);

        Assert.NotNull(spot);
        var candidate = new ZoneRect(spot!.Value.X, spot.Value.Y, 300, 250);
        Assert.False(ZoneLayout.Overlaps(candidate, occupied));
        // 贴边优先：要么紧贴在右边，要么紧贴在下面
        var rightOfZone = Math.Abs(candidate.X - (12 + 440 + ZoneLayout.ZoneGap)) < 0.5;
        var belowZone = Math.Abs(candidate.Y - (12 + 356 + ZoneLayout.ZoneGap)) < 0.5;
        Assert.True(rightOfZone || belowZone, $"期望贴边，实际 ({candidate.X},{candidate.Y})");
    }

    [Fact]
    public void FindFreeSpot_ReturnsNull_WhenWorldIsFull()
    {
        var occupied = new List<ZoneRect> { new(0, 0, 500, 400) };

        Assert.Null(ZoneLayout.FindFreeSpot(300, 250, occupied, 500, 400));
    }

    [Fact]
    public void Overlaps_TreatsGapAsConflict()
    {
        var existing = new List<ZoneRect> { new(0, 0, 200, 200) };

        // 间距只有 6px，小于 ZoneGap，算冲突
        Assert.True(ZoneLayout.Overlaps(new ZoneRect(206, 0, 100, 100), existing));
        // 间距刚好 12px，不冲突
        Assert.False(ZoneLayout.Overlaps(new ZoneRect(212, 0, 100, 100), existing));
    }

    [Fact]
    public void ResolveMove_PushesTargetOutOfNeighbour()
    {
        var others = new List<ZoneRect> { new(12, 12, 440, 356) };
        var target = new ZoneRect(100, 100, 300, 250);   // 正压在邻居身上

        var resolved = ZoneLayout.ResolveMove(target, others, 1200, 900);

        Assert.NotNull(resolved);
        Assert.False(ZoneLayout.Overlaps(resolved!.Value, others));
    }

    [Fact]
    public void ResolveMove_ReturnsNull_WhenOnlyEscapeIsOutOfWorld()
    {
        // 分区占满世界，目标夹在中间，四个方向推开都会出界
        var others = new List<ZoneRect> { new(0, 0, 600, 600) };

        Assert.Null(ZoneLayout.ResolveMove(new ZoneRect(100, 100, 200, 200), others, 600, 600));
    }

    // ========== 拖角缩放 ==========

    [Fact]
    public void ResizeBy_EastStopsBeforeRightNeighbour()
    {
        var others = new List<ZoneRect> { new(300, 12, 200, 200) };
        var start = new ZoneRect(12, 12, 200, 200);

        // 拖东边 200px：邻居左缘 300 - 缝 12 = 288 是右缘上限 → 宽 276
        var rect = ZoneLayout.ResizeBy(
            start, 200, 0, west: false, north: false, east: true, south: false,
            others, 1200, 900);

        Assert.Equal(12, rect.X, 3);
        Assert.Equal(276, rect.Width, 3);
    }

    [Fact]
    public void ResizeBy_SouthStopsBeforeLowerNeighbour()
    {
        var others = new List<ZoneRect> { new(12, 300, 200, 200) };
        var start = new ZoneRect(12, 12, 200, 200);

        var rect = ZoneLayout.ResizeBy(
            start, 0, 200, west: false, north: false, east: false, south: true,
            others, 1200, 900);

        Assert.Equal(12, rect.Y, 3);
        Assert.Equal(276, rect.Height, 3);
    }

    [Fact]
    public void ResizeBy_IgnoresNeighbourOnTheOtherSide()
    {
        // 邻居在左边，不该限制右边能长多宽
        var others = new List<ZoneRect> { new(0, 12, 100, 200) };
        var start = new ZoneRect(112, 12, 100, 100);

        var rect = ZoneLayout.ResizeBy(
            start, 1200, 0, west: false, north: false, east: true, south: false,
            others, 1200, 900);

        // 右缘被世界边界收在 1200
        Assert.Equal(1088, rect.Width, 3);
    }

    [Fact]
    public void ResizeBy_WestMovesLeftEdgeAndKeepsRightFixed()
    {
        var start = new ZoneRect(200, 12, 200, 200);

        var rect = ZoneLayout.ResizeBy(
            start, -50, 0, west: true, north: false, east: false, south: false,
            Array.Empty<ZoneRect>(), 1200, 900);

        Assert.Equal(150, rect.X, 3);
        Assert.Equal(250, rect.Width, 3);   // 右缘仍是 400
    }

    [Fact]
    public void ResizeBy_NorthStopsAtWorldTop()
    {
        var start = new ZoneRect(200, 50, 200, 200);

        var rect = ZoneLayout.ResizeBy(
            start, 0, -300, west: false, north: true, east: false, south: false,
            Array.Empty<ZoneRect>(), 1200, 900);

        Assert.Equal(0, rect.Y, 3);
        Assert.Equal(250, rect.Height, 3);  // 底边仍是 250
    }

    [Fact]
    public void ResizeBy_ClampsToMinimumSize()
    {
        var start = new ZoneRect(200, 100, 200, 200);

        var rect = ZoneLayout.ResizeBy(
            start, -500, 0, west: false, north: false, east: true, south: false,
            Array.Empty<ZoneRect>(), 1200, 900);

        Assert.Equal(200, rect.X, 3);
        Assert.Equal(Zone.MinWidth, rect.Width, 3);
    }

    [Fact]
    public void ResizeBy_ShrinkingNeverStalls()
    {
        // 回归「分区大小改不了」：曾经把「上限」当结果，第一次拖动就撑到世界边缘后锁死。
        // 现在连续缩小必须每次都真的变小。
        var rect = new ZoneRect(12, 12, 400, 300);
        var others = Array.Empty<ZoneRect>();

        var a = ZoneLayout.ResizeBy(rect, -80, 0, false, false, true, false, others, 1200, 900);
        Assert.Equal(320, a.Width, 3);

        var b = ZoneLayout.ResizeBy(a, -80, 0, false, false, true, false, others, 1200, 900);
        Assert.Equal(240, b.Width, 3);

        var c = ZoneLayout.ResizeBy(b, -80, 0, false, false, true, false, others, 1200, 900);
        Assert.Equal(160, c.Width, 3);
    }
}
