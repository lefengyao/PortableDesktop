using System.Numerics;
using Hexa.NET.ImGui;
using PortableDesktop.Models;
using PortableDesktop.Services;
using ImGuiApi = global::Hexa.NET.ImGui.ImGui;

namespace Cubit.Apps.PortableDesktop;

/// <summary>
/// 分区的增删改与落盘。
///
/// 写入范围刻意收得很窄：只动旧版数据目录里的 <c>zones.json</c>，
/// 以及删除分区时动 <c>items.json</c> 的 <c>ZoneId / X / Y</c> 三个字段。
/// 其余字段原样保留（整份列表反序列化再序列化，是旧版 <see cref="JsonStorageService"/> 的既有行为）。
///
/// 三条安全线：
/// 1) 第一次写入前把原文件复制成 <c>zones.json.bak</c>（每次运行一份，不覆盖历史）；
/// 2) 空分区列表拒绝写入（宁可这次不生效，也不要把用户的分区清空）；
/// 3) 数据目录不存在时什么都不写——旧版没初始化过，这里不替它建目录。
/// </summary>
internal sealed partial class PortableDesktopNode
{
    /// <summary>是否允许写 zones.json。探针/演示可用 --no-zone-write 关掉，验证"只读"路径。</summary>
    private bool _zoneWriteEnabled = true;

    /// <summary>延迟构造：只有真的要写盘时才实例化（构造函数会 CreateDirectory）。</summary>
    private JsonStorageService? _zoneStorage;

    /// <summary>本次运行是否已经备份过 zones.json。</summary>
    private bool _zoneBackupDone;

    /// <summary>本次运行是否已经备份过 items.json（删除分区/移除卡片的第一次写入前）。</summary>
    private bool _itemsBackupDone;

    /// <summary>正在重命名的分区 Id；null 表示没有。</summary>
    private string? _renamingZoneId;
    private string _renameBuffer = string.Empty;

    /// <summary>重命名输入框刚被打开：下一帧要把焦点给它（并全选）。</summary>
    private bool _focusRename;

    /// <summary>删除确认弹层正在针对的分区 Id。</summary>
    private string? _pendingDeleteZoneId;

    /// <summary>下一帧要打开删除弹层（popup 必须在同一个窗口/ID 栈里开，所以延迟一帧统一开）。</summary>
    private bool _openDeletePopup;

    /// <summary>上一次记下的删除弹层「删除」按钮中心，用来判断位置有没有变（变了才重新落日志）。</summary>
    private Vector2 _lastDeleteHit;

    // ========== 落盘 ==========

    /// <summary>
    /// 拿写盘服务。目录不存在时返回 null —— 旧版从没在这台机器上跑过的话，
    /// 这里不应该凭空造一个只有 zones.json 的数据目录出来。
    /// </summary>
    private JsonStorageService? ZoneStorage()
    {
        if (!_zoneWriteEnabled)
        {
            return null;
        }

        if (!Directory.Exists(_dataDir))
        {
            return null;
        }

        return _zoneStorage ??= new JsonStorageService(_dataDir);
    }

    /// <summary>
    /// 写 zones.json。reason 只用于日志，探针按它区分是哪种操作落盘的。
    /// </summary>
    private bool SaveZones(string reason)
    {
        var storage = ZoneStorage();
        if (storage is null)
        {
            Console.WriteLine($"[zones] save skipped reason={reason} enabled={_zoneWriteEnabled} dir={_dataDir}");
            return false;
        }

        // 兜底：任何路径下都不把空列表写进去。删最后一个分区在 UI 层已被拦住，
        // 这里再挡一次——写盘函数是最后一道闸。
        if (_zones.Count == 0)
        {
            Console.WriteLine($"[zones] save refused reason={reason} zones=0");
            return false;
        }

        try
        {
            BackupZonesOnce();
            storage.SaveZones(_zones);
            Console.WriteLine(
                $"[zones] saved reason={reason} zones={_zones.Count} file={Path.Combine(_dataDir, "zones.json")}");
            return true;
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            Console.WriteLine($"[zones] save failed reason={reason} {exception.GetType().Name}: {exception.Message}");
            _status = $"写入 zones.json 失败：{exception.Message}";
            return false;
        }
    }

