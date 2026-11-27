# 便携桌面 · Cubit 实践版

用 Cubit 引擎内核重做便携桌面的界面层，验证「引擎能不能当桌面工具的内核用」。

**2026-11-27 起，这里是唯一主线。** 旧版 WPF 宿主已退役，代码与 XAML 原样存档在
`git tag legacy-wpf-v1`（`git show legacy-wpf-v1:PortableDesktop/MainWindow.xaml` 随时取回对照）；
其中与界面无关的纯逻辑抽成了 `PortableDesktop.Core` 类库，77 个单测继续跟着跑。
本目录做到「界面一比一、能点、能拖、能启动、分区可编辑」；
写盘只碰 `zones.json` 与条目的归属三字段，其余旧版数据只读，
自己的界面状态（主题 / 视图）记在 `%LocalAppData%\PortableDesktop.Cubit\state.json`。

![Cubit 实践版界面](docs/cubit-grid.png)

左上角 14 倍放大：圆角与窗口外侧投影都来自 DWM，不是自己画的：

![圆角与阴影](docs/cubit-corner.png)

## 跑起来

```bash
cd cubit-port/PortableDesktop.Cubit
dotnet run
```

- 默认读 `%LocalAppData%\PortableDesktop`（可用 `PORTABLE_DESKTOP_DATA` 环境变量或 `--data-dir <路径>` 指定）
- **不弹控制台**：产物是 Windows 子系统（`OutputType=WinExe`）。日志不靠控制台——`Main` 开头就把
  `Console.Out/Error` 重定向到 `cubit-port.log`，所以双击、`dotnet run`、探针启动都没有黑框，
  输出照旧写在文件里（`--dialog-report` 的输出也走同一条重定向）
- 窗口位置、尺寸沿用旧版 `settings.json`；主题默认跟随系统深浅色（见下）
- 日志写在可执行文件旁边的 `cubit-port.log`；那儿写不了（例如被放进只读目录）就退到
  `%LocalAppData%\PortableDesktop.Cubit\cubit-port.log`，两处都不行时静默运行
- `--frame=system` 退回系统标题栏（对照排查用）
- `--translucent` 透明外观：面板四周留白，桌面透出来（见下图）
- `--acrylic` 真毛玻璃：给窗口挂 Windows 亚克力材质（模糊 + 染色），隐含 `--translucent`
- `--acrylic-alpha=0..255` 调整亚克力的染色强度（默认 0x99，探针比效果用）
- `--theme=<Id>` 指定主题（`Light` / `Dark` / `Pink` / `Acrylic` / `Green`），覆盖一切来源（抓图自检用）
- `--system-dark=true|false` 把"系统当前是深是浅"固定成指定值（探针用；不传就读注册表）
- `--no-follow-system` 关掉跟随系统，主题退回旧版 `settings.json`（对照测试用）；
  同时不挂 `WM_SETTINGCHANGE` 监听
- 环境变量 `PORTABLE_DESKTOP_CUBIT_SYSTEM_THEME=<文件>` 用文件代替注册表当"系统深浅色"来源，
  文件里写 `dark` / `light`。改文件再发 `WM_SETTINGCHANGE` 就能模拟系统切换，
  **不用改用户的真实主题**（探针专用）
- `--no-launch` 禁止点击启动目标程序（跑探针时务必带上，否则误点会把真实应用拉起来）
- `--search=<关键字>` 带初始关键字启动，并把焦点给搜索框（验证过滤与按键通路的自检口）
- `--zones` 启动即进入分区视图（工具栏第二个按钮也能随时切换）
- `--drop-test=<路径>` 自检用：启动后把该路径当成"刚拖进来"处理一遍。OS 的拖放投递没法在脚本里伪造
  （HDROP 是进程内句柄），所以这里只验"收到路径之后"的那一半
- `--topmost` 窗口置顶（抓图探针用，正常外观不需要）
- `--no-state` 不读也不写本版状态文件（等同"每次都是第一次运行"，对照测试用）
- `--state-file <路径>` 把状态文件放到指定位置（探针用临时目录）；也可用 `PORTABLE_DESKTOP_CUBIT_STATE`
- `--no-zone-write` 分区只读：拖动/缩放/增删都只在内存里生效，不碰 `zones.json`（对照测试、演示用）
- `--log-input` 把收到的每个字符打进日志（排查"输入框没反应"时用；平时别开）

![透明面板](docs/cubit-translucent.png)

透明走的是交换链预乘合成（`CompositeAlpha = PreMultiplied`），不是 WPF 的 layered window：
窗口不是分层的，命中测试、圆角、DWM 投影都照常工作。

## 打包

```powershell
.\pack.ps1            # dist\win-x64\PortableDesktop.Cubit.exe（单个文件，38MB）
.\pack.ps1 -Zip       # 再打一份 win-x64.zip（33MB，便于传给别人）
.\pack.ps1 -Framework # 依赖运行时的小体积版（目标机器装 .NET 9 运行时即可，不用 Desktop 版）
```

产物是**自包含单文件**：目标机器不需要装 .NET，双击就能跑。两个参数不能省：

| 参数 | 为什么 |
| --- | --- |
| `IncludeNativeLibrariesForSelfExtract=true` | GLFW 和 cimgui 是原生库，得能从 exe 里解出来 |
| `EnableCompressionInSingleFile=true` | 不压缩 80MB，压缩后 38MB（省 52%） |

单文件第一次启动会把 `glfw3.dll` / `cimgui.dll` 解到 `%TEMP%\.net\PortableDesktop.Cubit\<哈希>\`
（之后复用），所以首启比冷启多几十毫秒。

这里有个坑值得记下来：光带上面两个参数，程序一启动就抛
`PlatformNotSupportedException: Couldn't find a suitable window platform`。
原因是 `Silk.NET` 和 `Hexa.NET` 都是用 `NativeLibrary.Load("glfw3")` **按裸名**找 dll，
搜索路径只有 exe 所在目录和系统目录，而单文件把原生库解到了临时目录，两边对不上。
`Program.PreloadBundledNativeLibraries()` 在启动最前面把宿主给出的
`NATIVE_DLL_SEARCH_DIRECTORIES` 里那两个库按绝对路径先载进进程，之后按裸名查找就命中已加载的模块。
这段在普通 `dotnet run` 下是空转。

### 为什么没有安装包

试过用 WiX 6 做 MSI（照旧版 `installer/` 那套，加 Burn 引导程序），结论是不做：

- **旧版的 perUser 复现不出来。** 旧版装 `%LocalAppData%\Programs`、不请求管理员。
  同样写法在 WiX 6 上产出的 MSI 会被 Windows Installer 判成 "UAC compliant package"，
  引擎初始化时直接删掉 `ALLUSERS=2`、忽略 `MSIINSTALLPERUSER`（日志实证：
  `PROPERTY CHANGE: Deleting ALLUSERS ... Its current value is '2'`），实际退化成 perMachine。
  显式写属性、`WixUI_Advanced` + `WixUISupportPerUser`、`InstallerVersion=300` 都试过，都没变。
- **perMachine 装 `%ProgramFiles%` 能装，但代价是两道 UAC**（装一次、卸一次），
  且装进去后普通用户对安装目录没有写权限——日志写不进去会让程序直接起不来
  （现在已改成写不了就退到 `%LocalAppData%`）。

对一个 38MB 的小工具来说，单文件双击即用已经是最省事的形态，
不值得为"出现在应用和功能里"多背两次提权。

## 界面一比一

外形不再"看着差不多"：尺寸全部照旧版 XAML 抄（`MainWindow.xaml` / `ItemCard.xaml` / `ZonePanel.xaml`
是唯一真源，改旧版这边跟着改）：

