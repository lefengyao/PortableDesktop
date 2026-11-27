using Hexa.NET.ImGui;
using Silk.NET.Input;

namespace Cubit.Apps.PortableDesktop;

/// <summary>
/// Silk.NET 的键 → ImGuiKey 映射。
///
/// 这个宿主原先只接了 <c>KeyChar</c>（字符），没有接按键：结果文本框能"看见"输入的字母，
/// 但退格、方向键、回车全部没反应 —— ImGui 的文本编辑依赖 KeyEvent，字符只负责插入。
/// 键码两边都沿用 GLFW，所以大部分区间可以直接顺序平移。
/// </summary>
internal static class PortKeys
{
    public static bool TryMap(Key key, out ImGuiKey result)
    {
        // GLFW 的 A..Z / 0..9 / F1..F25 都是连续段，顺序平移即可
        if (key >= Key.A && key <= Key.Z)
        {
            result = ImGuiKey.A + (key - Key.A);
            return true;
        }

        if (key >= Key.Number0 && key <= Key.Number9)
        {
            result = ImGuiKey.Key0 + (key - Key.Number0);
            return true;
        }

        if (key >= Key.F1 && key <= Key.F12)
        {
            result = ImGuiKey.F1 + (key - Key.F1);
            return true;
        }

        if (key >= Key.Keypad0 && key <= Key.Keypad9)
        {
            result = ImGuiKey.Keypad0 + (key - Key.Keypad0);
            return true;
        }

        result = key switch
        {
            Key.Space => ImGuiKey.Space,
            Key.Enter => ImGuiKey.Enter,
            Key.KeypadEnter => ImGuiKey.KeypadEnter,
            Key.Tab => ImGuiKey.Tab,
            Key.Backspace => ImGuiKey.Backspace,
            Key.Delete => ImGuiKey.Delete,
            Key.Insert => ImGuiKey.Insert,
            Key.Escape => ImGuiKey.Escape,
            Key.Home => ImGuiKey.Home,
            Key.End => ImGuiKey.End,
            Key.PageUp => ImGuiKey.PageUp,
            Key.PageDown => ImGuiKey.PageDown,
            Key.Left => ImGuiKey.LeftArrow,
            Key.Right => ImGuiKey.RightArrow,
            Key.Up => ImGuiKey.UpArrow,
            Key.Down => ImGuiKey.DownArrow,
            Key.ShiftLeft => ImGuiKey.LeftShift,
            Key.ShiftRight => ImGuiKey.RightShift,
            Key.ControlLeft => ImGuiKey.LeftCtrl,
            Key.ControlRight => ImGuiKey.RightCtrl,
            Key.AltLeft => ImGuiKey.LeftAlt,
            Key.AltRight => ImGuiKey.RightAlt,
            Key.SuperLeft => ImGuiKey.LeftSuper,
            Key.SuperRight => ImGuiKey.RightSuper,
            Key.Menu => ImGuiKey.Menu,
            Key.Comma => ImGuiKey.Comma,
            Key.Period => ImGuiKey.Period,
            Key.Slash => ImGuiKey.Slash,
            Key.Minus => ImGuiKey.Minus,
            Key.Equal => ImGuiKey.Equal,
            Key.Semicolon => ImGuiKey.Semicolon,
            Key.Apostrophe => ImGuiKey.Apostrophe,
            Key.GraveAccent => ImGuiKey.GraveAccent,
            Key.LeftBracket => ImGuiKey.LeftBracket,
            Key.RightBracket => ImGuiKey.RightBracket,
            Key.BackSlash => ImGuiKey.Backslash,
            Key.KeypadDecimal => ImGuiKey.KeypadDecimal,
            Key.KeypadDivide => ImGuiKey.KeypadDivide,
            Key.KeypadMultiply => ImGuiKey.KeypadMultiply,
            Key.KeypadSubtract => ImGuiKey.KeypadSubtract,
            Key.KeypadAdd => ImGuiKey.KeypadAdd,
            Key.KeypadEqual => ImGuiKey.KeypadEqual,
            _ => ImGuiKey.None,
        };

        return result != ImGuiKey.None;
    }
}