    /// <summary>写 items.json（只在删除分区、迁移归属时需要）。</summary>
    private bool SaveItems(string reason)
    {
        var storage = ZoneStorage();
        if (storage is null)
        {
            Console.WriteLine($"[zones] items save skipped reason={reason}");
            return false;
        }

        try
        {
            BackupItemsOnce();
            storage.SaveItems(_items);
            Console.WriteLine($"[zones] items saved reason={reason} items={_items.Count}");
            return true;
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            Console.WriteLine($"[zones] items save failed reason={reason} {exception.GetType().Name}: {exception.Message}");
            _status = $"写入 items.json 失败：{exception.Message}";
            return false;
        }
    }

    /// <summary>
    /// 每次运行只备份一次：保留"这次动刀之前"的样子。
    /// 写第二次时如果还复制，备份就成了"上一次改完的样子"，真出问题时救不回来。
    /// </summary>
    private void BackupZonesOnce()
    {
        if (_zoneBackupDone)
        {
            return;
        }

        _zoneBackupDone = true;
        var path = Path.Combine(_dataDir, "zones.json");
        if (!File.Exists(path))
        {
            return;
        }

        try
        {
            var backup = path + ".bak";
            File.Copy(path, backup, overwrite: true);
            Console.WriteLine($"[zones] backup file={backup}");
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            // 备份失败不阻断写入：旧版也没有备份，不能因此让用户改不动分区
            Console.WriteLine($"[zones] backup failed {exception.GetType().Name}: {exception.Message}");
        }
    }

    /// <summary>items.json 的首次写前备份：只在本次运行第一次写时复制一份 .bak。</summary>
    private void BackupItemsOnce()
    {
        if (_itemsBackupDone)
        {
            return;
        }

        _itemsBackupDone = true;
        var path = Path.Combine(_dataDir, "items.json");
        if (!File.Exists(path))
        {
            return;
        }

        try
        {
            var backup = path + ".bak";
            File.Copy(path, backup, overwrite: true);
            Console.WriteLine($"[items] backup file={backup}");
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            Console.WriteLine($"[items] backup failed {exception.GetType().Name}: {exception.Message}");
        }
    }

    // ========== 新建 ==========

    /// <summary>
    /// 新建一个分区：尺寸按旧版 AddZone 的口径（4 列宽起），
    /// 位置先找空地，实在没地方就排到最下方（世界向下长，滚动可见），绝不压在别的分区上。
    /// 建完直接进入重命名，和旧版一致。
    /// </summary>
    private void CreateZone()
    {
        var display = ImGuiApi.GetIO().DisplaySize / _scale;
        var maxWidth = Math.Max(Zone.DefaultWidth, display.X - 24);
        var maxHeight = Math.Max(Zone.MinHeight, display.Y - 24);

        var width = Math.Min(maxWidth, 4 * ZoneLayout.CardSlotWidth + ZoneLayout.InnerPadding * 2);
        width = Math.Max(Zone.DefaultWidth, width);
        var (w, h) = ZoneLayout.SizeFor(0, width, Zone.DefaultHeight, maxWidth, maxHeight);

        // 世界边界至少覆盖当前视口：否则第一块空地会算到"视口外"去
        var worldWidth = Math.Max(display.X, WorldWidth());
        var worldHeight = Math.Max(display.Y, WorldHeight());

        var occupied = OtherZoneRects(string.Empty);
        var spot = ZoneLayout.FindFreeSpot(w, h, occupied, worldWidth, worldHeight);
        if (spot is null)
        {
            var bottom = occupied.Count == 0
                ? ZoneGap
                : occupied.Max(rect => rect.Bottom) + ZoneGap;
            spot = (ZoneGap, bottom);
        }

        var zone = new Zone
        {
            Name = NextZoneName(),
            X = spot.Value.X,
            Y = spot.Value.Y,
            Width = w,
            Height = h
        };

        _zones.Add(zone);
        Console.WriteLine(
            $"[zone] created id={zone.Id} name={zone.Name} " +
            $"rect={zone.X:0},{zone.Y:0},{zone.Width:0},{zone.Height:0}");

        SaveZones("create");
        BuildZoneGroups();
        _zoneBuilt = true;
        _status = $"已新建「{zone.Name}」";
        BeginRename(zone);
    }