| 块 | 旧版 XAML | 这里 |
|---|---|---|
| 标题栏 | 48 高；Logo 24 圆角 8、标题 13 号、计数徽章 18 高 | `TitleBarHeight = 48` |
| 主题下拉 | 92×32，圆角 7 | 同 |
| 窗口按钮 | 三个 32×32，10 号 MDL2 字形（E921 / E922 / E8BB） | 同（引擎提供图标字体） |
| 视图工具条 | 34 高；分段控件 24 高、每段最小 46 宽 | `ToolbarHeight = 34`、`SegmentHeight = 24` |
| 卡片 | 槽位 108×120，卡片 98×110（四边缩进 5），圆角 16 | 同 |
| 图标底板 | 56，圆角 18，图标 32 | 同 |
| 名称 | 12 号，最宽 84，超出省略 | `Ellipsize(name, 84 * s)` |
| 空状态 | 252×158 虚线框，dash 5 / gap 4，呼吸 1.7s | 同 |

动效按旧版 `PlayEntrance` 与触发器的时间常数重写——ImGui 没有动画系统，用"目标值 + `MoveTowards`"
复现同样的手感：

- 悬停放大到 1.055（160ms 进 / 220ms 出），按下回缩到 0.94（70ms）
- 入场：前 14 张按 30ms 错峰，240ms 淡入 + 上浮 10；**拖入文件成功后整片重播一轮**（旧版
  `ReloadItems()` 把每张 `ItemCard` 都重建、`Loaded` 再播一次，观感就是"所有图标刷新了一轮"）；
  命中区按**缩放后**的矩形算，边缘也点得到
- 启动：260ms 整窗淡入 + 14 DIP 上浮（340ms，CubicEase 缓出）。上浮由外壳挪窗口实现——
  ImGui 没有全局 transform，不透明窗口里也没有"面板之外"的画布可画
- 悬停 0.45s 后弹提示框（显示完整目标路径）；右键菜单三项：打开 / 打开所在文件夹 / 从面板移除

![悬停：放大 + 路径提示](docs/cubit-hover.png)

![右键菜单](docs/cubit-context-menu.png)

一条路径都没有时给虚线框 + 一键新建（副标题写清支持什么、怎么切分区）：

![空状态](docs/cubit-empty-state.png)

把文件拖进窗口就多一条：`.exe` / `.lnk` / 文件夹都认，`.lnk` 走旧版的 `ShortcutParser` 取目标，
按 `TargetPath` 忽略大小写去重，加完立刻落盘（分区视图下新条目归到一个分区）。

**经典网格里拖动换位**（旧版 `MainWindow.GridDrag.cs` 的交互模型）：

![拖动换位：浮层跟手 + 原位幽灵](docs/cubit-drag.png)

- 按住移动超过 4 DIP 才进入拖动，单击启动不受影响（松手才算点击）
- 拖动中的卡片放大 1.04 跟手，原格子留一枚 0.26 不透明的幽灵，它停在哪格就是哪格
- 越过半格就**与目标格互换**（不是插入）：一路划过去，沿途图标不会整排顺移
- 松手时浮层滑回落点（110 + 距离×0.35，夹在 140..320ms），顺序写回 `items.json`
- 拖到视口上下 44px 内自动滚动；按 Esc 或切到分区视图则整段撤销，不留半个换位

## 主题

四套配色与旧版 `PortableDesktop/Themes/*Theme.xaml` 一一对应（浅色 / 粉色 / 毛玻璃 / 护眼绿），
外加本版新增的**深色**（旧版没有）。工具栏右上角的色点按钮可以当场切换：

![五套主题](docs/cubit-themes-sheet.png)

- 颜色抄在 `ThemePalette.cs` 里，属性注释标了对应的 XAML 键名；`python probes/theme-check.py`
  逐值比对两边（30 个键 × 4 套 = 120 个值全等才算过），抄错一个十六进制就会被报出来
- 深色没有 XAML 可比：脚本只校验它的 30 个键齐全（漏键在界面上就是一块黑或透明），
  色值用 `python probes/dark-probe.py` 直接量像素——深色窗口平均亮度 43.0、浅色 243.5，
  差 200 以上才算真的换了底，顺带确认深色下文字/图标仍画出（高亮像素 1.6%，不是一块黑板）
- 深色是本版独有的，**不能**加进共享的 `ThemeCatalog`：旧版 WPF 会按 id 去找
  `DarkTheme.xaml`，找不到直接崩。清单放在 `PortThemes.cs`，共享模型保持原样
- 旧版的 `AcrylicTheme` 只是"蓝灰配色"，并没有真毛玻璃——窗口透明是 `AllowsTransparency` 的事，
  与主题无关。这里照实复刻颜色，真半透明仍然归 `--translucent` 管
- **会记住**：切换后写进本版自己的 `state.json`，下次启动沿用；旧版 `settings.json` 一个字节都不动。
  优先级是 `--theme=` > 本版 `state.json` > **跟随系统** > 旧版 `settings.json`

### 真毛玻璃（DWM 亚克力）

`--acrylic` 把窗口交给 DWM 的亚克力材质：背景被模糊、再叠一层按当前主题算出来的染色。
材质画在窗口**之下**，所以只有界面没画东西的地方才看得见——这也是它隐含 `--translucent` 的原因，
而且面板那一层也压到了 0.78 不透明，玻璃才能透上来（否则只剩四周 12 像素的一圈，等于没开）。

左边是只透明白底（棋盘清清楚楚照原样透过来），右边开了 `--acrylic`（模糊 + 染色，棋盘糊成一片灰）：

![亚克力对照](docs/cubit-acrylic-compare.png)

深色主题下最明显（深色玻璃能透出背后的色晕，浅色主题在浅色桌面上几乎看不出差别）：

![深色亚克力](docs/cubit-acrylic-dark.png)
![浅色亚克力](docs/cubit-acrylic-light.png)

几个实现事实：

- 接口是 `SetWindowCompositionAttribute` + `ACCENT_ENABLE_ACRYLICBLURBEHIND`（未写进文档，Win10 1803 起一直可用）；
  引擎封装在 `Cubit.Desktop.WindowBackdrop`，非 Windows 返回 false，调用方不用判断平台
- 染色值按主题的窗口底色算（alpha 0x99），所以浅色是白玻璃、深色是黑玻璃、粉色带粉；
  换主题时会重设一次，不然玻璃色调会留在上一套颜色上
- 标题栏在亚克力模式下**不再单独铺一层**：面板底色已经半透，再叠一层会把 alpha 合成到 0.96，等于又变回不透明

### 跟随系统深色

Windows 设成深色、而你又没手动选过主题时，直接开在深色上，不用每次点一遍：

| 情况 | 结果 | 日志里的来源 |
| --- | --- | --- |
| 没选过，系统深色 | `Dark` | 跟随系统（深色） |
| 没选过，系统浅色 | `Light` | 跟随系统（浅色） |
| 本版选过粉色 | `Pink` | 本版 state.json |
| 正式版选过护眼绿 | `Green` | 旧版 settings.json |
| 带 `--theme=X` | `X` | --theme |
| 带 `--no-follow-system` | 旧版设置 | 旧版 settings.json |

几个刻意的取舍：

- **只在"谁都没选过"时接管**。旧版把默认主题记成 `Light`，记成别的说明正式版用户选过——
  那边是显式选择，不该被系统深浅色覆盖（否则正式版选了粉色，这边一开就变深色）
- **只记"跟不跟"，不记"跟到哪"**：跟随状态下 `state.json` 的 `Theme` 为 `null`；
  下次系统换回浅色，这边也跟着变回去
