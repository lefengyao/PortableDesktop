namespace PortableDesktop.Models;

public class AppSettings
{
    public double MainWindowLeft { get; set; } = 100;
    public double MainWindowTop { get; set; } = 100;
    public double MainWindowWidth { get; set; } = 500;
    public double MainWindowHeight { get; set; } = 700;
    public string Theme { get; set; } = "Light";

    /// <summary>是否启用内容分区模式（可选，默认关闭，保持经典图标网格）。</summary>
    public bool ZonesEnabled { get; set; }
}
