using PortableDesktop.Models;

namespace Cubit.Apps.PortableDesktop;

/// <summary>
/// 实践版可选的主题清单。
///
/// 旧版 `ThemeCatalog` 只有四套、且每套都对应一个 XAML 资源字典；本版多出的「深色」
/// 在旧版里没有对应文件，所以**不能**直接往共享的 `ThemeCatalog` 里加
/// （旧版 WPF 会去找 `DarkTheme.xaml`，找不到就崩）。清单放在这一层，
/// 共享模型保持原样。`probes/theme-check.py` 会跳过深色，并核对它没有漏键。
/// </summary>
internal static class PortThemes
{
    public const string DarkId = "Dark";

    /// <summary>
    /// 选单顺序：与旧版下拉框逐项一致（浅色、粉色、毛玻璃、护眼绿），
    /// 本版新增的深色排在最后——老用户不会因为多了两项而找不到原来那套。
    /// </summary>
    public static IReadOnlyList<ThemeInfo> All { get; } =
    [
        new ThemeInfo("Light", "浅色"),
        new ThemeInfo("Pink", "粉色"),
        new ThemeInfo("Acrylic", "毛玻璃"),
        new ThemeInfo("Green", "护眼绿"),
        new ThemeInfo(DarkId, "深色"),
    ];

    /// <summary>主题按钮上的四个角：旧版那四套（深色放到正中间，一眼能看出多了什么）。</summary>
    public static IReadOnlyList<ThemeInfo> Corners { get; } =
    [
        new ThemeInfo("Light", "浅色"),
        new ThemeInfo("Pink", "粉色"),
        new ThemeInfo("Acrylic", "毛玻璃"),
        new ThemeInfo("Green", "护眼绿"),
    ];

    public static string DisplayName(string? id) =>
        All.FirstOrDefault(t => string.Equals(t.Id, id, StringComparison.OrdinalIgnoreCase))?.DisplayName
        ?? All[0].DisplayName;
}
