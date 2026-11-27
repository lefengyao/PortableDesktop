using System.Text.Json;

namespace Cubit.Apps.PortableDesktop;

/// <summary>
/// 实践版自己的界面状态：主题、视图模式。
///
/// 刻意不写旧版的 settings.json —— 那是正式版的权威数据，实验版任何情况下都不能碰。
/// 这份状态存在独立目录（默认 %LOCALAPPDATA%\PortableDesktop.Cubit\state.json），
/// 删掉即回到"跟旧版设置走"的初始行为。
/// </summary>
internal sealed class PortState
{
    private static readonly JsonSerializerOptions Options = new() { WriteIndented = true };

    private readonly string _path;

    private PortState(string path)
    {
        _path = path;
    }

    /// <summary>用户上次选的主题；null 表示没选过，按旧版设置走。</summary>
    public string? Theme { get; set; }

    /// <summary>用户上次的视图模式；null 表示没切过，按旧版 settings.ZonesEnabled 走。</summary>
    public bool? ZoneMode { get; set; }

    public string FilePath => _path;

    /// <summary>--no-state 传空路径：读不到也不写，等同"每次都是第一次运行"。</summary>
    public bool Enabled => _path.Length > 0;

    /// <summary>
    /// 默认落在 LocalApplicationData 下；探针用环境变量指到临时目录，
    /// 否则一次探针就会把真实用户的主题记忆改掉。
    /// </summary>
    public static string DefaultPath()
    {
        var overridden = Environment.GetEnvironmentVariable("PORTABLE_DESKTOP_CUBIT_STATE");
        if (!string.IsNullOrWhiteSpace(overridden))
        {
            return System.IO.Path.GetFullPath(overridden.Trim());
        }

        return System.IO.Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "PortableDesktop.Cubit",
            "state.json");
    }

    public static PortState Load(string path)
    {
        var state = new PortState(path);
        if (!state.Enabled || !File.Exists(path))
        {
            return state;
        }

        try
        {
            var json = File.ReadAllText(path);
            if (string.IsNullOrWhiteSpace(json))
            {
                return state;
            }

            var stored = JsonSerializer.Deserialize<StoredPortState>(json, Options);
            if (stored is null)
            {
                return state;
            }

            state.Theme = string.IsNullOrWhiteSpace(stored.Theme) ? null : stored.Theme;
            state.ZoneMode = stored.ZoneMode;
        }
        catch (Exception exception) when (exception is JsonException or IOException or UnauthorizedAccessException)
        {
            // 文件坏了就当没有：界面回到默认，绝不能因为一个状态文件起不来
            Console.WriteLine($"[state] 读取失败，按默认处理：{exception.GetType().Name}");
        }

        return state;
    }

    /// <summary>
    /// 先写临时文件再替换，避免被杀进程时留下半截 JSON。
    /// 写失败只记一行日志——状态记忆不是核心功能，不能因此影响界面。
    /// </summary>
    public void Save()
    {
        if (!Enabled)
        {
            return;
        }

        try
        {
            var directory = System.IO.Path.GetDirectoryName(_path);
            if (!string.IsNullOrEmpty(directory))
            {
                Directory.CreateDirectory(directory);
            }

            var payload = JsonSerializer.Serialize(
                new StoredPortState { Theme = Theme, ZoneMode = ZoneMode },
                Options);

            var temp = _path + ".tmp";
            File.WriteAllText(temp, payload);
            File.Move(temp, _path, overwrite: true);
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            Console.WriteLine($"[state] 写入失败：{exception.GetType().Name} {exception.Message}");
        }
    }

    private sealed class StoredPortState
    {
        public string? Theme { get; set; }

        public bool? ZoneMode { get; set; }
    }
}
