"""核对 Cubit 版的主题调色板和旧版 Themes/*Theme.xaml 是否一致。

两版各有一份颜色：旧版是真源（XAML 资源字典），Cubit 版是手工抄进
ThemePalette.cs 的常量。抄错一个十六进制不会报错、只会慢慢偏色，
这个脚本把两边逐个键比一遍。

用法：python theme-check.py
退出码：0 全一致；1 有差异或解析失败。
"""
import re
import sys
import io

PALETTE = "../PortableDesktop.Cubit/ThemePalette.cs"
THEMES = "../../PortableDesktop/Themes/{0}Theme.xaml"

# C# 属性 → XAML 资源键。渐变画刷取哪一端由 GRADIENT_END 决定。
MAPPING = {
    "WindowTop": ("WindowBackgroundBrush", "first"),
    "WindowBottom": ("WindowBackgroundBrush", "last"),
    "TitleBar": ("TitleBarBackgroundBrush", None),
    "Foreground": ("WindowForegroundBrush", None),
    "Muted": ("TitleBarButtonForegroundBrush", None),
    "Separator": ("SeparatorBrush", None),
    "Card": ("CardBackgroundBrush", "first"),
    "CardHover": ("CardHoverBackgroundBrush", None),
    "CardBorder": ("CardBorderBrush", None),
    "CardHoverBorder": ("CardHoverBorderBrush", None),
    "Plate": ("IconContainerBrush", "first"),
    "PlateHover": ("IconContainerHotBrush", "first"),
    "PlateBorder": ("IconPlateBorderBrush", None),
    "Accent": ("AccentBrush", None),
    "AccentHover": ("AccentHoverBrush", None),
    "AccentSoft": ("AccentSoftBrush", None),
    "TitleBarButtonHover": ("TitleBarButtonHoverBrush", None),
    "ScrollTrack": ("ScrollBarTrackBrush", None),
    "ScrollThumb": ("ScrollBarThumbBrush", None),
    "ZoneBackground": ("ZoneBackgroundBrush", None),
    "ZoneBorder": ("ZoneBorderBrush", None),
    "ZoneHeader": ("ZoneHeaderBrush", None),
    "ZoneText": ("ZoneTextBrush", None),
    "ZoneMutedText": ("ZoneMutedTextBrush", None),
    # 标题栏/工具条/空状态用到的键（2026-11-27 补，1:1 复刻外壳时新增）
    "ComboBg": ("ComboBoxBackgroundBrush", None),
    "ComboBorder": ("ComboBoxBorderBrush", None),
    "EmptyBorder": ("EmptyStateBorderBrush", None),
    "EmptyForeground": ("EmptyStateForegroundBrush", None),
    "EmptyTitle": ("EmptyStateTitleBrush", None),
    "DropOverlay": ("DropOverlayBrush", None),
}


def parse_palette():
    text = io.open(PALETTE, encoding="utf-8").read()
    themes = {}
    # private static ThemePalette Light() => new("Light") { ... };
    for match in re.finditer(r'new\("(\w+)"\)\s*\{(.*?)\n    \};', text, re.S):
        name, body = match.group(1), match.group(2)
        colors = {k: int(v, 16) for k, v in re.findall(r"(\w+) = Rgb\(0x([0-9A-Fa-f]{6})\)", body)}
        themes[name] = colors
    return themes


def parse_xaml(name):
    path = THEMES.format(name)
    text = io.open(path, encoding="utf-8").read()
    values = {}

    # 渐变画刷：<LinearGradientBrush x:Key="X" ...> ... <GradientStop Color="#AABBCC" .../> ...
    for key, body in re.findall(
        r'<LinearGradientBrush x:Key="(\w+)"[^>]*>(.*?)</LinearGradientBrush>', text, re.S
    ):
        stops = re.findall(r'<GradientStop Color="#([0-9A-Fa-f]{6,8})"', body)
        if stops:
            values[key] = (int(stops[0][-6:], 16), int(stops[-1][-6:], 16))

    for key, color in re.findall(r'<SolidColorBrush x:Key="(\w+)" Color="#([0-9A-Fa-f]{6,8})"', text):
        values[key] = int(color[-6:], 16)

    return values


def main():
    palette = parse_palette()
    if not palette:
        print(f"没从 {PALETTE} 解析出任何主题——格式变了？")
        return 1

    failed = 0
    for name in ("Light", "Pink", "Acrylic", "Green"):
        if name not in palette:
            print(f"[{name}] 调色板缺失")
            failed += 1
            continue
        xaml = parse_xaml(name)
        if not xaml:
            print(f"[{name}] 没解析出 XAML 颜色：{THEMES.format(name)}")
            failed += 1
            continue

        diffs = []
        for prop, (key, end) in MAPPING.items():
            got = palette[name].get(prop)
            raw = xaml.get(key)
            if got is None:
                diffs.append(f"{prop}: 调色板里没有这个属性")
                continue
            if raw is None:
                diffs.append(f"{prop}: XAML 里没有 {key}")
                continue
            expected = raw if isinstance(raw, int) else (raw[0] if end == "first" else raw[1])
            if got != expected:
                diffs.append(f"{prop}: C# #{got:06X} != {key} #{expected:06X}")

        if diffs:
            failed += 1
            print(f"[{name}] {len(diffs)} 处不一致")
            for line in diffs:
                print("    " + line)
        else:
            print(f"[{name}] {len(MAPPING)} 个键全部一致")

    # 调色板里多出来的主题：目前只允许 Dark（本版新增，旧版没有 XAML 可比）。
    # 不比对颜色，但必须键齐全——漏一个键在界面上就是一块黑或者透明。
    for name in sorted(set(palette) - {"Light", "Pink", "Acrylic", "Green"}):
        if name != "Dark":
            print(f"[{name}] 未知主题：旧版没有对应 XAML，应当是笔误")
            failed += 1
            continue
        missing = [key for key in MAPPING if key not in palette[name]]
        if missing:
            print(f"[Dark] 缺 {len(missing)} 个键：{', '.join(missing)}")
            failed += 1
        else:
            print(f"[Dark] {len(MAPPING)} 个键齐全（本版新增，无 XAML 可比，跳过色值比对）")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
