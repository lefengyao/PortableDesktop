using PortableDesktop.Models;
using PortableDesktop.Services;
using Xunit;

namespace PortableDesktop.Tests.Services;

public class DesktopItemServiceTests
{
    private readonly string _testDir = Path.Combine(Path.GetTempPath(), "PDT_Svc_" + Guid.NewGuid());

    [Fact]
    public void AddFromExecutable_AddsItemWithCorrectTarget()
    {
        var storage = new JsonStorageService(_testDir);
        var service = new DesktopItemService(storage, new ShortcutParserService());
        var path = Path.Combine(_testDir, "app.exe");
        File.WriteAllText(path, "fake");

        service.AddFromPath(path);
        var items = service.GetItems();

        Assert.Single(items);
        Assert.Equal(path, items[0].TargetPath);
        Assert.Equal("app", items[0].Name);
    }

    [Fact]
    public void AddFromExecutable_DoesNotDuplicate()
    {
        var storage = new JsonStorageService(_testDir);
        var service = new DesktopItemService(storage, new ShortcutParserService());
        var path = Path.Combine(_testDir, "app.exe");
        File.WriteAllText(path, "fake");

        service.AddFromPath(path);
        service.AddFromPath(path);

        Assert.Single(service.GetItems());
    }

    [Fact]
    public void RemoveItem_RemovesById()
    {
        var storage = new JsonStorageService(_testDir);
        var service = new DesktopItemService(storage, new ShortcutParserService());
        var path = Path.Combine(_testDir, "app.exe");
        File.WriteAllText(path, "fake");

        service.AddFromPath(path);
        var id = service.GetItems()[0].Id;
        service.RemoveItem(id);

        Assert.Empty(service.GetItems());
    }

    [Fact]
    public void TryAdd_ReturnsItemSoItCanBePlaced()
    {
        var storage = new JsonStorageService(_testDir);
        var service = new DesktopItemService(storage, new ShortcutParserService());
        var path = Path.Combine(_testDir, "tool.exe");
        File.WriteAllText(path, "fake");

        var item = service.TryAdd(path);
        var duplicate = service.TryAdd(path);

        Assert.NotNull(item);
        Assert.Null(duplicate);
        Assert.Single(service.GetItems());
    }

    [Fact]
    public void AssignToZone_PersistsPosition()
    {
        var storage = new JsonStorageService(_testDir);
        var service = new DesktopItemService(storage, new ShortcutParserService());
        var path = Path.Combine(_testDir, "app.exe");
        File.WriteAllText(path, "fake");
        var item = service.TryAdd(path)!;

        service.AssignToZone(item.Id, "zone-1", 108, 120.44);

        // 换一个实例读盘，确认不是只改了内存
        var reloaded = new DesktopItemService(storage, new ShortcutParserService());
        var stored = reloaded.GetItems()[0];

        Assert.Equal("zone-1", stored.ZoneId);
        Assert.Equal(108, stored.X!.Value, 3);
        Assert.Equal(120.4, stored.Y!.Value, 3);
    }

    [Fact]
    public void AssignToZone_WithSaveFalse_WritesOnlyWhenSaved()
    {
        var storage = new JsonStorageService(_testDir);
        var service = new DesktopItemService(storage, new ShortcutParserService());
        var path = Path.Combine(_testDir, "app.exe");
        File.WriteAllText(path, "fake");
        var item = service.TryAdd(path)!;

        service.AssignToZone(item.Id, "zone-1", 10, 10, save: false);

        Assert.Null(new DesktopItemService(storage, new ShortcutParserService()).GetItems()[0].ZoneId);

        service.Save();
        Assert.Equal("zone-1",
            new DesktopItemService(storage, new ShortcutParserService()).GetItems()[0].ZoneId);
    }

    [Fact]
    public void ReleaseZone_ReturnsItemsToUnassigned()
    {
        var storage = new JsonStorageService(_testDir);
        var service = new DesktopItemService(storage, new ShortcutParserService());
        var path = Path.Combine(_testDir, "a.exe");
        File.WriteAllText(path, "fake");
        var a = service.TryAdd(path)!;

        service.AssignToZone(a.Id, "zone-1", 0, 0);
        var released = service.ReleaseZone("zone-1");

        Assert.Equal(1, released);
        Assert.Null(service.GetItems()[0].ZoneId);
    }
}