    /// <summary>「分区 1 / 分区 2 …」：取现有最大序号 +1，与旧版 <c>ZoneService.NextName</c> 同口径。</summary>
    private string NextZoneName()
    {
        var max = 0;
        foreach (var zone in _zones)
        {
            var name = zone.Name?.Trim() ?? string.Empty;
            if (!name.StartsWith("分区 ", StringComparison.Ordinal))
            {
                continue;
            }

            if (int.TryParse(name[3..], out var number) && number > max)
            {
                max = number;
            }
        }

        return $"分区 {max + 1}";
    }

    // ========== 重命名 ==========

    private void BeginRename(Zone zone)
    {
        _renamingZoneId = zone.Id;
        _renameBuffer = zone.Name;
        _focusRename = true;
        Console.WriteLine($"[zone] id={zone.Id} name={zone.Name} action=rename-begin");
    }

    /// <summary>
    /// 标题栏上的内联输入框。Enter 提交、Esc 取消、点到别处也算提交（旧版 NameEditor 的三条路径）。
    /// </summary>
    private void DrawRenameEditor(Zone zone, Vector2 min, float headerHeight, float width, float s)
    {
        var height = Math.Min(headerHeight - 8 * s, 24 * s);
        ImGuiApi.SetCursorScreenPos(new Vector2(min.X + 22 * s, min.Y + (headerHeight - height) * 0.5f));
        ImGuiApi.SetNextItemWidth(Math.Max(60 * s, width - 92 * s));

        ImGuiApi.PushStyleColor(ImGuiCol.FrameBg, U32(_theme.Card));
        ImGuiApi.PushStyleColor(ImGuiCol.Text, U32(_theme.Foreground));
        ImGuiApi.PushStyleColor(ImGuiCol.Border, U32(_theme.Accent));
        ImGuiApi.PushStyleVar(ImGuiStyleVar.FrameBorderSize, 1 * s);
        ImGuiApi.PushStyleVar(ImGuiStyleVar.FrameRounding, 6 * s);

        // 刚打开这一帧先抢焦点：否则用户得先用鼠标点一下输入框才能打字
        if (_focusRename)
        {
            ImGuiApi.SetKeyboardFocusHere();
            _focusRename = false;
        }

        var submitted = ImGuiApi.InputText(
            "##zone-rename",
            ref _renameBuffer,
            64,
            ImGuiInputTextFlags.EnterReturnsTrue | ImGuiInputTextFlags.AutoSelectAll);

        if (ImGuiApi.IsItemActivated())
        {
            Console.WriteLine($"[zone] id={zone.Id} action=rename-focus");
        }

        var deactivated = ImGuiApi.IsItemDeactivated();
        ImGuiApi.PopStyleVar(2);
        ImGuiApi.PopStyleColor(3);

        if (submitted || deactivated)
        {
            if (ImGuiApi.IsKeyPressed(ImGuiKey.Escape))
            {
                CancelRename(zone);
            }
            else
            {
                CommitRename(zone);
            }
        }
        else if (ImGuiApi.IsKeyPressed(ImGuiKey.Escape))
        {
            CancelRename(zone);
        }
    }

    private void CommitRename(Zone zone)
    {
        var name = _renameBuffer.Trim();
        _renamingZoneId = null;
        _focusRename = false;

        if (name.Length == 0 || string.Equals(name, zone.Name, StringComparison.Ordinal))
        {
            Console.WriteLine($"[zone] id={zone.Id} name={zone.Name} action=rename-cancel");
            return;
        }

        var previous = zone.Name;
        zone.Name = name;
        Console.WriteLine($"[zone] id={zone.Id} name={name} action=rename from={previous}");
        SaveZones("rename");
        _status = $"已重命名为「{name}」";
    }

    private void CancelRename(Zone zone)
    {
        _renamingZoneId = null;
        _focusRename = false;
        Console.WriteLine($"[zone] id={zone.Id} name={zone.Name} action=rename-cancel");
    }

    // ========== 删除 ==========

