using PortableDesktop.Models;
using System.IO;

namespace PortableDesktop.Services;

public class DesktopItemService
{
    private readonly JsonStorageService _storage;
    private readonly ShortcutParserService _shortcutParser;
    private List<DesktopItem> _items;

    public DesktopItemService(JsonStorageService storage, ShortcutParserService shortcutParser)
    {
        _storage = storage;
        _shortcutParser = shortcutParser;
        _items = storage.LoadItems();
    }

    public IReadOnlyList<DesktopItem> GetItems() => _items;

    public DesktopItem? Find(string id) => _items.FirstOrDefault(i => i.Id == id);

    public bool AddFromPath(string path) => TryAdd(path) != null;

    /// <summary>
    /// 添加一个文件/快捷方式。重复（目标路径相同）或解析失败返回 null，
    /// 调用方拿到返回的实例才能立刻决定它落在哪个分区。
    /// </summary>
    public DesktopItem? TryAdd(string path)
    {
        if (string.IsNullOrWhiteSpace(path))
            return null;

        if (_items.Any(i => string.Equals(i.TargetPath, path, StringComparison.OrdinalIgnoreCase)))
            return null;

        DesktopItem? item;
        if (path.EndsWith(".lnk", StringComparison.OrdinalIgnoreCase))
        {
            item = _shortcutParser.Parse(path);
            if (item == null)
                return null;
        }
        else
        {
            item = new DesktopItem
            {
                Name = Path.GetFileNameWithoutExtension(path),
                TargetPath = path,
                IconPath = path
            };
        }

        _items.Add(item);
        _storage.SaveItems(_items);
        return item;
    }

    public bool RemoveItem(string id)
    {
        var item = _items.FirstOrDefault(i => i.Id == id);
        if (item == null)
            return false;

        _items.Remove(item);
        _storage.SaveItems(_items);
        return true;
    }

    /// <summary>
    /// 把条目落到某个分区的指定坐标。save=false 用于批量归位的场景
    /// （一次布局几十个图标不该产生几十次磁盘写入），批量结束后调用 <see cref="Save"/>。
    /// </summary>
    public bool AssignToZone(string id, string zoneId, double x, double y, bool save = true)
    {
        var item = _items.FirstOrDefault(i => i.Id == id);
        if (item == null)
            return false;

        item.ZoneId = zoneId;
        item.X = Math.Round(x, 1);
        item.Y = Math.Round(y, 1);

        if (save)
            _storage.SaveItems(_items);

        return true;
    }

    /// <summary>清空某分区的归属（删分区时用），它们会回到「未分区」。</summary>
    public int ReleaseZone(string zoneId)
    {
        var affected = _items.Where(i => string.Equals(i.ZoneId, zoneId, StringComparison.Ordinal)).ToList();
        foreach (var item in affected)
        {
            item.ZoneId = null;
            item.X = null;
            item.Y = null;
        }

        if (affected.Count > 0)
            _storage.SaveItems(_items);

        return affected.Count;
    }

    public void Save() => _storage.SaveItems(_items);

    /// <summary>
    /// 按给定 id 顺序重排（经典图标网格拖动换位后调用）。
    /// 不在列表里的 id 忽略；顺序里没提到的条目按原顺序补在末尾 —— 防御性兜底，
    /// 避免因为一次异常调用把图标丢掉。
    /// </summary>
    public void SetOrder(IReadOnlyList<string> orderedIds, bool save = true)
    {
        if (orderedIds.Count == 0)
            return;

        var remaining = _items.ToDictionary(i => i.Id);
        var ordered = new List<DesktopItem>(_items.Count);

        foreach (var id in orderedIds)
        {
            if (remaining.Remove(id, out var item))
                ordered.Add(item);
        }

        ordered.AddRange(_items.Where(i => remaining.ContainsKey(i.Id)));

        if (ordered.Count != _items.Count)
            return;

        var unchanged = ordered.Select(i => i.Id).SequenceEqual(_items.Select(i => i.Id));
        _items = ordered;

        if (!unchanged && save)
            _storage.SaveItems(_items);
    }
}
