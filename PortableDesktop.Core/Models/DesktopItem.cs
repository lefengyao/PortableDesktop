namespace PortableDesktop.Models;

public class DesktopItem
{
    public string Id { get; set; } = Guid.NewGuid().ToString("N");
    public string Name { get; set; } = string.Empty;
    public string TargetPath { get; set; } = string.Empty;
    public string IconPath { get; set; } = string.Empty;
    public int IconIndex { get; set; }

    /// <summary>
    /// 所属分区。null = 未分区（经典图标模式下所有条目都是 null）。
    /// 为 null 时 X/Y 也无意义；进入分区模式时由 UI 归位到第一个分区。
    /// </summary>
    public string? ZoneId { get; set; }

    /// <summary>在分区图标画布内的自由坐标（DIP）。null 表示还没摆过位置。</summary>
    public double? X { get; set; }

    public double? Y { get; set; }
}
