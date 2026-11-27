using PortableDesktop.Models;
using PortableDesktop.Services;
using Xunit;

namespace PortableDesktop.Tests.Services;

public class ZoneServiceTests
{
    private static (ZoneService Service, JsonStorageService Storage) Create()
    {
        var dir = Path.Combine(Path.GetTempPath(), "PDT_Zone_" + Guid.NewGuid().ToString("N"));
        var storage = new JsonStorageService(dir);
        return (new ZoneService(storage), storage);
    }

    [Fact]
    public void Create_PersistsAcrossReload()
    {
        var (service, storage) = Create();

        var zone = service.Create("工作", 10, 20, 300, 260);
        var reloaded = new ZoneService(storage).GetZones();

        Assert.Single(reloaded);
        Assert.Equal(zone.Id, reloaded[0].Id);
        Assert.Equal("工作", reloaded[0].Name);
        Assert.Equal(10, reloaded[0].X, 3);
        Assert.Equal(300, reloaded[0].Width, 3);
    }

    [Fact]
    public void NextName_IncrementsMaxIndex()
    {
        var (service, _) = Create();

        Assert.Equal("分区 1", service.NextName());
        service.Create(null, 0, 0);
        service.Create(null, 0, 0);

        Assert.Equal("分区 3", service.NextName());
    }

    [Fact]
    public void Create_ClampsTooSmallSize()
    {
        var (service, _) = Create();

        var zone = service.Create("小", 0, 0, 10, 10);

        Assert.True(zone.Width >= Zone.MinWidth);
        Assert.True(zone.Height >= Zone.MinHeight);
    }

    [Fact]
    public void Remove_DeletesAndPersists()
    {
        var (service, storage) = Create();
        var zone = service.Create("临时", 0, 0);

        Assert.True(service.Remove(zone.Id));
        Assert.Empty(new ZoneService(storage).GetZones());
    }

    [Fact]
    public void Rename_UpdatesName()
    {
        var (service, _) = Create();
        var zone = service.Create("旧名", 0, 0);

        Assert.True(service.Rename(zone.Id, "  新名  "));
        Assert.Equal("新名", service.Find(zone.Id)!.Name);
        Assert.False(service.Rename(zone.Id, "   "));
    }

    [Fact]
    public void Load_DropsDuplicateAndInvalidZones()
    {
        var dir = Path.Combine(Path.GetTempPath(), "PDT_ZoneBad_" + Guid.NewGuid().ToString("N"));
        var storage = new JsonStorageService(dir);
        storage.SaveZones(new List<Zone>
        {
            new() { Id = "a", Name = "A" },
            new() { Id = "a", Name = "重复" },
            new() { Id = "", Name = "无 Id" },
            new() { Id = "b", Name = "  ", Width = 1, Height = 1 }
        });

        var zones = new ZoneService(storage).GetZones();

        Assert.Equal(2, zones.Count);
        Assert.All(zones, z =>
        {
            Assert.False(string.IsNullOrWhiteSpace(z.Name));
            Assert.True(z.Width >= Zone.MinWidth);
            Assert.True(z.Height >= Zone.MinHeight);
        });
    }

    [Fact]
    public void NormalizeItems_ClearsZonesThatNoLongerExist()
    {
        var zones = new List<Zone> { new() { Id = "keep", Name = "保留" } };
        var items = new List<DesktopItem>
        {
            new() { Id = "1", ZoneId = "keep", X = 10, Y = 10 },
            new() { Id = "2", ZoneId = "gone", X = 20, Y = 20 },
            new() { Id = "3", ZoneId = null }
        };

        var cleared = ZoneService.NormalizeItems(items, zones);

        Assert.Equal(1, cleared);
        Assert.Equal("keep", items[0].ZoneId);
        Assert.Null(items[1].ZoneId);
        Assert.Null(items[1].X);
        Assert.Null(items[1].Y);
    }
}
