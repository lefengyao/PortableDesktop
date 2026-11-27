using PortableDesktop.Models;
using System.IO;
using System.Text.Json;

namespace PortableDesktop.Services;

public class JsonStorageService
{
    private readonly string _basePath;
    private readonly string _itemsPath;
    private readonly string _settingsPath;
    private readonly string _zonesPath;

    private static readonly JsonSerializerOptions Options = new()
    {
        WriteIndented = true
    };

    public JsonStorageService(string basePath)
    {
        _basePath = basePath;
        Directory.CreateDirectory(_basePath);
        _itemsPath = Path.Combine(_basePath, "items.json");
        _settingsPath = Path.Combine(_basePath, "settings.json");
        _zonesPath = Path.Combine(_basePath, "zones.json");
    }

    public string BasePath => _basePath;

    public List<DesktopItem> LoadItems() => Load<List<DesktopItem>>(_itemsPath) ?? new List<DesktopItem>();

    public void SaveItems(List<DesktopItem> items) => Save(_itemsPath, items);

    public AppSettings LoadSettings() => Load<AppSettings>(_settingsPath) ?? new AppSettings();

    public void SaveSettings(AppSettings settings) => Save(_settingsPath, settings);

    /// <summary>分区布局。旧版本没有这个文件，读不到就当空列表处理。</summary>
    public List<Zone> LoadZones() => Load<List<Zone>>(_zonesPath) ?? new List<Zone>();

    public void SaveZones(List<Zone> zones) => Save(_zonesPath, zones);

    private static T? Load<T>(string path) where T : class
    {
        if (!File.Exists(path))
            return null;

        try
        {
            var json = File.ReadAllText(path);
            if (string.IsNullOrWhiteSpace(json))
                return null;

            return JsonSerializer.Deserialize<T>(json, Options);
        }
        catch (JsonException)
        {
            // 文件损坏：退回默认值，别让程序起不来
            return null;
        }
        catch (IOException)
        {
            return null;
        }
    }

    /// <summary>
    /// 先写临时文件再替换，避免写到一半断电/被杀进程把用户数据写成半截 JSON。
    /// </summary>
    private static void Save<T>(string path, T value)
    {
        var json = JsonSerializer.Serialize(value, Options);
        WriteAtomic(path, json);
    }

    private static void WriteAtomic(string path, string content)
    {
        var temp = path + ".tmp";

        try
        {
            File.WriteAllText(temp, content);

            if (File.Exists(path))
                File.Replace(temp, path, null);
            else
                File.Move(temp, path);
        }
        catch (IOException)
        {
            // File.Replace 在某些文件系统/杀软占用下会失败，退化成直接写，至少不丢这次修改
            File.WriteAllText(path, content);
            TryDelete(temp);
        }
        catch (UnauthorizedAccessException)
        {
            File.WriteAllText(path, content);
            TryDelete(temp);
        }
    }

    private static void TryDelete(string path)
    {
        try
        {
            if (File.Exists(path))
                File.Delete(path);
        }
        catch (IOException)
        {
            // 清理失败无所谓，下次会覆盖
        }
    }
}
