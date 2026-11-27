namespace PortableDesktop.Models;

/// <summary>
/// 经典图标网格（ItemsControl + WrapPanel）的槽位度量，以及「鼠标落在第几格」的换算。
/// 纯函数、无 UI 依赖，方便单测。
///
/// 尺寸契约必须与 Controls/ItemCard.xaml 一致：卡片 98×110，外边距 5 → 槽位 108×120。
/// 改卡片尺寸就要同步这里，否则拖动时的吸附位置会整体偏掉。
/// </summary>
public static class IconGridLayout
{
    public const double CardWidth = 98;
    public const double CardHeight = 110;
    public const double CardMargin = 5;

    public const double SlotWidth = CardWidth + CardMargin * 2;
    public const double SlotHeight = CardHeight + CardMargin * 2;

    /// <summary>一行能放几张卡片。容差 0.5px 用来吃掉 WrapPanel 的浮点舍入。</summary>
    public static int Columns(double panelWidth) =>
        Math.Max(1, (int)Math.Floor((panelWidth + 0.5) / SlotWidth));

    /// <summary>
    /// 面板坐标 → 最近格子的序号（0 起、行优先）。
    /// <paramref name="x"/>/<paramref name="y"/> 传卡片中心：四舍五入到最近一格，
    /// 所以拖动时只要过格线一半就换位，和桌面图标的直觉一致。
    /// </summary>
    public static int IndexAt(double x, double y, double panelWidth, int count)
    {
        if (count <= 0)
            return 0;

        var columns = Columns(panelWidth);

        var col = (int)Math.Round((x - SlotWidth / 2) / SlotWidth);
        var row = (int)Math.Round((y - SlotHeight / 2) / SlotHeight);

        col = Math.Clamp(col, 0, columns - 1);
        row = Math.Max(0, row);

        return Math.Clamp(row * columns + col, 0, count - 1);
    }

    /// <summary>第 index 格左上角（卡片本体左上角，已含 5px 外边距）在面板内的坐标。</summary>
    public static (double X, double Y) SlotOrigin(int index, double panelWidth)
    {
        if (index < 0)
            index = 0;

        var columns = Columns(panelWidth);
        return (index % columns * SlotWidth + CardMargin,
                index / columns * SlotHeight + CardMargin);
    }

    /// <summary>
    /// 把列表里 <paramref name="a"/>、<paramref name="b"/> 两项互换需要执行的 Move 步骤。
    ///
    /// <see cref="System.Collections.ObjectModel.ObservableCollection{T}"/> 没有 Swap，
    /// 也不能用两次索引赋值（会触发 Replace，WPF 重建容器、拖动中的卡片引用失效）。
    /// 只能靠 Move：先把 a 搬到 b，原本在 b 的那项会落到 a 的来路上，再把它搬回 a。
    /// 返回空数组表示无需操作（相邻时第一步已经是完整的交换）。
    /// </summary>
    public static (int From, int To)[] SwapSteps(int a, int b)
    {
        if (a == b)
            return [];

        // 相邻时 Move(a, b) 已经完成交换，不必再补一步
        var partner = b + (a > b ? 1 : -1);
        return partner == a
            ? [(a, b)]
            : [(a, b), (partner, a)];
    }
}
