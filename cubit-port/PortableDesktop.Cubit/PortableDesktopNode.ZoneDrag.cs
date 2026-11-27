using System.Numerics;
using Hexa.NET.ImGui;
using PortableDesktop.Models;
using ImGuiApi = global::Hexa.NET.ImGui.ImGui;

namespace Cubit.Apps.PortableDesktop;

/// <summary>
/// 分区视图里拖动卡片（旧版 <c>ZoneWorkspace</c> 的 StartDrag / MoveDrag / FinishDrag）。
///
/// 语义与旧版一致：
/// - 按住移动超过 4 DIP 才进入拖动，单击仍然是启动；
/// - 跟手位置恒为「鼠标 - 抓取偏移」，磁吸只影响显示、不污染落点；
/// - 落点 = 鼠标正下方最近的格（不看有没有人占），虚线框因此永远跟手、不会临门换格；
/// - 目标格上已经有人：同区就互换原位，跨区就把它顺延到本区的空格；都不行就拒绝落点；
/// - 松手写 <c>items.json</c>（ZoneId / X / Y 三个字段），与旧版 AssignToZone 同口径。
/// </summary>
internal sealed partial class PortableDesktopNode
{
    private const float ZoneDragThreshold = 4;

    private DesktopItem? _zoneDragItem;
    private string? _zoneDragFrom;
    private Vector2 _zoneDragPress;
    private Vector2 _zoneDragGrab;

    /// <summary>已经越过阈值、真的在拖了（之前只是"按下候选"）。</summary>
    private bool _zoneDragActive;

    private string? _zoneDragHover;
    private (double X, double Y) _zoneDragCell;
    private bool _zoneDragCellValid;

    /// <summary>是否正在拖分区里的卡片。</summary>
    private bool IsZoneDragging => _zoneDragActive;

    /// <summary>这一枚是不是正在被拖的那枚（原位画成幽灵）。</summary>
    private bool IsZoneDragGhost(DesktopItem item) =>
        _zoneDragActive && _zoneDragItem is not null && _zoneDragItem.Id == item.Id;

    /// <summary>
    /// 按住时每帧调用。返回 true 表示这一帧刚进入拖动，调用方应立刻改画幽灵，
    /// 否则实心卡片和跟手的浮层会叠成两层。
    /// </summary>
    private bool ArmZoneDrag(DesktopItem item, Zone zone, Vector2 cardMin, float s)
    {
        if (_zoneEditing || _zoneDragActive)
        {
            return false;
        }

        var mouse = ImGuiApi.GetIO().MousePos;

        // 换了一枚卡片：候选要重记（按下点与抓取偏移都跟着换）
        if (_zoneDragItem is null || _zoneDragItem.Id != item.Id)
        {
            _zoneDragItem = item;
            _zoneDragFrom = zone.Id;
            _zoneDragPress = mouse;
            _zoneDragGrab = (mouse - cardMin) / s;
            return false;
        }

        if ((mouse - _zoneDragPress).Length() < ZoneDragThreshold * s)
        {
            return false;
        }

        _zoneDragActive = true;
        Console.WriteLine($"[zone-drag] begin id={item.Id} name={item.Name} from={zone.Id}");
        return true;
    }

    /// <summary>
    /// 每帧更新落点：鼠标落在哪个分区、吸附到哪一格。必须在卡片画完之前调用，
    /// 这样虚线框与随后的落位判定用的是同一份数据。
    /// </summary>
    private void UpdateZoneDrag(Vector2 origin, float s)
    {
        if (!_zoneDragActive || _zoneDragItem is null)
        {
            return;
        }

        var mouse = ImGuiApi.GetIO().MousePos;
        _zoneDragHover = null;
        _zoneDragCellValid = false;

        foreach (var zone in _zones)
        {
            var min = origin + new Vector2((float)zone.X, (float)zone.Y) * s;
            var max = min + new Vector2((float)zone.Width, (float)zone.Height) * s;
            if (mouse.X < min.X || mouse.X > max.X || mouse.Y < min.Y || mouse.Y > max.Y)
            {
                continue;
            }

            _zoneDragHover = zone.Id;
            var content = ZoneContentMin(zone, origin, s);

            // 跟手左上角（未吸附）换算成图标区局部坐标，再取最近的格
            var free = (mouse - _zoneDragGrab * s - content) / s;
            var area = ZoneLayout.IconArea(zone.Width, zone.Height);
            _zoneDragCell = ZoneLayout.NearestCell(free.X, free.Y, area.Width, area.Height);
            _zoneDragCellValid = true;
            break;
        }
    }

    /// <summary>分区的图标画布左上角（屏幕坐标）。</summary>
    private Vector2 ZoneContentMin(Zone zone, Vector2 origin, float s) =>
        origin + new Vector2(
            (float)zone.X + (float)ZoneLayout.InnerPadding,
            (float)zone.Y + ZoneHeaderHeight + (float)ZoneLayout.InnerPadding) * s;

