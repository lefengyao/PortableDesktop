using PortableDesktop.Models;
using Xunit;

namespace PortableDesktop.Tests.Models;

public class IconGridLayoutTests
{
    // 216 宽 = 正好两列（108 x 2），方便手算期望值
    private const double TwoColumns = 216;

    [Theory]
    [InlineData(0, 1)]
    [InlineData(107, 1)]
    [InlineData(108, 1)]
    [InlineData(215, 1)]
    [InlineData(216, 2)]
    [InlineData(323, 2)]
    [InlineData(324, 3)]
    [InlineData(431, 3)]
    [InlineData(432, 4)]
    public void Columns_MatchesWrapPanelSlotCount(double width, int expected)
    {
        Assert.Equal(expected, IconGridLayout.Columns(width));
    }

    [Fact]
    public void SlotWidth_MatchesCardPlusMargin()
    {
        Assert.Equal(108, IconGridLayout.SlotWidth, 3);
        Assert.Equal(120, IconGridLayout.SlotHeight, 3);
    }

    [Fact]
    public void IndexAt_MapsCellCentersToReadingOrder()
    {
        Assert.Equal(0, IconGridLayout.IndexAt(54, 60, TwoColumns, 6));
        Assert.Equal(1, IconGridLayout.IndexAt(162, 60, TwoColumns, 6));
        Assert.Equal(2, IconGridLayout.IndexAt(54, 180, TwoColumns, 6));
        Assert.Equal(3, IconGridLayout.IndexAt(162, 180, TwoColumns, 6));
    }

    [Fact]
    public void IndexAt_SwitchesAfterHalfCell()
    {
        // 中心从 54 往右移过半格（54 + 54 = 108）才换位，和桌面图标的直觉一致
        Assert.Equal(0, IconGridLayout.IndexAt(100, 60, TwoColumns, 6));
        Assert.Equal(1, IconGridLayout.IndexAt(110, 60, TwoColumns, 6));

        // 纵向同理：60 越过 120 之后进入第二行
        Assert.Equal(0, IconGridLayout.IndexAt(54, 115, TwoColumns, 6));
        Assert.Equal(2, IconGridLayout.IndexAt(54, 125, TwoColumns, 6));
    }

    [Fact]
    public void IndexAt_ClampsToExistingItems()
    {
        // 只有两个图标时拖到第四格，应该落到末尾而不是算出一个越界索引
        Assert.Equal(1, IconGridLayout.IndexAt(162, 180, TwoColumns, 2));
        // 拖到面板外面也不会越界
        Assert.Equal(0, IconGridLayout.IndexAt(-400, -400, TwoColumns, 4));
        Assert.Equal(3, IconGridLayout.IndexAt(4000, 4000, TwoColumns, 4));
    }

    [Fact]
    public void IndexAt_EmptyListReturnsZero()
    {
        Assert.Equal(0, IconGridLayout.IndexAt(120, 120, TwoColumns, 0));
    }

    [Fact]
    public void SlotOrigin_IncludesCardMargin()
    {
        var (x0, y0) = IconGridLayout.SlotOrigin(0, TwoColumns);
        var (x1, y1) = IconGridLayout.SlotOrigin(1, TwoColumns);
        var (x2, y2) = IconGridLayout.SlotOrigin(2, TwoColumns);

        Assert.Equal(5, x0, 3);
        Assert.Equal(5, y0, 3);

        Assert.Equal(113, x1, 3);
        Assert.Equal(5, y1, 3);

        Assert.Equal(5, x2, 3);
        Assert.Equal(125, y2, 3);
    }

    [Fact]
    public void SlotOrigin_MatchesIndexAtRoundTrip()
    {
        // 每一格的中心点，反算回来必须还是这一格
        for (var index = 0; index < 6; index++)
        {
            var (x, y) = IconGridLayout.SlotOrigin(index, TwoColumns);
            var centerX = x + IconGridLayout.CardWidth / 2;
            var centerY = y + IconGridLayout.CardHeight / 2;

            Assert.Equal(index, IconGridLayout.IndexAt(centerX, centerY, TwoColumns, 6));
        }
    }

    // ========== 互换（不是插入） ==========

    /// <summary>按 ObservableCollection.Move 的语义应用一步：取出再插到目标位置。</summary>
    private static void ApplyMove(List<string> list, (int From, int To) step)
    {
        var item = list[step.From];
        list.RemoveAt(step.From);
        list.Insert(step.To, item);
    }

    private static List<string> SwapBy(List<string> source, int a, int b)
    {
        var list = new List<string>(source);
        foreach (var step in IconGridLayout.SwapSteps(a, b))
            ApplyMove(list, step);

        return list;
    }

    [Theory]
    [InlineData(0, 1)]
    [InlineData(1, 0)]
    [InlineData(0, 2)]
    [InlineData(2, 0)]
    [InlineData(1, 3)]
    [InlineData(3, 1)]
    [InlineData(0, 5)]
    [InlineData(5, 0)]
    public void SwapSteps_OnlyTouchesTheTwoItems(int a, int b)
    {
        var start = new List<string> { "A", "B", "C", "D", "E", "F" };
        var result = SwapBy(start, a, b);

        // 目标位置就是对方原来那一枚
        Assert.Equal(start[b], result[a]);
        Assert.Equal(start[a], result[b]);

        // 除了 a、b 两个位置，其余位置一个都不能动 —— 这正是「互换」与「插入」的区别
        for (var i = 0; i < start.Count; i++)
        {
            if (i == a || i == b)
                continue;

            Assert.Equal(start[i], result[i]);
        }
    }

    [Theory]
    [InlineData(0, 0)]
    [InlineData(3, 3)]
    public void SwapSteps_SameIndexIsNoOp(int a, int b)
    {
        Assert.Empty(IconGridLayout.SwapSteps(a, b));
    }

    [Fact]
    public void SwapSteps_AdjacentNeedsOnlyOneMove()
    {
        // 相邻时一次 Move 就已经是交换，多补一步会把对方甩到别处
        Assert.Single(IconGridLayout.SwapSteps(1, 2));
        Assert.Single(IconGridLayout.SwapSteps(2, 1));
    }
}
