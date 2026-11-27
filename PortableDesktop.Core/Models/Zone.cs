namespace PortableDesktop.Models;

/// <summary>
/// 一个内容分区（可选模式）。坐标与尺寸都是相对工作区画布的 DIP，随 zones.json 持久化。
/// 这里只放数据与自身边界收敛，「能否拖动 / 拖到哪」由 UI 层负责。
/// </summary>
public class Zone
{
    public const double DefaultWidth = 244;
    public const double DefaultHeight = 236;
    public const double MinWidth = 148;
    public const double MinHeight = 132;

    public string Id { get; set; } = Guid.NewGuid().ToString("N");
    public string Name { get; set; } = "分区";
    public double X { get; set; }
    public double Y { get; set; }
    public double Width { get; set; } = DefaultWidth;
    public double Height { get; set; } = DefaultHeight;

    /// <summary>把尺寸收敛到合法范围（手改 JSON、旧版本数据都可能越界）。</summary>
    public void ClampSize()
    {
        if (!double.IsFinite(Width) || Width < MinWidth)
            Width = Math.Max(DefaultWidth, MinWidth);
        if (!double.IsFinite(Height) || Height < MinHeight)
            Height = Math.Max(DefaultHeight, MinHeight);

        if (!double.IsFinite(X)) X = 0;
        if (!double.IsFinite(Y)) Y = 0;

        Width = Math.Round(Width, 1);
        Height = Math.Round(Height, 1);
        X = Math.Round(X, 1);
        Y = Math.Round(Y, 1);
    }
}
