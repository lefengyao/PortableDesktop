using PortableDesktop.Models;
using PortableDesktop.Services;
using Xunit;

namespace PortableDesktop.Tests.Services;

public class JsonStorageServiceTests
{
    private readonly string _testDir = Path.Combine(Path.GetTempPath(), "PDT_" + Guid.NewGuid());

    public JsonStorageServiceTests()
    {
        Directory.CreateDirectory(_testDir);
    }

    [Fact]
    public void LoadItems_ReturnsEmptyList_WhenFileMissing()
    {
        var service = new JsonStorageService(_testDir);
        var items = service.LoadItems();
        Assert.Empty(items);
    }

    [Fact]
    public void SaveItems_AndLoadItems_PreservesData()
    {
        var service = new JsonStorageService(_testDir);
        var items = new List<DesktopItem>
        {
            new DesktopItem { Name = "Notepad", TargetPath = "notepad.exe" }
        };

        service.SaveItems(items);
        var loaded = service.LoadItems();

        Assert.Single(loaded);
        Assert.Equal("Notepad", loaded[0].Name);
        Assert.Equal("notepad.exe", loaded[0].TargetPath);
    }

    [Fact]
    public void LoadSettings_ReturnsDefaults_WhenFileMissing()
    {
        var service = new JsonStorageService(_testDir);
        var settings = service.LoadSettings();
        Assert.Equal("Light", settings.Theme);
        Assert.Equal(500, settings.MainWindowWidth);
        Assert.False(settings.ZonesEnabled);
    }

    [Fact]
    public void LoadItems_AcceptsLegacyFileWithoutZoneFields()
    {
        // 1.1.x 写的 items.json 没有 ZoneId/X/Y，升级后必须还能正常读出来
        File.WriteAllText(Path.Combine(_testDir, "items.json"),
            """[{"Id":"a1","Name":"记事本","TargetPath":"notepad.exe","IconPath":"notepad.exe","IconIndex":0}]""");

        var service = new JsonStorageService(_testDir);
        var item = Assert.Single(service.LoadItems());

        Assert.Equal("记事本", item.Name);
        Assert.Null(item.ZoneId);
        Assert.Null(item.X);
        Assert.Null(item.Y);
    }

    [Fact]
    public void LoadSettings_AcceptsLegacyFileWithoutZonesEnabled()
    {
        File.WriteAllText(Path.Combine(_testDir, "settings.json"),
            """{"MainWindowLeft":10,"MainWindowTop":20,"MainWindowWidth":500,"MainWindowHeight":700,"Theme":"Pink"}""");

        var settings = new JsonStorageService(_testDir).LoadSettings();

        Assert.Equal("Pink", settings.Theme);
        Assert.False(settings.ZonesEnabled);
    }

    [Fact]
    public void SaveZones_AndLoadZones_RoundTrips()
    {
        var service = new JsonStorageService(_testDir);
        service.SaveZones(new List<Zone> { new() { Id = "z1", Name = "工作", X = 12, Y = 24, Width = 300, Height = 260 } });

        var zone = Assert.Single(new JsonStorageService(_testDir).LoadZones());
        Assert.Equal("工作", zone.Name);
        Assert.Equal(12, zone.X, 3);
        Assert.Equal(260, zone.Height, 3);
    }

    [Fact]
    public void LoadZones_ReturnsEmptyList_WhenFileMissingOrBroken()
    {
        var service = new JsonStorageService(_testDir);
        Assert.Empty(service.LoadZones());

        File.WriteAllText(Path.Combine(_testDir, "zones.json"), "{ 这不是合法 JSON");
        Assert.Empty(new JsonStorageService(_testDir).LoadZones());
    }
}