- **运行中跟着变**：挂 `WM_SETTINGCHANGE`（复用引擎的 `SystemThemeWatcher`），系统切深/切浅后
  下一帧换配色，不写 `state.json`；连发的多条消息由监听内部 200ms 节流，值没变就什么都不做
- 手动选过之后想回到自动：弹层最后一行「跟随系统 · 深色/浅色」，选中即清掉记忆

![弹层里的跟随系统入口](docs/system-theme-popup.png)

点了「跟随系统 · 深色」之后（系统深色、本机原本是粉色记忆）：

![切到跟随系统后变深色](docs/system-theme-followed.png)

程序开着的时候改系统主题，界面自己跟着变（`light` 起、改成 `dark`、发一条 `WM_SETTINGCHANGE`）：

![运行中切到深色](docs/live-theme-dark.png)

手动选过之后仍然会记住（下图是重启后的样子，粉色主题 + 分区视图都是上次选的）：

![重启后恢复主题与视图](docs/cubit-state-restored.png)

## 分区视图

旧版的「分区」模式：每个分区是一块圆角容器，卡片按 108×120 的格子摆在里面。
这里复用旧版的 `ZoneLayout` 纯函数（网格、找空位、不重叠推挤、缩放收敛），只把 WPF 的
拖拽层换成 ImGui：

![分区视图](docs/cubit-zones.png)

标题栏右侧是计数徽章与删除键（×），双击标题栏原地重命名。**默认锁住**：点工具栏「编辑」才出现
四角手柄与强调描边、才能拖动和缩放，点「完成」回到只读（切回图标网格也自动退出）——
和旧版一样，防止手滑把分区挪走：

![编辑态：描边 + 四角手柄 + 整理/完成](docs/cubit-zones-editable.png)

![滚动到第二个分区](docs/cubit-zones-scrolled.png)

深色主题下的分区（分区底色比窗口略亮、卡片再亮一档，三层不糊在一起）：

![深色分区](docs/cubit-zones-dark.png)

- 读 `zones.json` 与条目里的 `ZoneId`/`X`/`Y`；指向已删分区的条目会归位到第一个分区
- 分区装不下时按 `ZoneLayout.SizeFor` 先长高再长宽，修正结果**会写回** `zones.json`（与旧版
  `EnsureFits → UpdateGeometry` 同口径），否则每次启动都要重算、卡片位置也会跟着漂
- 拖标题栏移动、拖右下角圆点缩放；被邻居挡住就停住，永远保留 12px 缝隙。松手时落盘
- 编辑态多一个「整理」：逐区按 `LayoutZoneCards` 重排一遍消除空洞，位置真变了才写盘
  （先和拖动前的槽位快照比对，没挪动就不碰文件）
- 空白处双击直接新建分区（与工具栏「+」等价，旧版 `AddZoneButton` 的提示语就是这么写的）
- 工具栏中间的 2×2 方块按钮切换「经典网格 / 分区」；启动时优先沿用本版 `state.json`，
  没切过才回落到旧版 `settings.ZonesEnabled`

### 拖动图标（同区互换 / 跨区搬移）

按住卡片移动超过 4 DIP 就进入拖动：卡片放大 1.04 跟手，原格留一枚幽灵，
鼠标所在的分区亮起强调色描边，落点格画一个虚线框。松手落在虚线框上：

![拖动分区里的图标](docs/cubit-zone-drag.png)

- 落点 = 鼠标正下方**最近的格**（不看有没有人占），所以虚线框永远跟手、不会临门换格
- 目标格已经有人：同区就**互换**（它回到你原来那一格，不需要额外空间），
  跨区就把它顺延到本区的空格
- 目标区真的满了：拒绝落点、状态栏提示，卡片回原位。旧版这时会撑大分区，
  这里选择拒绝——一次误拖就把整片布局改大，代价比"这一次没放进去"高
- 松手写 `items.json` 的 `ZoneId`/`X`/`Y`（与旧版 `AssignToZone` 同口径）；
  拖到分区外松手什么都不写，按 Esc 同样整段撤销
- 单击仍然是启动（松手才算点击），拖动期间不会顺手把程序拉起来

### 新建 / 重命名 / 删除

| 操作 | 入口 |
|---|---|
| 新建 | 工具栏「+」（分区视图下语义变成"新建分区"）；空状态里也有一个「＋ 新建分区」按钮 |
| 重命名 | 双击分区标题栏，原地变成输入框：Enter 提交、Esc 取消、点到别处也算提交 |
| 删除 | 分区标题栏右侧的 ×，弹确认框并写明"其中 N 个图标会移到哪个分区" |

- 新建的分区尺寸从 4 列宽起算，先找空地，实在没地方就排到最下方（世界向下长，滚动可见），
  绝不会压在已有分区上；建完直接进入重命名，和旧版一致
- 删除分区时，里面的卡片全部迁到第一个其他分区（先给目标撑够容量再找空槽），
  `items.json` 的 `ZoneId`/`X`/`Y` 一起写 —— 不写的话旧版会读到指向已删分区的条目，
  把它们打回"未分区"，用户下次打开就发现图标跑散了
- 至少保留一个分区：只剩一个时点 × 只提示、不改文件（旧版同款限制，想去掉分区请切回经典网格）

### 写盘的安全线

- 只写 `zones.json`，以及删除分区时写 `items.json` 的归属三字段；其余字段原样保留
- **第一次写入前**把原文件复制成 `zones.json.bak`（每次运行一份，不覆盖历史；
  写第二次时再备份就等于备份"改过之后"的样子，救不回来）
- 空分区列表拒绝写入（删最后一个分区在 UI 层已被拦住，写盘函数再挡一次）
- 数据目录不存在时什么都不写：旧版没初始化过，这里不替它建目录
- 任何一步 IOException/无权限都只记日志 + 状态栏提示，不把程序带崩

探针用隔离数据目录跑（临时造分区 + 条目，跑完删掉），真鼠标走完整流程：

```bash
python probes/zone-probe.py --shot docs/cubit-zones-probe.png   # 拖动 / 缩放 / 视图切换
python probes/zone-edit-probe.py                               # 新建 / 重命名 / 删除 / 落盘 / 只读对照
python probes/zone-drag-probe.py                               # 分区内拖动：同区互换 / 跨区搬移 / 空白不写盘
```

![探针布局：两个小分区](docs/cubit-zones-probe.png)

## 自检（不需要鼠标）

