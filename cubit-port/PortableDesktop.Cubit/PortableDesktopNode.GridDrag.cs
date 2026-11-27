using System.Numerics;
using Hexa.NET.ImGui;
using PortableDesktop.Models;
using ImGuiApi = global::Hexa.NET.ImGui.ImGui;

namespace Cubit.Apps.PortableDesktop;

/// <summary>
/// 经典网格的拖动换位，交互模型照旧版 <c>MainWindow.GridDrag.cs</c>：
///
/// - 按住卡片移动超过 4 DIP 才进入拖动，单击启动不受影响；
/// - 拖动中的卡片画在最上层跟手（放大 1.04），原格子留一枚 0.26 不透明的幽灵，
///   幽灵所在的格子就是落点；
/// - 鼠标越过半格就**与目标格互换**（不是插入）：沿途图标不会整排顺移，
///   只有最后停下的那一格真的被换走；
/// - 松手时浮层滑回落点（110 + 距离×0.35，夹在 140..320ms），顺序写回 items.json。
///
/// 基准永远是按下时的格 <see cref="_dragOrigin"/>：每次互换前先把上一次的互换退回去，
/// 再和目标格换——所以鼠标来回划也不会把中间划过的图标带偏。
/// </summary>
internal sealed partial class PortableDesktopNode
{
    /// <summary>超过这个位移才算拖动（DIP，约等于手指抖动阈值）。</summary>
    private const float DragThreshold = 4;

    /// <summary>磁吸范围与强度：靠近格点时轻微被拉过去，离开范围自然衰减，不会"啪"地跳。</summary>
    private const float DragMagnetRange = 34;
    private const float DragMagnetStrength = 0.55f;

    /// <summary>拖到视口上下边缘时自动滚动。</summary>
    private const float AutoScrollEdge = 44;
    private const float AutoScrollStep = 16;

    /// <summary>浮层"拿起来"的放大倍数，落下时收回 1.0。</summary>
    private const float DragLift = 1.04f;

    /// <summary>FLIP 让位动画时长（秒）：被换走的图标从旧格子滑到新格子。</summary>
    private const float FlipGlideSeconds = 0.18f;

    /// <summary>按下但还没超过阈值的条目；null 表示这一下不是拖动的候选。</summary>
    private string? _dragArmedId;

    /// <summary>真正在拖的条目；null = 没在拖。</summary>
    private string? _dragId;

    private Vector2 _dragPressMouse;
    private Vector2 _dragGrab;

    /// <summary>拖动项按下时所处的格（互换的基准）。</summary>
    private int _dragOrigin;

    /// <summary>拖动项当前所处的格（幽灵停在这里）。</summary>
    private int _dragIndex;

    /// <summary>拖动开始时的条目顺序，用来判断"顺序有没有真的变"，也用于中途取消时还原。</summary>
    private List<string>? _orderAtDragStart;

    /// <summary>拖动时所在的网格列数与缩放，换位算 FLIP 偏移要用。</summary>
    private int _dragColumns = 1;
    private float _dragScale = 1;

    /// <summary>滑入动画：条目 id → 起点偏移（DIP）与起始时间。</summary>
    private readonly Dictionary<string, CardGlide> _cardGlide = new(StringComparer.Ordinal);

    private struct CardGlide
    {
        public Vector2 Offset;
        public float Start;
        public float Duration;
        public float ScaleFrom;
    }

    /// <summary>是否正在拖（拖动项存在即是在拖）。</summary>
    private bool IsDragging => _dragId is not null;

    /// <summary>这一枚是不是正在被拖的那枚（原地画成幽灵）。</summary>
    private bool IsDragGhost(DesktopItem item) => _dragId == item.Id;

    // ========== 按下 → 武装 → 进入拖动 ==========