    /// <summary>目标分区的高亮描边 + 落点虚线框。画在卡片之后、浮层之前。</summary>
    private void DrawZoneDragOverlay(Vector2 origin, float s)
    {
        if (!_zoneDragActive || _zoneDragHover is null)
        {
            return;
        }

        var zone = _zones.FirstOrDefault(z => z.Id == _zoneDragHover);
        if (zone is null)
        {
            return;
        }

        var draw = ImGuiApi.GetWindowDrawList();
        var min = origin + new Vector2((float)zone.X, (float)zone.Y) * s;
        var max = min + new Vector2((float)zone.Width, (float)zone.Height) * s;

        // 目标分区整体描边（旧版 HighlightLayer：Accent 2px）
        draw.AddRect(min, max, U32(_theme.Accent), ZoneRounding * s, ImDrawFlags.RoundCornersAll, 2 * s);

        if (!_zoneDragCellValid)
        {
            return;
        }

        // 落点格：虚线框比卡片小一圈，看得出"会落在这一格"
        var cellMin = ZoneContentMin(zone, origin, s)
                      + new Vector2((float)_zoneDragCell.X, (float)_zoneDragCell.Y) * s;
        var cellSize = new Vector2(CardWidth, CardHeight) * s;
        AddDashedRoundRect(
            draw,
            cellMin,
            cellMin + cellSize,
            16 * s,
            U32(_theme.Accent),
            Math.Max(1.5f, 1.5f * s),
            5 * s,
            4 * s);
    }

    /// <summary>跟手的浮层：放大 1.04、带阴影，画在所有卡片之上。</summary>
    private void DrawZoneDragProxy(Vector2 origin, float s)
    {
        if (!_zoneDragActive || _zoneDragItem is null)
        {
            return;
        }

        var mouse = ImGuiApi.GetIO().MousePos;
        var topLeft = mouse - _zoneDragGrab * s;

        // 磁吸只改显示：落点判定用的是 UpdateZoneDrag 里那份未吸附的坐标
        if (_zoneDragCellValid && _zoneDragHover is not null)
        {
            var zone = _zones.FirstOrDefault(z => z.Id == _zoneDragHover);
            if (zone is not null)
            {
                var anchor = ZoneContentMin(zone, origin, s)
                             + new Vector2((float)_zoneDragCell.X, (float)_zoneDragCell.Y) * s;
                topLeft += MagnetPull(anchor - topLeft);
            }
        }

        var scale = 1.04f;
        var center = topLeft + new Vector2(CardWidth, CardHeight) * 0.5f * s * scale;
        DrawCardVisual(_zoneDragItem, s, center, scale, 1f, 1f, 0.9f);
    }

    /// <summary>
    /// 松手：落点写盘。同区互换、跨区顺延、区满拒绝，三种情况与旧版 FinishDrag 一致。
    /// </summary>
    private void FinishZoneDrag(float s)
    {
        var item = _zoneDragItem;
        var from = _zoneDragFrom;
        var hoverId = _zoneDragHover;
        var cellValid = _zoneDragCellValid;
        var cell = _zoneDragCell;

        ClearZoneDragState();

        if (item is null || hoverId is null || !cellValid)
        {
            Console.WriteLine("[zone-drag] drop cancelled（没有落在任何分区上）");
            return;
        }

        var zone = _zones.FirstOrDefault(z => z.Id == hoverId);
        if (zone is null)
        {
            return;
        }

        var area = ZoneLayout.IconArea(zone.Width, zone.Height);
        var (x, y) = cell;

        var slots = _zoneSlots.TryGetValue(hoverId, out var existing) ? existing : [];
        var occupant = slots.FirstOrDefault(slot =>
            slot.Item is not null
            && slot.Item.Id != item.Id
            && Math.Abs(slot.X - x) < 1f
            && Math.Abs(slot.Y - y) < 1f);

        if (occupant.Item is not null)
        {
            if (from == hoverId)
            {
                // 同区：互换。它回到我原来那一格，不需要额外空间
                var mine = slots.FirstOrDefault(slot => slot.Item?.Id == item.Id);
                occupant.Item.X = mine.Item is not null ? mine.X : item.X;
                occupant.Item.Y = mine.Item is not null ? mine.Y : item.Y;
            }
            else
            {
                var used = slots
                    .Where(slot => slot.Item is not null
                                   && slot.Item.Id != occupant.Item.Id
                                   && slot.Item.Id != item.Id)
                    .Select(slot => ((double)slot.X, (double)slot.Y))
                    .ToList();

                // 容量已满时不再硬塞：旧版会撑大分区，这里选择拒绝——撑大几何会连带挪动邻居，
                // 一次误拖就把整片布局改了，代价比"这一次没放进去"大得多
                if (used.Count >= ZoneLayout.Capacity(zone.Width, zone.Height))
                {
                    _status = $"「{zone.Name}」没有空位了，先拖开一个或把分区拉大";
                    Console.WriteLine($"[zone-drag] drop rejected zone={zone.Name} full");
                    return;
                }

                var free = ZoneLayout.FindFreeSlot(used, area.Width, area.Height);
                occupant.Item.X = free.X;
                occupant.Item.Y = free.Y;
            }
        }

        item.ZoneId = hoverId;
        item.X = x;
        item.Y = y;

        BuildZoneGroups();
        SaveItems("zone-drag");

        _status = occupant.Item is not null && from == hoverId
            ? $"已与「{occupant.Item.Name}」互换"
            : $"已移到「{zone.Name}」";
        Console.WriteLine(
            $"[zone-drag] drop id={item.Id} from={from} zone={zone.Name} cell={x:0},{y:0} " +
            $"occupant={(occupant.Item?.Name ?? "none")}");
    }

    /// <summary>按 Esc / 拖出分区后松手：什么都不写，卡片回原位。</summary>
    private void AbortZoneDrag()
    {
        if (_zoneDragActive)
        {
            Console.WriteLine($"[zone-drag] abort id={_zoneDragItem?.Id}");
        }

        ClearZoneDragState();
    }

    private void ClearZoneDragState()
    {
        _zoneDragItem = null;
        _zoneDragFrom = null;
        _zoneDragActive = false;
        _zoneDragHover = null;
        _zoneDragCellValid = false;
    }
}