```bash
./PortableDesktop.Cubit.exe --frame-report    # 窗口外壳：样式位、圆角、命中测试、最大化/还原
./PortableDesktop.Cubit.exe --dialog-report   # 原生文件对话框：自动取消 + 自动确认
./PortableDesktop.Cubit.exe --alpha-report    # 透明合成：清屏 alpha=0，配合 alpha-shot.py 抓屏判定
python probes/frame-probe.py                  # 端到端真鼠标：拖动/双击最大化/还原/拉伸/三个按钮/关闭
python probes/button-probe.py                 # 单项真鼠标：先归一化窗口状态，再逐个验证按钮
python probes/region-probe.py                 # 圆角对可命中区域的影响（逐点查 WindowFromPoint 与 HT*）
python probes/alpha-shot.py                   # 按窗口矩形抓整屏，判定透明是否生效（含窗口内外采样）
python probes/theme-probe.py                  # 真鼠标点主题按钮 → 点选单 → 验日志与画面都变了（自带启动）
python probes/system-theme-probe.py           # 跟随系统：深/浅 × 有/无手动选择 的全部组合 + 弹层入口
python probes/live-theme-probe.py             # 运行中跟随：改"假系统主题"文件 + WM_SETTINGCHANGE，7 组用例
python probes/acrylic-probe.py --shot docs    # 亚克力：自铺 4px 棋盘背景，量"模糊前/后"的高频能量
python probes/theme-check.py                  # 逐值比对 ThemePalette.cs 与旧版 Themes/*.xaml
python probes/zone-probe.py                   # 分区视图：真鼠标拖动/缩放/视图切换（隔离数据目录）
python probes/zone-edit-probe.py              # 分区编辑：拖动/缩放写盘 + .bak、新建、重命名、删除迁移、拒删最后一个、--no-zone-write
python probes/zone-drag-probe.py              # 分区内拖动图标：同区互换、跨区搬移、空白不写盘、单击仍启动
python probes/dark-probe.py --all --shot docs  # 五套主题逐个启动抓图，并量化深/浅底的亮度差
python probes/state-probe.py                  # 主题/视图记忆：切→写盘→重启恢复，三次启动全自动
python probes/launch-probe.py                 # 真鼠标点卡片启动目标：一次性 .bat 写标记文件，含 --no-launch 对照
python probes/drop-probe.py                   # 拖入文件：--drop-test 两轮，新增 1 条 / 重复 added=0
python probes/list-entrance-probe.py          # 拖入后整表重播入场：--drop-delay=5 触发，日志 + 连续抓帧
python probes/reorder-probe.py                # 经典网格拖动换位：真鼠标拖两格 → 换位 → 写盘；含只读对照
python probes/parity-probe.py                 # 一比一收尾项：图标字体、启动上浮 28px(200%)、提示框 320 折行、菜单图标
python probes/ui-shot.py 输出.png [--hover-card|--right-click-card|--click-edit|--scroll]
python probes/ui-shot.py 输出.png --drag      # 经典网格拖动中（自动复制数据到临时目录，绝不碰真实 items.json）
python probes/ui-shot.py 输出.png --zone-drag # 分区内拖动中（浮层 + 落点虚线 + 目标区高亮同框）
                                              # 坐标从 [hit] / [zone-screen] 日志读，文档里的图出自这里
python probes/rect-shot.py 输出.png            # 按窗口矩形抓图（逐主题留档用）
```

真鼠标探针需要可交互桌面：会话停在屏保桌面时 `mouse_event` 送不到窗口，全部会落空。
跑探针时窗口要么置顶（`--topmost`），要么自己点到最前——跨进程 `SetForegroundWindow` 经常被系统拒掉，
截图里看到的就可能是别的窗口。

## 目前做到什么

| 能力 | 状态 |
|---|---|
| 窗口 + Vulkan + ImGui 渲染 | 已验证（200% DPI，交换链 1824×1396） |
| 读取旧版 `items.json`（34 条真实数据） | 已验证 |
| Shell 图标提取 → RGBA8 纹理 | 已验证（`SHGetFileInfo` + `GetDIBits`，含 mask 回退） |
| 中文字体 / 缩放 / 鼠标命中 | 已验证（悬停高亮与 tooltip 路径准确） |
| 窗口位置尺寸恢复 | 已验证（172,52 / 912×698 逻辑） |
| **无边框 + 自绘标题栏 + 系统圆角** | 已验证（样式位、命中码、最大化后客户区=工作区、圆角与阴影有截图） |
| **窗口交互（真鼠标）** | 已验证（拖标题栏、双击最大化/还原、四边拉伸、最小化、关闭、最小尺寸下限 648×800） |
| **原生文件选择器（含文件夹、多选）** | 已验证（取消返回 null、确认返回真实路径） |
| **透明合成（预乘 alpha）** | 已验证（交换链带 alpha、清屏 alpha=0 真的透出桌面；不透明对照可复现） |
| **点击启动目标程序** | 已验证（隔离目录 + 一次性 `.bat` 写标记文件；`--no-launch` 对照确实拦得住） |
| **搜索过滤** | 已验证（关键字输入真的进了输入框，`god`→1/34、`xy`→0/34，界面同步更新） |
| **五套主题 + 运行时切换** | 已验证（启动按 `--theme` / 记忆 / 系统深浅色 / 旧版设置取；真鼠标点按钮→六行弹层→切换；120 个色值与 XAML 全等，深色 30 键齐全 + 像素亮度实测） |
| **分区视图（移动 / 缩放 / 切换）** | 已验证（2 区 34 项真实数据渲染；探针真鼠标拖 +50 DIP、缩放 +20 DIP、不压邻居、按钮切模式） |
| **分区编辑（新建 / 重命名 / 删除 / 落盘）** | 已验证（拖动/缩放写回 `zones.json` + 首写备份 `.bak`；新建自动命名并进入重命名；改名写盘；删分区把卡片迁到另一区并同步 `items.json`；拒删最后一个；`--no-zone-write` 一字节不动） |
| **键盘输入（字符 + 按键）** | 已验证（`KeyChar` 负责插入文字，`KeyEvent` 补齐退格/回车/方向键/修饰键——原先只有前者，文本框能看见字却按不动任何键） |
| **主题 / 视图记忆** | 已验证（切粉色 + 切分区 → 写 state.json → 重启原样恢复；`--no-state` 回落旧版设置） |
| **跟随系统深色** | 已验证（深/浅 × 未选过/本版选过/旧版选过/`--no-follow-system`/`--theme` 共 12 项；弹层入口点一下清掉记忆并重启仍跟随） |
| **运行中跟随系统** | 已验证（开着窗口改系统深浅色 → 下一帧换配色，亮度 247.7 → 33.3；连发 5 条只切一次；手动选过/关掉跟随/固定输入三种情况都不被改写） |
| **真毛玻璃（亚克力）** | 已验证（棋盘背景下的留白高频能量 270.8 → 61.7，模糊确实生效；深色玻璃亮度 190 → 44；换主题会重设染色） |
| **界面一比一（外壳 / 工具条 / 卡片）** | 已验证（标题栏 48、工具条 34、卡片 98×110、图标底板 56、名称 12 号/84 宽，逐项对齐 XAML；悬停 1.055/160ms、按下 0.94/70ms、入场 30ms 错峰也按旧版常数复现） |
| **空状态 / 右键菜单 / 拖入文件** | 已验证（虚线框 252×158 + 呼吸；菜单三项可点且主题化；`--drop-test` 两轮：新增 1 条、重复 added=0 且提示"已经在面板里了"） |
| **界面字体（字族 / 字重）** | 已验证（引擎按 WPF 的字体链装配：英文数字 `Segoe UI`、中文 `微软雅黑` MergeMode 并进去；标题类文案另装一份 `Segoe UI Semibold + 雅黑 Bold`，对应旧版 `FontWeight="SemiBold"` 的 6 处；系统缺字体时逐级回退，不缺字不崩） |
| **图标字体（菜单 / 空状态 / 遮罩 / 窗按钮）** | 已验证（引擎装 `Segoe MDL2 Assets` 44px，界面直接写 `\uE8E5`；`parity-probe` 量菜单图标列的墨迹，`[icon-font] available=True`） |
| **启动上浮 14 DIP / 340ms** | 已验证（外壳 `MoveTo` 逐帧挪窗口；`parity-probe` 实测 200% 缩放下从 +28px 单调落回，误差 0px） |
| **提示框折行 / 弹层阴影** | 已验证（`BeginTooltip` + 折行 300，宽度封在 320 DIP；菜单与主题弹层按 XAML 的 blur/depth/opacity 画出柔边阴影） |
| **拖入文件时的整片遮罩** | 已验证（OLE `IDropTarget` 挂上窗口：`RegisterDragDrop` 返回 S_OK、`OleDropTargetInterface` 属性非零；遮罩照 XAML 画 —— 内容区染色 0.13 + 236×152 虚线框（虚线 12/8）+ 下载图标 + 「释放以添加到面板」；逐像素比对：差异恰好从内容区顶边开始，标题栏与工具条一处未变。真手势拖放见下方「手工验收」） |
| **分区编辑态（锁 / 编辑 / 整理）** | 已验证（没点「编辑」拖不动，点开才出四角手柄与描边；「整理」重排后写盘，无位移不写；空白双击新建） |
| **分区内拖动图标** | 已验证（真鼠标拖两格 → 同区互换并写盘；跨区后 `ZoneId` 改成目标区、落点 (108,120)；拖到空白处文件一字节不动；单击仍启动） |
| **经典网格拖动换位** | 已验证（真鼠标拖两格 → `swap index=2` → `drop changed=True saved=True`，`items.json` 第一条换成原来第三条；拖动不触发启动、单击仍触发；`--no-zone-write` 下顺序只改内存不写盘） |