    /// <summary>
    /// 卡片被按住时调用。返回 true 表示"这一帧刚进入拖动"，
    /// 调用方要把这张卡片改成幽灵画法，否则会和跟手的浮层叠成两层。
    /// </summary>
    private bool ArmGridDrag(DesktopItem item, int order, float s, Vector2 anchor)
    {
        if (IsDragging)
        {
            return false;
        }

        var io = ImGuiApi.GetIO();

        if (_dragArmedId != item.Id)
        {
            _dragArmedId = item.Id;
            _dragPressMouse = io.MousePos;
            // 抓取点是"鼠标相对卡片左上角"的偏移（DIP）：拖动时卡片就不会跳到鼠标中心
            _dragGrab = (io.MousePos - anchor) / s;
            _dragOrigin = order;
            _dragIndex = order;
            _orderAtDragStart = _items.Select(entry => entry.Id).ToList();
            return false;
        }

        var moved = (io.MousePos - _dragPressMouse) / s;
        if (MathF.Abs(moved.X) < DragThreshold && MathF.Abs(moved.Y) < DragThreshold)
        {
            return false;
        }

        _dragId = item.Id;
        Console.WriteLine(
            $"[drag] begin id={item.Id} name={item.Name} index={order} " +
            $"grab={_dragGrab.X:0},{_dragGrab.Y:0}");
        return true;
    }

    /// <summary>没进入拖动就松手（普通单击）：清掉候选状态，下次按下重新记起点。</summary>
    private void ClearDragArm()
    {
        if (!IsDragging)
        {
            _dragArmedId = null;
            _orderAtDragStart = null;
        }
    }

    // ========== 拖动中 ==========

    /// <summary>
    /// 每帧在画卡片之前调用：按"卡片中心"算落点格，过了格线一半就换位；靠边时自动滚动。
    /// </summary>
    private void UpdateGridDrag(float s, Vector2 origin, int columns)
    {
        if (_dragId is null || _filtered.Count == 0)
        {
            return;
        }

        _dragColumns = columns;
        _dragScale = s;

        var mouse = ImGuiApi.GetIO().MousePos;

        // 用卡片中心判断落点（旧版 IconGridLayout.IndexAt）：越过格线一半就换，不是左上角压到才换
        var bodyCenter = mouse - _dragGrab * s + new Vector2(CardWidth, CardHeight) * 0.5f * s;
        var index = DragIndexAt(bodyCenter, origin, columns, s, _filtered.Count);
        if (index != _dragIndex)
        {
            SwapTo(index);
        }

        AutoScrollWhileDragging(s, mouse);
    }

    /// <summary>面板坐标 → 最近格子的序号（0 起、行优先），与旧版 IconGridLayout.IndexAt 同口径。</summary>
    private static int DragIndexAt(Vector2 center, Vector2 origin, int columns, float s, int count)
    {
        if (count <= 0)
        {
            return 0;
        }

        var slotWidth = SlotWidth * s;
        var slotHeight = SlotHeight * s;

        var column = (int)MathF.Round((center.X - origin.X - slotWidth * 0.5f) / slotWidth);
        var row = (int)MathF.Round((center.Y - origin.Y - slotHeight * 0.5f) / slotHeight);

        column = Math.Clamp(column, 0, Math.Max(0, columns - 1));
        row = Math.Max(0, row);

        return Math.Clamp(row * columns + column, 0, count - 1);
    }

    /// <summary>
    /// 把拖动项换到 <paramref name="target"/> 格。先退回按下时的原位（撤销上一次互换），
    /// 再与目标格交换——沿途划过的图标因此保持不动。
    /// </summary>
    private void SwapTo(int target)
    {
        if (_dragId is null || target == _dragIndex)
        {
            return;
        }

        if (_dragIndex != _dragOrigin)
        {
            SwapPair(_dragIndex, _dragOrigin);
        }

        if (target != _dragOrigin)
        {
            SwapPair(_dragOrigin, target);
        }

        _dragIndex = target;
        Console.WriteLine($"[drag] swap index={target} id={_dragId}");
    }

