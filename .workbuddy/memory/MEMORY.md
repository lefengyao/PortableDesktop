# 便携桌面 · 项目长期记忆

> **2026-11-27 主线切换（重要）**：界面层已换成 Cubit 引擎 + ImGui（`cubit-port/`），
> 旧版 WPF 宿主退役，代码与 XAML 原样存档在 **`git tag legacy-wpf-v1`**。
> `Models` 6 个 + 4 个无 UI 依赖的 `Services` 抽成 **`PortableDesktop.Core`**
> （`net9.0-windows`，无 WPF/WinForms；`ShortcutParserService` 走 `WScript.Shell` COM，
> 用中性 `net9.0` 会报 CA1416），主线与 77 个单测都用 `ProjectReference` 引用它。
> 下文凡涉及 `PortableDesktop/*.csproj`、`portable-desktop.wxs`、`installer/Bundle.wxs`、
> `publish-selfcontained/` 的流程**只适用于旧版**（已删除，需要时从 tag 取回）；
> 主线构建：`dotnet test`、`dotnet build cubit-port/PortableDesktop.Cubit`、打包 `cubit-port/pack.ps1`。

Windows 桌面启动器（Cubit + ImGui）。把文件/快捷方式拖进无边框圆角窗口，单击启动；
可选「分区」模式：多个可自由拖动/缩放的分区里自由摆放图标。
数据落在 `%LocalAppData%\PortableDesktop\`（`items.json` + `settings.json` + `zones.json`），格式向后兼容。

## 架构约定
- `PortableDesktop.Core/Models/`（原 `PortableDesktop/Models/`）：`DesktopItem`（含 `ZoneId`/`X`/`Y`）、
  `AppSettings`（含 `ZonesEnabled`）、`Zone`、
  `ZoneLayout`（网格度量与摆放纯函数：IconArea/Columns/Rows/FindFreeSlot/ClampPosition/SizeFor/Capacity）、
  `ThemeCatalog`（**主题的单一真源**，下拉/校验/资源路径都从这里取）
- `PortableDesktop.Core/Services/`：`JsonStorageService`（持久化 items/settings/**zones**，写盘走 先写 .tmp 再 Replace）、
  `DesktopItemService`（增删去重 + `TryAdd` 返回实例 + `AssignToZone`/`ReleaseZone`）、
  `ZoneService`（分区增删改 + 读盘清洗 + `NormalizeItems` 清理失效归属）、
  `ShortcutParserService`（解析 .lnk）；`IconExtractorService` 留在旧版（返回 WPF `ImageSource`，未复用）
- 旧版 WPF 的 `Themes/`、`Controls/`、`MainWindow.*` 已随退役删除，需要对照数值时
  `git show legacy-wpf-v1:PortableDesktop/Themes/Shared.xaml`。当时的分工：`Shared.xaml` 放**结构**
  （圆角几何、ScrollBar/ComboBox/ContextMenu/窗口按钮模板、动效、视图切换 `SegmentButton`/`ToolbarButton`）；
  `{Light,Pink,Acrylic,Green}Theme.xaml` **只放颜色**；四套主题的键集合必须完全一致
  （分区新增 5 个：ZoneBackground/ZoneBorder/ZoneHeader/ZoneText/ZoneMutedText）。
- `Controls/ItemCard.xaml(.cs)`：单个应用卡片，布局/配色/动效全在 XAML；通过 `Item`/`IconService`/`EntranceIndex`
  三个依赖属性接数据，用 `LaunchRequested`/`RevealRequested`/`RemoveRequested` 事件回调宿主。
  另暴露 `CancelPress()`（拖动结束撤掉 Press 动画残留的 0.94 缩放）。
- `Controls/ZoneWorkspace`：分区工作区（`ScrollViewer` + `Surface` + `ZoneLayer` Canvas + `DragLayer` 拖拽层 + 空状态引导）。
  持有所有 `ZonePanel` 与 `ItemCard`，负责图标自由拖动、跨分区落位、自动腾位与落盘。
  **所有坐标一律用内容坐标（`e.GetPosition(ZoneLayer)`），不是 `Root`** —— 滚动后两者差一个 scroll offset。
- `Controls/ZonePanel`：单个分区（标题栏拖动、双击重命名、右下角 Thumb 缩放、右键菜单、删除、整理）；
  几何变化完成后才抛 `GeometryChanged` 让工作区落盘；边界用 `HostSizeProvider`（世界尺寸）而不是画布实际尺寸。
- `MainWindow.xaml(.cs)`：`ItemsControl` + `ObservableCollection<DesktopItem>` 绑定，不再手写可视树；
  工具条「图标/分区」胶囊切换视图，分区模式加载 `ZoneWorkspace`。

## 硬性约束
- **卡片 → 窗口的连接靠 XAML 绑定**：`MainWindow` 必须暴露 `public IconExtractorService IconService`
  （DataTemplate 里用 `{Binding IconService, RelativeSource={RelativeSource AncestorType=Window}}` 取）。
  重命名/删掉它不会有任何编译错误，只会让图标整片消失 —— **WPF 绑定失败是静默的**，
  改这里务必实机启动看一眼。`ItemCard.IconService` 的默认值已设为 `IconExtractorService.Shared` 兜底。
- **切换主题只替换颜色字典**：按 `Source` 找到 `Themes/*Theme.xaml` 原地替换，绝不能 `MergedDictionaries.Clear()`
  （会把 `Shared.xaml` 里的模板和动效一起清掉）。
- **卡片布局**：卡片 98×110 / 圆角 16，内边距 9,8,9,9；图标盘 56×56 / 圆角 18；图标 32px；
  两行 `Grid`（`*` + `Auto`），**图标盘必须在弹性行里垂直居中**（这是修掉"图标顶格"的关键），名称贴底。
- 卡片缩放靠 `ScaleTransform`，只能微调到 1.055 —— 卡片间距 10px，再大就会压到邻居。
- 窗口阴影：最大化时必须置 `WindowBorder.Effect = null` 并收掉圆角/边框，否则屏幕边缘会出现一圈阴影。
- **动画生命周期铁律（2026-09-28 GPU 30% 事故）**：`RepeatBehavior="Forever"` 的动画
  （EmptyStatePulse）只能由 `UpdateViewChrome()` 按「经典视图且 count==0」启停，别处（尤其 Loaded）不得无条件 Begin ——
  空状态隐藏后时钟仍在每帧驱动全窗重渲染（分层窗口+全窗投影），实测 GPU 30%、CPU 80%/核。
  一次性动画（窗口/卡片入场）播完必须 Completed 里 `BeginAnimation(prop, null)` 摘除
  （HoldEnd 会永远挂住时钟）。用 `_pulseRunning` 标志判断状态，别对未 Begin 的
  Storyboard 调 `GetCurrentState()`（会抛异常）。
- **诊断渲染风暴只能外部观测**：GPU counter 按 pid 过滤 + CPU 时间增量；
  `CompositionTarget.Rendering` 挂 handler 本身就会强制每帧渲染，观察者效应污染实验。
- `MaxButton.Content` 一律用显式转义 `"\uE923"`/`"\uE922"`，不要贴裸 PUA 字符。
- **分区模式四条硬约束（1.2.0）**：
  1) 切到分区视图后**必须先 `UpdateLayout()`** 再算默认分区尺寸 —— 从 Collapsed 切过来时
     `ActualWidth=0`，否则默认分区退化成最小尺寸、8 个图标全叠在 (0,0)（真实踩过）。
  2) 分区容量只增不减：`ZoneLayout.SizeFor` 先长高再长宽；Reload / PlaceNewItem / 删分区迁移
     三处都要先 `EnsureFits` 再求空位，否则新图标叠在最后一个上面（等于看不见）。
  3) 拖动图标时 `Root.CaptureMouse()` 接管鼠标，卡片收不到 MouseLeftButtonUp，**不会误启动**；
     拖动结束务必 `card.CancelPress()`，否则 Press 动画的 0.94 缩放会 HoldEnd 卡住。
  4) 载入时同格已有图标要重新找空位（`CellKey` 口径必须与 `FindFreeSlot` 一致），
     保证历史叠住的数据被摊开。
  5) **滚动世界（窗口比分区小时）五条铁律**，2026-11-25 修复踩到的：
     - 世界尺寸只用「Auto + MinWidth/MinHeight 绑 ViewportWidth/Height」或「内容包围盒」二选一：
       内容放得下就让 `Surface.Width/Height = NaN`（Auto 铺满视口），放不下才写死内容尺寸。
       若无条件 `max(视口, 内容)`，纵向滚动条占掉 10~17px 后宽度刚好不够，会**自我诱发横向滚动条**。
     - `EnsureFits` 的 `SizeFor` 上限必须 `max(现有尺寸, 可用空间)`：否则窗口一缩小，
       分区会被压回视口宽度、16 个图标全叠在一起（等于丢数据）。
     - 抓取偏移必须用**按下时**的布局坐标算（`Canvas.Left/Top + IconLayer 原点`）：
       用拖动阈值之后的点会少走 4~10px；用 `TranslatePoint` 会把按下瞬间 0.94 缩放的渲染变换算进去，再偏 3~5px。
     - 滚动条出现/消失只改 Viewport 尺寸、不改 Root 尺寸：必须挂 `Viewport.ScrollChanged` 重算，
       挂 `Viewport.SizeChanged` 是无效的（不会触发）。
     - **必须吃掉 `FrameworkElement.RequestBringIntoViewEvent`**（`AddHandler(..., handledEventsToo: true)`）：
       启动时首个卡片拿到键盘焦点，ScrollViewer 会把它「滚进视口」，表现为**分区标题栏被顶出可视区、
       首排图标只剩一行文字**；滚轮往上一格才恢复，极易被当成布局 bug。滚动只该由用户操作触发。
  6) **分区之间不允许重叠**（老板 2026-11-25 明确要求「不能叠在一起」）：
     - 纯函数在 `ZoneLayout`：`ZoneRect` / `Collides(gap)` / `FindFreeSpot` / `ResolveMove` / `ResolveResize`，
       间距统一用 `ZoneLayout.ZoneGap = 12`。判定必须**带 gap 膨胀**，否则贴太近也算没压。
     - 拖动避让走 `ZonePanel.MoveLimiter`（返回 null = 停在上一帧）；缩放走 `ResizeLimiter`（返回可用的宽高上限）。
       **不要**在分区拖动里做「clamp 后位置变了就拒绝」——贴到世界边界属于合法结果，拒绝会导致整段拖不动。
     - 新建分区：`FindFreeSpot` 找不到才排到 `max(bottom)+gap`（世界向下长，`ScrollZoneIntoView` 滚过去）；
       **禁止再写「错位叠放」的兜底**，那是老板这次提的原问题。
     - 载入时必须 `ResolveZoneOverlaps()`（放在 EnsureFits 之后、排图标之前）：旧数据里重叠的分区要自动分开。
  7) **一键整理（工具条「整理」，`ZoneWorkspace.TidyAll()`）**：
     - 只排图标，**分区几何一律不动**；例外是容量不够时先 `EnsureFits`，随后必须 `ResolveZoneOverlaps()` 纠正。
     - 排序按「最近格」的行列（`GridSlot`，四舍五入到 108×120），不要用原始像素 —— 手动拖动留下的
       几十像素偏差会把同一行的图标排成上下交错。
     - 必须幂等：已经在正确格位的卡片不写盘、不加移动计数（探针会连点两次比对数据）。
     - `TidyPanel` 只改内存与坐标，不落盘；单分区整理与全局整理各自统一保存一次。

## 本机构建与发布
- 当前版本 **1.3.0**（csproj `<Version>`；1.1.2 = 安装程序父目录语义修正，1.2.0 = 内容分区可选模式，
  1.3.0 = 分区交互打磨：松手吸附 / 连续换格动画 / 图标模式拖拽互换 / 编辑模式四角缩放，
  发行包已归档 `release/1.3.0/`）。
- **本机正式安装位置：`E:\AI\PortableDesktop`**（老板日常在用的实例，1.1.2 -> 1.3.0）。
  **任何安装/卸载验证前必须先确认它**：查 ARP 的 `DisplayVersion` + 读
  `%TEMP%\便携桌面_*.log` / `..._002_{BundleCode}.log` 里的 `Variable: InstallFolder = ...`。
  **禁止**只看默认目录 `%LocalAppData%\Programs\PortableDesktop` 是否为空就判定"旧安装是残留" ——
  2026-11-26 就是这么把老板在用的 1.1.2 升级卸掉、连带删了 exe（已装回 1.3.0）。
  做升降级回归优先改「工作区内的自定义目录 + 隔离安装」，别碰正式安装。
- **升级不继承安装路径是已知缺陷**：Burn 的 `Persisted` 变量不跨 bundle 版本传递，
  且 `SetVariable` 早于 related bundle 检测（日志实证：`NOT InstallFolder` 先为 true）。
  修法：MSI 加 RememberProperty（写/读 `HKCU\Software\PortableDesktop\Installer\InstallDir`，
  并设 `ARPINSTALLLOCATION`），Bundle 的 InstallFolder 默认值改为读该键。**1.3.0 及以前装过的
  位置补不回来，只对之后版本生效。**
- 数据目录可被环境变量 **`PORTABLE_DESKTOP_DATA`** 覆盖（便携 / 隔离测试；隔离时互斥体名加稳定哈希后缀，
  不会和真实实例互相唤起）。`Probe/zone_mode_probe.py` 靠它把老板真实数据隔开 —— 跑 UI 探针必须这么干。
- 沙箱里跑 dotnet 必须用 **`.dotnet.py`**（env 补丁：`ProgramFiles(x86)` 等被剥离的变量；
  根因是 NuGet 在 Windows 上读 `PROGRAMFILES(X86)` 取机器级设置目录，bash 设不了带括号名）：
  - 编译：`python .dotnet.py build PortableDesktop/PortableDesktop.csproj -c Release --nologo`
  - 发布自包含单文件：`python .dotnet.py publish PortableDesktop/PortableDesktop.csproj -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true -p:EnableCompressionInSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -p:DebugType=none -o publish-selfcontained`
- **发行版归档统一在 `release/<版本号>/`**（2026-09-29 老板定的规矩：按版本号整理）：
  - `PortableDesktop-<ver>-Setup.exe` 单文件安装程序（Burn，可选安装位置，推荐发用户）
  - `PortableDesktop-<ver>.msi` 静默部署用 · `PortableDesktop-<ver>-portable.exe` 自包含单文件
  - `PortableDesktop-<ver>-framework-dependent.zip`（约 170KB，需目标机有 .NET 9 桌面运行时）
  - 同目录 `SHA256SUMS.txt`；顶层 `release/README.md` 写用途/选型/重建命令，**发版时同步更新**
  - `.gitignore` 忽略 `release/**/*.{exe,msi,zip}`（二进制不入库），README 与校验和入库
  - 演练：`cd release/<ver> && sha256sum -c SHA256SUMS.txt`
- 构建输出先落临时目录（`.workbuddy/tmp/`）再归档进 `release/`；
  `publish/`、`publish-selfcontained/`、`PortableDesktop/{bin,obj}` 都是可重建的中间件，
  发完包随手清掉（一次清出 154MB）。清完验证可构建性：build sln（0 错误）+ test（8/8）。
- XAML 是否真编译：看 `obj/<cfg>/net9.0-windows/**/*.baml` 是否包含 `MainWindow` / `Controls/ItemCard` / `Themes/*`。
- 单元测试：`python .dotnet.py test PortableDesktop.Tests/PortableDesktop.Tests.csproj`（现在能跑了）。
- **MSI 安装包**（2026-09-29 新增）：源文件根目录 `portable-desktop.wxs`，WiX **6.0.2** 本地工具
  （`.config/dotnet-tools.json`，**别升 v7**——OSMF 付费 EULA 雷区）。扩展 UI/Util 也是 6.0.2
  （`wix extension add -g xxx/6.0.2`，不带版本会拉 7.0.0 不兼容）。构建：
  `python .dotnet.py wix build portable-desktop.wxs -arch x64 -ext WixToolset.UI.wixext -ext WixToolset.Util.wixext -o installer/PortableDesktop-<ver>-Setup.msi`
  - perUser 装到 `%LocalAppData%\Programs\PortableDesktop`，免管理员；数据目录独立，卸载不丢数据
  - 中文必须 `Package/@Codepage="936"`（CLI 没有 -codepage 开关）；Language=2052
  - **Icon 表别引用主 exe 当图标源**——会把 60MB exe 原样再嵌一份，MSI 体积翻倍；用 `PortableDesktop\app.ico`
  - 验证用 `msiexec /a <msi> /qn TARGETDIR=<temp>` 管理解包（非真实安装），比对 SHA256
- **单文件 EXE 安装包**（2026-09-29）：`installer/Bundle.wxs` + `zh-CN.wxl`（中文字符串表，
  从 OpsHelper 原样复用），构建命令见 Bundle.wxs 头注释。要点：主题必须 hyperlinkLargeLicense
  （小主题 Options 页没有目录选择布局）；需要 `-ext WixToolset.BootstrapperApplications.wixext/6.0.2`；
  InstallFolder 用 SetVariable 填实路径（OpsHelper Bundle.wxs 注释里有完整原理）
- **安装位置 = 父目录，不是最终安装目录**（2026-09-29 下午修正，别改回去）：
  `SetVariable` 默认 `[LocalAppDataFolder]Programs`；
  `MsiProperty INSTALLFOLDER="[InstallFolder]\PortableDesktop"`；
  `LaunchTarget="[InstallFolder]\PortableDesktop\PortableDesktop.exe"`。
  退化成"直接当安装目录"会重现老板 2026-09-29 报的问题：用户选到已有内容的目录时
  exe 跟自己的文件混在一起、卸载后目录还在。改语义必须同时升 Bundle/MSI/csproj 三处版本号，
  否则同版本重装 Burn 不认为在升级。
- 安装程序验证工具（都在 `Probe/`，从 OpsHelper/Probe/shot_zh_ui.py 移植）：
  `shot_setup_ui.py`（开 UI 截图 + 读控件，**不点安装**）、
  `e2e_install.py` / `e2e_verify_folder.py`（静默装/卸 + 目录结构断言）。
  五个必踩坑见技能 `wixstdba-ui-verification-windows`。
- ⚠ 沙箱**禁止在工作区外创建目录**（`D:\` 根直接 Permission denied），MSI 会报
  **1303「没有足够的特权来访问目录」**——这是**沙箱伪影，不是真实环境问题**。
  做安装位置实验必须选工作区内的目录，否则会误判成权限 bug。

## 版本快照
- **v1.0 基线只存在于 git**：标签 `v1.0-baseline`（提交 58504b8）。快照目录
  `versions/v1.0-baseline-20260913/` 已按用户要求移除，找回用
  `git checkout v1.0-baseline -- versions/v1.0-baseline-20260913`（内含 SHA-256 清单 SNAPSHOT.md）。
- `versions/v1.1-animated-20260913/`：动效 + UI 美化 + 代码重构版，变更见其 `CHANGELOG.md`
- `docs/ui-preview-v1.1.html`：新版 UI 的浏览器预览（不编译也能看效果）