### 已知限制

- **右下角贴边 10px 处抓不到拉伸**。Win11 圆角把窗口角切掉一块，该点已经不属于窗口，
  鼠标落到桌面（`WindowFromPoint` 返回 False），所以拖不动。四边与其余角区正常。
  原生窗口靠非客户区边框避开了这个坑，而 `WM_NCCALCSIZE` 已经把非客户区去掉。
  想从角上拉，从距角 16px 以外起手即可；`ResizeBorder` 调大会改善，但会侵占标题栏可拖区。
- **半透明只做到了固定几处**。预乘合成要求 RGB ≤ alpha，而 ImGui 输出的是直通 alpha，
  所以半透明填充由 `Fade()` 自己预乘（面板、卡片、搜索框、圆形按钮），alpha 写死在 0.78/0.92。
  没有做"任意控件任意透明度"，也没做全屏预乘 pass（真要做，改 ImGui 混合模式更干净）。
- **驱动上报的合成能力不要缓存**。`SupportedCompositeAlpha` 在同一次运行里会变：
  首次建链报"支持预乘"，建过一次不透明交换链后再查就只剩 Opaque。每次建链现查。

## 刻意没做的

- **旧版数据只写「分区」相关字段**：`zones.json` 全字段、`items.json` 的 `ZoneId`/`X`/`Y`；
  `settings.json` 从不写。本版自己的 `state.json`（主题、视图）删掉即回到跟旧版设置走
- 托盘图标（旧版也没有，不在复刻范围内）
- 搜索在分区视图里不生效（分区视图展示的是完整布局，不是过滤结果）

## 与旧版仍有差异的地方

一比一是指「照着 XAML 的数值逐块对齐」，不是「像素级不可区分」。原先列在这里的四项——启动上浮、右键菜单图标、提示框折行、窗口外阴影——已经逐项收掉（做法见下），剩两处真正的取舍：

| 差异 | 旧版 | 这里 | 说明 |
| --- | --- | --- | --- |
| 字体栅格化 | WPF 用矢量字形，10 / 12 / 13.5 号都是按当前 DPI 原生光栅化 | 位图图集按 18px 栅格化，界面字号靠缩放取用 | ImGui 的字体只有"图集里的那一档"是真的。正文 12–14 号在 200% 缩放下要被放大到 24–28px，边缘会比 WPF 略软。把基础字号提到 28–32 能解决，但汉字全范围有两万多个字形、还要再装一份半粗，图集会直接顶满 4096 纹理并拖慢启动，所以先取 18。真要更锐，下一步是收窄汉字范围按常用字集装载，再提字号 |
| 窗口外阴影 | `DropShadowEffect` blur 30 / depth 6 / 25% | 无 | **旧版其实也看不到**：`AllowsTransparency=True` 是分层窗口，根 `Border` 铺满整个窗口，投影被窗口边界裁掉了。实测（起两个实例逐像素比窗口外一圈）亮度差全为 0，所以这里保持没有才是一比一 |

收掉的五项：

| 项 | 怎么做到的 |
| --- | --- |
| 拖入文件后整表重播入场 | **界面层**：拖入成功就把入场起点推到现在（`_listEntrancePending` → `_listEntranceStart`），下一帧所有卡片按各自序号重新错峰淡入 + 上浮 10。旧版是 `ReloadItems()` 清空重填、控件全部重建，`Loaded` 再播 `PlayEntrance()`；ImGui 没有控件重建，换算成推后起点。分区视图下先挂着，等切回网格那一帧再播——旧版新容器同样要等那时才 `Loaded` |
| 图标字体（菜单图标 / 空状态 / 拖入遮罩 / 标题栏按钮） | **引擎层**：`ImGuiRenderer.LoadIconFont` 把系统的 `Segoe MDL2 Assets` 单独装成一份 44px 字体并暴露 `IconFont`。界面直接写 `"\uE8E5"`，字形与 XAML 的 `Text="&#xE8E5;"` 同源，不用再手画近似形状。写成独立字体而不是并进正文中文字体，是因为 ImGui 的字形是建图集时按字号栅格化的，34/38 号图标从小图集放大会发虚 |
| 启动上浮 14px / 340ms / CubicEase 缓出 | **引擎层**：`Win32WindowFrame.MoveTo`。ImGui 没有全局 transform，不透明窗口里也没有"面板之外"的画布，所以由外壳整窗从 +14 滑到原位（旧版是内容在窗口内上浮）。窗口改为 `IsVisible=false` 创建、`Load` 末尾定位并显示，避免先露面再跳 |
| 提示框折行（`MaxWidth=320`） | 换成 `BeginTooltip` + `PushTextWrapPos(300)`，宽度封在 320 以内（扣掉左右各 10 的内边距）。短路径与之前逐像素一致 |
| 弹层阴影（右键菜单 / 主题下拉） | ImGui 的 popup 没有 `DropShadowEffect`，用几层外扩的半透明圆角描边堆柔边，按 XAML 的 blur/depth/opacity 取参 |

其余（外壳尺寸、卡片与图标、动效常数、空状态、分区几何与锁定、拖拽换位、拖入添加与悬停遮罩、五套主题色值）都按 XAML 逐个对齐，并有探针守着。

### 手工验收（自动跑不了的那一条）

「文件真的拖进来时遮罩会不会亮」没法自动化：OLE 的拖放循环只认真实用户手势。
试过三条路——WinForms `DoDragDrop`、自实现 `IDropSource` 按时间放手、自实现 + `SetCapture`
+ 自己注入左键按下（这样按键才落进源自己的消息队列）——`DoDragDrop` 都卡在"一次
`QueryContinueDrag` 都不回调"的位置，说明循环在合成输入下根本没起来。

所以这一条留给人：**从资源管理器拖一个文件到面板上**，期望现象是
内容区泛起一层主题色、中间出现虚线框和「释放以添加到面板」，松手后多一张卡片。
如果不亮但松手能添加，说明 OLE 的悬停回调没到（`cubit-port.log` 里会有
`[drop-target] registered` 却没有 `enter`）——把日志发我，按 `WM_DROPFILES` 兜底改。

## 代码结构