    /// <summary>
    /// 交换过滤列表里的两格，同时把主列表里对应两条互换（这样带搜索过滤时也不会错位），
    /// 给被挪动的图标记一段 FLIP 偏移，让它"被挤开"而不是瞬间闪现。
    /// </summary>
    private void SwapPair(int a, int b)
    {
        if (a == b || a < 0 || b < 0 || a >= _filtered.Count || b >= _filtered.Count)
        {
            return;
        }

        var itemA = _filtered[a];
        var itemB = _filtered[b];

        _filtered[a] = itemB;
        _filtered[b] = itemA;

        var masterA = _items.FindIndex(entry => entry.Id == itemA.Id);
        var masterB = _items.FindIndex(entry => entry.Id == itemB.Id);
        if (masterA >= 0 && masterB >= 0)
        {
            _items[masterA] = itemB;
            _items[masterB] = itemA;
        }

        // A 要去 b 格、B 要去 a 格；正在拖的那一枚跟着鼠标走，不需要偏移
        if (itemA.Id != _dragId)
        {
            StartGlide(itemA.Id, SlotDelta(a, b) / _dragScale, FlipGlideSeconds);
        }

        if (itemB.Id != _dragId)
        {
            StartGlide(itemB.Id, SlotDelta(b, a) / _dragScale, FlipGlideSeconds);
        }
    }

    /// <summary>两个格子在屏幕上的位移（像素）。</summary>
    private Vector2 SlotDelta(int from, int to)
    {
        var columns = Math.Max(1, _dragColumns);
        return new Vector2(
            (from % columns - to % columns) * SlotWidth * _dragScale,
            (from / columns - to / columns) * SlotHeight * _dragScale);
    }

    /// <summary>落点格的卡片中心（屏幕坐标）。</summary>
    private Vector2 SlotCenter(int index, Vector2 origin, int columns, float s)
    {
        var column = index % Math.Max(1, columns);
        var row = index / Math.Max(1, columns);
        return origin
               + new Vector2(column * SlotWidth * s, row * SlotHeight * s)
               + new Vector2(CardInset, CardInset) * s
               + new Vector2(CardWidth, CardHeight) * 0.5f * s;
    }

    /// <summary>拖到视口上下边缘时滚一滚，不然长列表根本拖不到看不见的格子。</summary>
    private void AutoScrollWhileDragging(float s, Vector2 mouse)
    {
        var top = ImGuiApi.GetWindowPos().Y;
        var bottom = top + ImGuiApi.GetWindowSize().Y;

        if (mouse.Y < top + AutoScrollEdge * s)
        {
            ImGuiApi.SetScrollY(ImGuiApi.GetScrollY() - AutoScrollStep * s);
        }
        else if (mouse.Y > bottom - AutoScrollEdge * s)
        {
            ImGuiApi.SetScrollY(ImGuiApi.GetScrollY() + AutoScrollStep * s);
        }
    }

    /// <summary>跟手的浮层：画在最后，所以永远在最上层；靠近落点格时被磁吸一点点。</summary>
    private void DrawDragProxy(float s, Vector2 origin, int columns)
    {
        if (_dragId is null)
        {
            return;
        }

        var item = _items.FirstOrDefault(entry => entry.Id == _dragId)
                   ?? _filtered.FirstOrDefault(entry => entry.Id == _dragId);
        if (item is null)
        {
            return;
        }

        var mouse = ImGuiApi.GetIO().MousePos;
        var min = mouse - _dragGrab * s;
        var bodyCenter = min + new Vector2(CardWidth, CardHeight) * 0.5f * s;

        var target = SlotCenter(_dragIndex, origin, columns, s);
        var pull = bodyCenter + MagnetPull(target - bodyCenter);

        DrawCardVisual(item, s, pull, DragLift, 1f, 1f, 1.05f);
    }