    /// <summary>点 × 之后到真正删除之间：先确认。至少留一个分区——想去掉分区就切回经典网格。</summary>
    private void RequestDeleteZone(Zone zone)
    {
        if (_zones.Count <= 1)
        {
            _status = "至少保留一个分区（想去掉分区请切回经典网格）";
            Console.WriteLine($"[zone] id={zone.Id} name={zone.Name} action=delete-refused zones=1");
            return;
        }

        _pendingDeleteZoneId = zone.Id;
        _openDeletePopup = true;
        var count = _zoneItems.TryGetValue(zone.Id, out var cards) ? cards.Count : 0;
        Console.WriteLine($"[zone] id={zone.Id} name={zone.Name} action=delete-ask cards={count}");
    }

    /// <summary>当前待删除的分区（弹层每帧按 Id 重新找，避免持有已失效的引用）。</summary>
    private Zone? DeleteTargetZone()
    {
        if (_pendingDeleteZoneId is null)
        {
            return null;
        }

        return _zones.FirstOrDefault(z => string.Equals(z.Id, _pendingDeleteZoneId, StringComparison.Ordinal));
    }

    /// <summary>删除确认弹层的目标分区（第一个其他分区，按 Y/X 排序，与旧版 <c>_ordered.First</c> 同序）。</summary>
    private Zone? DeleteAbsorbZone(Zone zone) =>
        _zones
            .Where(z => !string.Equals(z.Id, zone.Id, StringComparison.Ordinal))
            .OrderBy(z => z.Y)
            .ThenBy(z => z.X)
            .FirstOrDefault();

    /// <summary>
    /// 删除分区。卡片不能跟着消失：全部迁移到第一个其他分区，
    /// 并写 items.json 的归属（否则旧版读到指向已删分区的条目，会把它们打回未分区）。
    /// </summary>
    private void DeleteZone(Zone zone)
    {
        var target = DeleteAbsorbZone(zone);
        if (target is null)
        {
            _status = "至少保留一个分区（想去掉分区请切回经典网格）";
            Console.WriteLine("[zone] delete refused zones=1");
            return;
        }

        var moving = _zoneItems.TryGetValue(zone.Id, out var list) ? list : [];
        Console.WriteLine($"[zone] delete id={zone.Id} name={zone.Name} cards={moving.Count} absorb→{target.Name}");

        // 目标先撑够容量，否则迁移过来的卡片会叠在一起
        EnsureZoneFits(target, _zoneItems[target.Id].Count + moving.Count);

        var area = ZoneLayout.IconArea(target.Width, target.Height);
        var used = new List<(double X, double Y)>(_zoneItems[target.Id].Count + moving.Count);
        foreach (var (_, x, y) in _zoneSlots[target.Id])
        {
            used.Add((x, y));
        }

        foreach (var item in moving)
        {
            var (x, y) = ZoneLayout.FindFreeSlot(used, area.Width, area.Height);
            used.Add((x, y));
            item.ZoneId = target.Id;
            item.X = Math.Round(x, 1);
            item.Y = Math.Round(y, 1);
        }

        _zones.RemoveAll(z => string.Equals(z.Id, zone.Id, StringComparison.Ordinal));

        SaveZones("delete");
        if (moving.Count > 0)
        {
            SaveItems("delete");
        }

        BuildZoneGroups();
        _zoneBuilt = true;
        _status = $"已删除「{zone.Name}」，{moving.Count} 项移到「{target.Name}」";
        _pendingDeleteZoneId = null;
    }