```
PortableDesktop.Cubit/
  Program.cs              启动器：窗口、输入、DPI、数据目录、主题与视图来源、系统设置监听、自检开关
  PortState.cs            本版自己的界面状态（主题 / 视图），独立文件，不碰旧版数据
  PortableDesktopNode.cs  一帧的编排：外壳 → 工具条 → 内容，加主题弹层与状态条
  PortableDesktopNode.Chrome.cs  窗口外壳：标题栏（Logo/计数徽章/主题下拉/三个窗按钮）+ 视图工具条
  PortableDesktopNode.Cards.cs   图标网格：卡片绘制与动效、空状态、右键菜单、拖入文件
  PortableDesktopNode.GridDrag.cs  经典网格拖动换位：阈值/浮层/幽灵/互换/让位动画/落盘
  PortableDesktopNode.Zones.cs  分区视图：读 zones.json、分组、绘制、编辑态拖动/缩放
  PortableDesktopNode.ZoneDrag.cs  分区内拖动图标：4 DIP 阈值、吸附虚线、互换/顺延、落盘
  PortableDesktopNode.ZoneEdit.cs  分区增删改与落盘：新建、内联重命名、删除确认、.bak 备份
  PortableDesktopNode.DropOverlay.cs  拖入文件的整片遮罩：染色 + 虚线框 + 下载图标 + 文案
  FileDropTarget.cs       OLE IDropTarget 接收器：DragEnter/DragOver/DragLeave/Drop → 悬停与投放
  PortKeys.cs             Silk.NET 键 → ImGuiKey 映射（退格/回车/方向键/修饰键）
  ThemePalette.cs         五套配色（旧版四套与 Themes/*.xaml 逐键对齐，深色为本版新增）
  PortThemes.cs           可选主题清单（含深色；不污染旧版共享的 ThemeCatalog）
  IconTextureLoader.cs    HICON → RGBA8 → ImGui 静态纹理
  DialogReport.cs         文件对话框自检（用窗口消息自动关闭模态框）
probes/
  frame-probe.py          端到端真鼠标：拖动/双击最大化/还原/拉伸/按钮/关闭
  button-probe.py         单项真鼠标：先归一化窗口状态，再逐项验证
  region-probe.py         圆角对可命中区域的影响（逐点探测）
  alpha-shot.py           按窗口矩形抓整屏 + 采样窗口内外，判定透明是否生效
  theme-probe.py          真鼠标点主题按钮与选单项，验日志与画面（自带启动与收尾）
  system-theme-probe.py   跟随系统：优先级全组合 + 弹层「跟随系统」入口
  live-theme-probe.py     运行中跟随：假系统主题文件 + WM_SETTINGCHANGE，含幂等与反向用例
  acrylic-probe.py        亚克力：Win32 棋盘背景窗口 + 高频能量对比，判模糊是否真生效
  theme-check.py          比对 ThemePalette.cs 与旧版 XAML 的颜色值（深色只校验键齐全）
  dark-probe.py           五套主题逐个启动抓图 + 深/浅底亮度量化
  zone-probe.py           分区视图：临时数据目录 + 真鼠标拖动/缩放/切模式
  zone-drag-probe.py      分区内拖动图标：同区互换、跨区搬移、空白不写盘、单击仍启动
  zone-edit-probe.py      分区编辑：写盘/.bak、新建、重命名、删除迁移、拒删最后一个、只读对照
  drop-probe.py           拖入文件：--drop-test 两轮验证新增与去重
  drop-overlay-probe.py   拖入遮罩：OLE 接收器注册、遮罩逐像素比对（真手势那条见「手工验收」）
  reorder-probe.py        拖动换位：拖两格 → 交换 → 写盘；单击仍启动、拖动不启动、只读不写
  state-probe.py          主题/视图记忆：切→写盘→重启恢复→--no-state 回落
  launch-probe.py         真鼠标启动目标程序：一次性 .bat + 标记文件 + 反向对照
  ui-shot.py              交互态抓图（悬停 / 右键菜单 / 编辑态 / 滚动），文档配图来源
  rect-shot.py            按窗口矩形抓图（逐主题留档）
  shot.py                 按 DPI 感知截图（PrintWindow）
```

旧版 WPF 宿主已于 2026-11-27 退役（旧代码与 XAML 见 `git tag legacy-wpf-v1`），
其中纯逻辑抽成 `PortableDesktop.Core` 类库：Models 全部 + 4 个无 UI 依赖的 Service，
移植版和单元测试都用 `<ProjectReference>` 引用它，不再跨目录 `<Compile Include>` 吃旧版源码。
`IconExtractorService` 没有复用——它返回 WPF 的 `ImageSource`，Cubit 侧改走纹理。

引擎侧新增两个可复用组件（在 `Cubit-Engine/src/Cubit.Desktop/`）：
`Win32WindowFrame`（无边框窗口外壳）与 `Win32FileDialog`（原生文件/文件夹对话框）。

## 实测结论（容易踩）

1. **鼠标坐标不要再乘 DPI**。Silk.NET 的 `mouse.Position` 已经是客户区物理像素，
   与 ImGui 的 `DisplaySize` 同一坐标系。乘一次会让命中偏一整格。
2. **`SetWindowPos` 跨进程置顶会被拒**，调试时抢前台要用
   `AttachThreadInput` + `SetForegroundWindow`；否则窗口明明 `IsWindowVisible=1`，截图里却找不到。
3. **截图脚本必须声明 DPI 感知**（`SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2)`）。
   否则 `GetWindowRect` 返回被系统虚拟化的逻辑坐标，抓图会只截到窗口左上角四分之一，
   看起来像"UI 渲染放大了两倍"，实际是截图坐标错了。
4. **`WindowBorder.Hidden` 换来的窗口是 `WS_POPUP`**：没有阴影、不能贴边最大化、边框不能拉伸。
   要把 `WS_THICKFRAME | WS_CAPTION` 加回去并在 `WM_NCCALCSIZE` 里把非客户区去掉。
5. **`WM_CLOSE` 关不掉 Vista 文件对话框**（`IFileOpenDialog`），要发 `WM_COMMAND / IDCANCEL`；
   自检里先用 `WM_CLOSE` 会静默超时，误判成"对话框卡死"。
6. **标题栏不要自己起 `BeginDragMove`**。它是同步模态循环，循环期间鼠标抬起被系统消化、
   GLFW 收不到 mouse up，ImGui 的左键状态卡在按下，之后的双击永远识别不出来
   （表现为"双击标题栏不最大化"，而拖动一切正常）。正确做法是 `WM_NCHITTEST` 对标题栏返回
   `HTCAPTION`，拖动与双击都交给系统。
7. **`PostMessage(WM_SYSCOMMAND)` 收到了也未必执行**。日志证明 `wParam=0xF020/0xF030` 确实进了
   `WndProc`，但往下链（GLFW windowProc → `DefWindowProcW`）返回 0 后窗口矩形与状态都没变；
   而同一个句柄用 Python 跨进程投递同样的消息却生效。在 `WndProc` 里直接 `ShowWindow` 才可靠。
8. **探针要自己归一化窗口状态**。上一步把窗口留在最大化/最小化后，后续所有坐标都会失真；
   一次运行里混着拖动、双击、拉伸时，先把状态跑回普通窗口再测。
9. **预乘合成下 RGB 必须 ≤ alpha**。想验证透明时我用了饱和红 + alpha=0 `(1,0,0,0)`，
   窗口区域直接变成纯白——DWM 把 RGB 当"已预乘的颜色"叠加，红被加亮到饱和。
   合法的全透明是 `(0,0,0,0)`。
10. **抓图前先确认窗口真的在最前**。跨进程 `SetForegroundWindow` 常被系统拒；
   判定依据要包含"`WindowFromPoint` 返回的确实是我们的 hwnd"，否则采到的是别人的画面。
11. **探针脚本忘记声明 DPI 感知，坐标会整体偏差一半**（200% 缩放下）。
   `GetWindowRect` 返回 912×698、实际是 1824×1396，按这个坐标点过去就落到卡片上，
   看起来像"点击输入框没反应"。所有带坐标计算的探针都以
   `SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2)` 开头。
12. **ImGui 默认文字色是浅色，白色输入框必须自己压深 `ImGuiCol.Text`**。
   否则打进去的字是白底白字，肉眼判断就是"输入没生效"——真凶却是一个颜色。
