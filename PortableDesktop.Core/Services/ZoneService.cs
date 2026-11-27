using PortableDesktop.Models;

namespace PortableDesktop.Services;

/// <summary>
/// 分区集合的增删改与持久化。分区坐标/尺寸的合法性收敛在这里统一做，
/// UI 只管拖动与绘制，不负责数据校验。
/// </summary>
public class ZoneService
{
    private readonly JsonStorageService _storage;
    private readonly List<Zone> _zones;

    public ZoneService(JsonStorageService storage)
    {
        _storage = storage;
        _zones = storage.LoadZones();
        Sanitize();
    }

    public IReadOnlyList<Zone> GetZones() => _zones;

    public Zone? Find(string? id) =>
        string.IsNullOrEmpty(id)
            ? null
            : _zones.FirstOrDefault(z => string.Equals(z.Id, id, StringComparison.Ordinal));

    public Zone Create(string? name, double x, double y, double? width = null, double? height = null)
    {
        var zone = new Zone
        {
            Name = string.IsNullOrWhiteSpace(name) ? NextName() : name.Trim(),
            X = x,
            Y = y,
            Width = width ?? Zone.DefaultWidth,
            Height = height ?? Zone.DefaultHeight
        };
        zone.ClampSize();

        _zones.Add(zone);
        Save();
        return zone;
    }

    public bool Remove(string id)
    {
        var zone = Find(id);
        if (zone == null)
            return false;

        _zones.Remove(zone);
        Save();
        return true;
    }

    public bool Rename(string id, string name)
    {
        var zone = Find(id);
        if (zone == null || string.IsNullOrWhiteSpace(name))
            return false;

        zone.Name = name.Trim();
        Save();
        return true;
    }

    public bool UpdateGeometry(string id, double x, double y, double width, double height)
    {
        var zone = Find(id);
        if (zone == null)
            return false;

        zone.X = x;
        zone.Y = y;
        zone.Width = width;
        zone.Height = height;
        zone.ClampSize();
        Save();
        return true;
    }

    /// <summary>「分区 1 / 分区 2 …」：取现有最大序号 +1，避免重名。</summary>
    public string NextName()
    {
        var max = 0;
        foreach (var zone in _zones)
        {
            var name = zone.Name?.Trim() ?? string.Empty;
            if (!name.StartsWith("分区 ", StringComparison.Ordinal))
                continue;

            if (int.TryParse(name[3..], out var n) && n > max)
                max = n;
        }

        return $"分区 {max + 1}";
    }

    public void Save() => _storage.SaveZones(_zones);

    /// <summary>
    /// 读盘后的一次性清理：去重 Id、补名字、收敛尺寸。
    /// 手改过 zones.json 或历史数据字段缺失时，保证 UI 拿到的都是能画出来的数据。
    /// </summary>
    private void Sanitize()
    {
        var seen = new HashSet<string>(StringComparer.Ordinal);
        for (var i = _zones.Count - 1; i >= 0; i--)
        {
            var zone = _zones[i];
            if (zone == null || string.IsNullOrWhiteSpace(zone.Id) || !seen.Add(zone.Id))
            {
                _zones.RemoveAt(i);
                continue;
            }

            if (string.IsNullOrWhiteSpace(zone.Name))
                zone.Name = $"分区 {i + 1}";

            zone.ClampSize();
        }
    }

    /// <summary>
    /// 让条目与分区的归属关系自洽：分区已不存在的条目一律回到「未分区」，
    /// 由 UI 在进入分区模式时重新安置，避免出现"数据有归属但界面上找不到"的幽灵条目。
    /// </summary>
    public static int NormalizeItems(IReadOnlyList<DesktopItem> items, IReadOnlyList<Zone> zones)
    {
        var ids = zones.Select(z => z.Id).ToHashSet(StringComparer.Ordinal);
        var cleared = 0;

        foreach (var item in items)
        {
            if (item.ZoneId == null || ids.Contains(item.ZoneId))
                continue;

            item.ZoneId = null;
            item.X = null;
            item.Y = null;
            cleared++;
        }

        return cleared;
    }
}