    /// <summary>靠近格点时给一个连续的轻微拉力，离开范围自然衰减到 0。</summary>
    private static Vector2 MagnetPull(Vector2 delta)
    {
        var length = delta.Length();
        if (length >= DragMagnetRange)
        {
            return Vector2.Zero;
        }

        return delta * (DragMagnetStrength * (1 - length / DragMagnetRange));
    }

    // ========== 松手 ==========

    private void FinishGridDrag(float s, Vector2 origin, int columns)
    {
        var id = _dragId;
        _dragId = null;
        _dragArmedId = null;
        if (id is null)
        {
            return;
        }

        var changed = _orderAtDragStart is { } before
                      && !before.SequenceEqual(_items.Select(entry => entry.Id));

        var saved = false;
        if (changed)
        {
            saved = SaveItems("reorder");
            _status = saved ? "已调整顺序" : "顺序已调整（只读，未写盘）";
        }

        // 浮层从鼠标位置滑回落点；滑入的同时把"拿起"的放大收回 1.0，落下感更实
        var index = _filtered.FindIndex(entry => entry.Id == id);
        if (index >= 0)
        {
            var mouse = ImGuiApi.GetIO().MousePos;
            var proxyCenter = mouse - _dragGrab * s + new Vector2(CardWidth, CardHeight) * 0.5f * s;
            var delta = proxyCenter - SlotCenter(index, origin, columns, s);
            var distance = delta.Length() / s;
            var duration = Math.Clamp(110 + distance * 0.35f, 140f, 320f) / 1000f;
            StartGlide(id, delta / s, duration, DragLift);
        }

        Console.WriteLine(
            $"[drag] drop id={id} index={index} changed={changed} saved={saved} " +
            $"down={ImGuiApi.IsMouseDown(ImGuiMouseButton.Left)} frames={_frames}");
    }

    /// <summary>不落位、直接回到按下时的样子（切视图、按 Esc 时用）。</summary>
    private void AbortGridDrag()
    {
        var had = _dragId is not null || _dragArmedId is not null;

        if (_orderAtDragStart is { Count: > 0 } order)
        {
            // 拖动中途取消不该留下半个换位：按按下时的顺序还原两张列表
            var rank = new Dictionary<string, int>(StringComparer.Ordinal);
            for (var index = 0; index < order.Count; index++)
            {
                rank[order[index]] = index;
            }

            _items.Sort((left, right) => Rank(left).CompareTo(Rank(right)));
            _filtered.Sort((left, right) => Rank(left).CompareTo(Rank(right)));

            int Rank(DesktopItem item) => rank.TryGetValue(item.Id, out var value) ? value : int.MaxValue;
        }

        _dragId = null;
        _dragArmedId = null;
        _orderAtDragStart = null;
        _cardGlide.Clear();

        if (had)
        {
            Console.WriteLine("[drag] abort");
        }
    }

    // ========== 滑入 / FLIP ==========

    private void StartGlide(string id, Vector2 offset, float duration, float scaleFrom = 1f)
    {
        if (offset.LengthSquared() < 0.25f)
        {
            return;
        }

        _cardGlide[id] = new CardGlide
        {
            Offset = offset,
            Start = _entranceTime,
            Duration = Math.Max(0.08f, duration),
            ScaleFrom = scaleFrom,
        };
    }

    /// <summary>取当前应该施加的偏移（DIP）与缩放补偿；动画结束后自动把这条记录清掉。</summary>
    private void SampleGlide(string id, out Vector2 offset, out float scale)
    {
        offset = Vector2.Zero;
        scale = 1f;

        if (!_cardGlide.TryGetValue(id, out var glide))
        {
            return;
        }

        var progress = Math.Clamp((_entranceTime - glide.Start) / glide.Duration, 0f, 1f);
        if (progress >= 1f)
        {
            _cardGlide.Remove(id);
            return;
        }

        var eased = 1f - MathF.Pow(1f - progress, 3f);
        offset = glide.Offset * (1f - eased);
        scale = glide.ScaleFrom + (1f - glide.ScaleFrom) * eased;
    }
}