13. **无边框外壳要"先装窗口过程、再改样式"**。给 `WS_POPUP` 窗口加回
   `WS_CAPTION | WS_THICKFRAME` 会立刻触发一次 `WM_NCCALCSIZE`；那时若不是自己的处理，
   客户区会被边框吃掉一块（200% 缩放下实测 26×71），而 GLFW 的帧缓冲尺寸不变。
   两份尺寸就对不上：界面按 920×1240 排版、窗口只有 894×1169，
   表现是底部状态栏"跑到面板外面"、右侧按钮被切掉一截。顺序调过来即可，
   引擎侧已修（`Win32WindowFrame` 构造里先 `SetWindowLongPtr` 再 `ApplyBorderlessStyle`）。
14. **ImGui 弹层位置跟着鼠标走、还会被夹到窗口内**，所以自动化点菜单项不能按"按钮下方 N 像素"算。
   这次的做法是在每行右侧画该主题的强调色圆点，脚本在截图里找这个颜色来确定行位置（`theme-probe.py`）。
15. **弹层不会继承父窗口的 `PushStyleColor`**。主题色要在 `BeginPopup` 前后再压一遍，
   否则选单永远是默认深灰，跟窗口对不上。
16. **滚动区里的自定义布局，内容原点必须在 `Dummy` 之前取**。`Dummy(世界尺寸)` 会把光标推到
   世界右下角，之后再 `GetCursorScreenPos()` 就不是原点了，所有分区会偏一个屏幕的距离。
   正确顺序：取 origin → `Dummy` 撑开滚动范围 → 用 `SetCursorScreenPos(origin + 分区坐标)` 逐个画。
17. **ImGui 坐标是物理像素，业务几何是 DIP**。拖动位移要 `MouseDelta / scale` 再作用到
   `Zone.X/Y`，否则 200% 缩放下拖 100 像素会移动 100 DIP（视觉上跑了两倍远）。
   探针断言同理：拖 100 像素只该期望 +50 DIP。
18. **日志里的分区名会带空格**（"分区 1"），解析正则用 `name=(.+?) rect=` 而不是 `\S+`，
   否则匹配在空格处截断，探针会一直"没读到分区"。
19. **窗口刚出现时第一次点击可能被"激活窗口"吃掉**（日志里啥也没有，看起来像点击没接上）。
   真鼠标探针要先确认 `GetForegroundWindow()` 就是目标窗口，再点；仍没反应就补点一次，
   别把"窗口还没激活"误判成"功能坏了"。
20. **状态记忆的探针必须改路径**。默认会写 `%LocalAppData%\PortableDesktop.Cubit\state.json`，
   直接跑探针就把用户当前的主题记忆覆盖了；用 `PORTABLE_DESKTOP_CUBIT_STATE` 指到临时目录，
   跑完连目录一起删。
21. **给主题清单加项不要动共享的 `ThemeCatalog`**。它是旧版 WPF 的资源索引，每项都对应
   `Themes/{Id}Theme.xaml`；往里加 `Dark` 会让旧版启动时找不到资源字典直接崩。
   本版多出的主题放 `PortThemes.cs`，共享模型保持原样。
22. **日志文件可能被两个实例同时写**。程序启动时用 `append: false` 截断，但如果前一个实例
   还活着（探针没杀干净），两边各自持有文件指针，内容会交错出现"上一轮的主题切换记录"，
   看起来像"我明明只点了一次却切了四套主题"。判定前先 `tasklist` 确认只有一个实例。
23. **弹层第一帧的位置是错的**。ImGui 拿上一帧的 `DisplaySize` 定位弹层，实测第一帧被放到
   x=1317（窗口只有 1240 宽），第二帧才修正到 1077。所以 `[hit-follow]` 会连着落两条，
   探针必须取**最后一条**；按第一条点会戳到弹层外，把弹层关掉，表现得像"点击无效"。
24. **点在"当前主题"那一行是无操作**（刻意如此，免得多点一下就写盘）。所以验证切换的探针
   必须先固定一个不同的起点（`--theme=Pink` 再点浅色）；不固定起点时，本机是浅色、点第一行
   什么都不会发生，看着像功能坏了。
25. **"跟随系统"这一行不能画实心色点**。它的颜色和"深色/浅色"那两行一模一样，探针按颜色找行
   时会先撞上它。改用空心环，既区分得开，又不参与按色定位。
26. **两处子类化窗口过程要"后挂先销毁"**。`Win32WindowFrame`（无边框外壳）已经子类化过一次，
   `SystemThemeWatcher` 又挂一次。后挂的那个把前一个存成 `_previousProc`，链是
   `watcher → frame → GLFW`；销毁必须反过来先 watcher 再 frame，否则链上会留一段
   已经释放的委托——退出时崩、或者后续消息直接进野指针。
27. **不要在 `WM_SETTINGCHANGE` 的回调里直接改界面状态**。那条消息在消息泵里派发，
   此刻可能正处在一帧中间；改成"记一个待生效值、下一帧 `Update` 开头应用"，
   顺带也保证了整帧用同一套配色（不会出现上下半截颜色不同的过渡帧）。
28. **测"系统换深浅色"不要去改注册表**。`AppsUseLightTheme` 是整机设置，改一下任务栏、
   开始菜单全闪一遍，探针中途崩了还会把用户的系统留在别的状态。让程序支持一个
   "假系统主题文件"（`PORTABLE_DESKTOP_CUBIT_SYSTEM_THEME`），走的消息通路完全一样，
   但值来自文件，跑完删掉即可。
29. **预乘 alpha 下，半透明颜色必须把 RGB 也乘下去**。交换链声明的是 `PreMultiplied` 合成，
   DWM 直接把 RGB 当"已乘过 alpha"用。只把 alpha 设成 0.5、RGB 还是满值，合成结果就是
   "alpha=0.5 的满白"——实测面板直接过曝成纯白（红色 0.5 出来是 `(255,118,118)`，
   R 被顶到 255）。面板/卡片这类大半透明填充要连 RGB 一起乘，
   文字和图标保持 alpha=1 不受影响。
30. **用"棋盘背景 + 高频能量"验证模糊，比肉眼可靠**。自己开一个 pattern brush 的窗口铺 4px 棋盘
   （Python + ctypes 就够，不需要 tkinter），模糊前能量 270、模糊后 61，
   相比"看上去糊了"这种判断，这个数字跑三次都一样。
   注意棋盘必须**完全盖住窗口**：窗口比屏幕高时会被裁，留白会采到桌面，数值直接失真。
31. **字符输入和按键输入是两条通路，只接一条会出现"能看见字、按不动键"**。宿主原先只接了
   `IKeyboard.KeyChar → AddInputCharacter`，于是字母能进输入框，但退格、方向键、回车全部无反应
   （ImGui 的文本编辑走 `AddKeyEvent`，字符只负责插入）。补了 `PortKeys.TryMap` 之后才正常。
   症状特别迷惑人：截图上文字明明打进去了，只是"回车没提交"。
32. **`SendInput` 的 unicode 模式不一定送得进 GLFW**。探针里 `KEYEVENTF_UNICODE` 发了字符、
   窗口也在前台，但 ImGui 一个字符都没收到；改成 `PostMessage(hwnd, WM_CHAR, ch, 1)` 立刻通了
   ——GLFW 的窗口过程会把 `WM_CHAR` 转成 char callback，和真实键盘走同一条下游路径。
   排查时先加一个 `--log-input` 把收到的字符打出来，能立刻区分"输入没到窗口"和"输入框没收"。
33. **写用户数据要有"第一次写前备份 + 空列表拒绝"**。分区几何是随手拖动就会变的，一旦写坏用户
   只能手改 JSON。做法是进程内第一次落盘前 `Copy` 一份 `.bak`（第二次再备就等于备份"改过之后"），
   写盘函数里再挡一次空列表——UI 层的拦截可能被后续重构绕过去，最后一道闸必须在写盘处。