    /// <summary>删除确认弹层。放在分区滚动区之内绘制（popup 自建窗口，不受 clip 影响）。</summary>
    private void DrawZoneDeletePopup(Vector2 display, float s)
    {
        var zone = DeleteTargetZone();
        if (zone is null)
        {
            // 目标已经不在了（比如被别处重建掉）：别把空弹层留在那儿
            _pendingDeleteZoneId = null;
            return;
        }

        var target = DeleteAbsorbZone(zone);
        var count = _zoneItems.TryGetValue(zone.Id, out var list) ? list.Count : 0;

        ImGuiApi.SetNextWindowPos(display * 0.5f, ImGuiCond.Appearing, new Vector2(0.5f, 0.5f));
        ImGuiApi.PushStyleColor(ImGuiCol.PopupBg, U32(_theme.Card));
        ImGuiApi.PushStyleColor(ImGuiCol.Text, U32(_theme.Foreground));
        ImGuiApi.PushStyleVar(ImGuiStyleVar.WindowRounding, 12 * s);
        ImGuiApi.PushStyleVar(ImGuiStyleVar.WindowPadding, new Vector2(18 * s, 16 * s));
        ImGuiApi.PushStyleVar(ImGuiStyleVar.ItemSpacing, new Vector2(10 * s, 10 * s));

        if (ImGuiApi.BeginPopup("##zone-delete"))
        {
            ImGuiApi.PushFont(ImGuiApi.GetFont(), 14 * s);
            ImGuiApi.TextColored(_theme.Foreground, $"删除分区「{zone.Name}」？");

            var hint = count == 0
                ? "分区里没有图标。"
                : target is null
                    ? $"其中 {count} 个图标会打回未分区（至少要留一个分区）。"
                    : $"其中 {count} 个图标会移到「{target.Name}」。";
            ImGuiApi.TextColored(_theme.Muted, hint);

            ImGuiApi.Separator();

            var canDelete = target is not null;
            ImGuiApi.BeginDisabled(!canDelete);
            if (ImGuiApi.Button("删除##zone-delete-yes", new Vector2(96 * s, 32 * s)))
            {
                if (target is not null)
                {
                    DeleteZone(zone);
                }

                ImGuiApi.CloseCurrentPopup();
            }

            var yesCenter = (ImGuiApi.GetItemRectMin() + ImGuiApi.GetItemRectMax()) * 0.5f;
            ImGuiApi.EndDisabled();

            ImGuiApi.SameLine();
            if (ImGuiApi.Button("取消", new Vector2(96 * s, 32 * s)))
            {
                _pendingDeleteZoneId = null;
                Console.WriteLine($"[zone] id={zone.Id} action=delete-cancel");
                ImGuiApi.CloseCurrentPopup();
            }

            var cancelCenter = (ImGuiApi.GetItemRectMin() + ImGuiApi.GetItemRectMax()) * 0.5f;

            // 弹层位置随文本长度变，按钮坐标算不准；位置变了就落一行给探针读（和 [hit] 同一套思路）
            if (Math.Abs(yesCenter.X - _lastDeleteHit.X) > 0.5f
                || Math.Abs(yesCenter.Y - _lastDeleteHit.Y) > 0.5f)
            {
                _lastDeleteHit = yesCenter;
                Console.WriteLine(
                    $"[hit-zone-delete] yes={yesCenter.X:0},{yesCenter.Y:0} " +
                    $"cancel={cancelCenter.X:0},{cancelCenter.Y:0}");
            }

            ImGuiApi.PopFont();
            ImGuiApi.EndPopup();
        }

        ImGuiApi.PopStyleVar(3);
        ImGuiApi.PopStyleColor(2);
    }

    /// <summary>标题栏右侧的删除按钮：悬停红底，图标是两根交叉线（不用字体图标）。</summary>
    private bool DrawZoneDeleteButton(Zone zone, Vector2 min, float size, float s)
    {
        ImGuiApi.SetCursorScreenPos(min);
        ImGuiApi.InvisibleButton("##zone-delete-" + zone.Id, new Vector2(size, size));
        var hovered = ImGuiApi.IsItemHovered();
        var clicked = ImGuiApi.IsItemClicked(ImGuiMouseButton.Left);

        var draw = ImGuiApi.GetWindowDrawList();
        if (hovered)
        {
            draw.AddRectFilled(min, min + new Vector2(size, size), U32(Fade(CloseRed, 0.14f)), 6 * s);
        }

        var center = min + new Vector2(size, size) * 0.5f;
        var half = size * 0.24f;
        var color = hovered ? CloseRed : _theme.ZoneMutedText;
        var thickness = Math.Max(1.2f * s, 1f);
        draw.AddLine(
            new Vector2(center.X - half, center.Y - half),
            new Vector2(center.X + half, center.Y + half),
            U32(color),
            thickness);
        draw.AddLine(
            new Vector2(center.X + half, center.Y - half),
            new Vector2(center.X - half, center.Y + half),
            U32(color),
            thickness);

        if (hovered)
        {
            ImGuiApi.SetTooltip($"删除「{zone.Name}」");
        }

        return clicked;
    }
}