34. **按钮尺寸别跟 ImGui 的默认行高走**。`GetFrameHeight()` 在默认字号下只有 24 逻辑像素，
   200% 缩放的屏上像一排小零件，和 108×120 的卡片完全不成比例。工具栏统一给到 36、
   分区块内按钮 24、弹层按钮 96×32，视觉上才站得住（探针坐标都从日志读，改尺寸不用改脚本）。

35. **弹层的圆角/边框是 `PopupRounding` / `PopupBorderSize`，推 `WindowRounding` 没用**。
   右键菜单一开始是"四角笔直 + 露一圈深灰边"，看着像主题色没压上；真凶是样式变量推错了对象
   （弹层不是 window）。同理 `PopupBg`/`PopupBorder` 也要在 `BeginPopup` 之后再压一遍。
36. **跨进程 `PostMessage(WM_DROPFILES)` 不会被处理**。`HDROP` 是**进程内**句柄，目标进程
   `GlobalLock` 到的是自己的堆——消息收到了、`added=0`，看起来像"拖放没实现"。拖放只能拆两半验：
   OS 投递按手工验收，投递之后（解析 `.lnk` + 去重 + 写盘）用 `--drop-test` 在进程内跑完。
37. **改完代码先 `taskkill` 再 `dotnet build`**。应用开着时 DLL 被锁，构建照样报"成功"，
   跑起来的还是旧二进制——表现为"日志里根本没有新加的字段"，很容易误判成改动没生效。
   判断依据要看产物时间戳，别只看 `Build succeeded`。
38. **卡片悬停放大后，命中区要按放大后的矩形算**。按原尺寸做 `InvisibleButton` 会"抖"：
   鼠标停在边缘时放大→判定落到卡片外→缩回去→又命中，一帧一帧地闪。用 `size * scale`，
   和 WPF 的 `RenderTransform` 同口径。
39. **`ImGui::IsItemClicked()` 的语义是"在悬停项上按下"，不是"点完"**。用它做"点图标启动"
   会在按下的那一帧就启动——于是"拖一张卡片"顺手把程序拉起来了（日志里 `launch-blocked`
   出现在 `[drag] begin` 之前，就是这个症状）。真正的单击要写
   `IsItemDeactivated() && IsItemHovered()`（这一帧刚失去 active、鼠标还在项上）。
40. **截图要滚到别处，用滚轮**：`mouse_event(MOUSEEVENTF_WHEEL, 0, 0, -120, 0)` 连发几次即可，
   比拖滚动条稳（自绘滚动条的可拖区域只有几像素宽，探针经常抓空）。
41. **ImGui 没有全局 transform**。旧版启动是"整窗淡入 260ms + 上浮 14px"，这里只能做前一半：
   淡入靠 `style.Alpha` 乘一份自己的 `DrawAlpha`（颜色都从 `Col`/`U32` 出口，一处就够），
   上浮要把三百多处绘制的坐标都加偏移，为 14 个像素不值。
42. **ImGui 自己画的控件不经过你的颜色函数**。按钮、`TextColored`、弹层走的是 `style.Alpha`，
   只乘自己的 `DrawAlpha` 会出现"卡片淡进来了、按钮还是实心"，两处都得压。
43. **旧版的提示框是固定深色**（`Shared.xaml`：`#F21E1F2E` 背景、`#F5FFFFFF` 字、圆角 8），
   五套主题共用一套。跟着主题走反而更差：浅色主题下提示框和卡片糊在一起。
44. **别用 `PrintWindow` 抓"正在拖动"的界面**。拖动状态下截屏要么先抢前台（丢焦点会让 ImGui
   把鼠标状态整体重置成"已抬起"，浮层当场落位），要么触发一次窗口重绘，抓到的都是落位之后的样子。
   做法是直接用 `ImageGrab` 抓窗口矩形那块屏幕，整个过程不碰目标窗口。
45. **悬停遮罩要靠 OLE `IDropTarget`，GLFW 的 `FileDrop` 只在松手时回调**。
   `DragAcceptFiles` + `WM_DROPFILES` 是"投递那一刻"才发消息，文件还悬在窗口上时一片安静。
   要"拖到一半就亮"，只能给窗口 `RegisterDragDrop` 挂自己的 `IDropTarget`（先 `OleInitialize`，
   线程必须 STA），随后 `DragEnter` / `DragOver` / `DragLeave` 都是同步回调。
   挂上之后要把 `DragAcceptFiles(hwnd, false)` 关掉，别让两套机制抢同一个投放。
46. **遮罩要画进前景绘制列表**。卡片在子窗口（`##grid` / `##zones`）里，子窗口的绘制列表
   在父窗口之后才提交，画进父窗口的会被整片卡片压住（第一版只剩虚线框从卡片缝里露出来）。
   `GetForegroundDrawList()` 才是整帧最后画的那一层。
47. **对比两张截图的差分，要卡同一时刻**。工具条那句提示会在"临时状态 2.4s"和"默认说明"
   之间切换，两张图拍的时刻差一秒，差分的 bbox 就从内容区顶边窜到工具条上，
   看起来像"遮罩盖住了标题栏"。断言前先把两次的等待时间对齐，并且对差分做阈值过滤
   （两帧之间总有一两个抗锯齿像素在跳）。
48. **OLE 拖放没法在无人值守下验证**。`DoDragDrop` 只认真实用户手势：不按左键时它连
   `QueryContinueDrag` 都不调（自实现 `IDropSource`、给空数据对象、光标停在自己窗口上都不行）；
   按键由别的进程注入时，`GetKeyState` 读的是**本线程队列**，源那边依然是"没按"；
   自己 `SetCapture` + 自己注入虽然让 `button=True` 了，循环仍不启动。
   结论：这类交互只能手工验收，别在探针里死磕——把"挂没挂上"（`RegisterDragDrop` 的返回值、
   `OleDropTargetInterface` 属性）和"画得对不对"（静图逐像素）分开验，性价比高得多。
49. **`OutputType` 从 `Exe` 改成 `WinExe` 后，窗口会"建好但不显示"**。GUI 子系统下，进程的
   **第一次** `ShowWindow` 会被启动信息里的 `nCmdShow` 改写——从终端 / 后台任务启动时那是
   `SW_HIDE`，于是 `view.IsVisible = true` 白设（控制台子系统时系统先 show 了控制台，正好把这条
   规则消耗掉，所以以前从没暴露）。修法：`Load` 里设完可见再补一次原生
   `ShowWindow(hwnd, SW_SHOWNORMAL)`；`view.Native?.Win32` 是 `(Hwnd, HDC, HInstance)` 元组，
   属性名小写 `Hwnd`。
50. **空闲占用基准（改用引擎的可见性判断前）**：窗口 912×698（DPR=2，渲染区 1824×1396）时
   静置 **0.62% CPU（≈ 单核 15%）/ 5.9% GPU / 286 MB 内存 / 95 MB 显存**；最小化后仍占
   **2.1% GPU / 0.28% CPU**——说明渲染是常开的。已在引擎侧修掉（`IGameWindow.IsContentVisible`，
   最小化/隐藏/cloaked 时跳过 Update+提交、200ms 轮询），修后最小化 **0% / 0%**，恢复立即回到
   5.8% / 0.52%。
   测的时候注意：**先确认窗口矩形**。后台启动偶尔会拿到 `-16000,-16000` 的 157×25 畸形容器
   （交换链只有 314×50），这时测出来的 0.36% / 1% 全是假的。
   GPU 用 `Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine` 按 `pid_<id>` 过滤——
   类名与语言无关，比 `Get-Counter '\GPU Engine(*)'` 可靠（后者在中文系统上名字被本地化）。

