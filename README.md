<div align="center">

# 🖥️ 便携桌面

**一枚精致的 Windows 桌面启动器，把常用文件和程序收进你的专属图标面板**

[简体中文](README.md) | [English](README.en.md)

![.NET](https://img.shields.io/badge/.NET-9.0-512BD4?logo=dotnet&logoColor=white)
![UI](https://img.shields.io/badge/UI-Cubit%20%2B%20ImGui-4B8BBE)
![Windows](https://img.shields.io/badge/Platform-Windows%2010%2B-0078D4?logo=windows11&logoColor=white)
![Tests](https://img.shields.io/badge/Tests-77%20passed-512BD4?logo=xunit&logoColor=white)

</div>

---

把常用的文件、文件夹或程序快捷方式**拖进来**，它们就会变成一格格漂亮的图标。之后只需**单击一下**，即可瞬间启动 —— 无边框圆角小窗常驻桌面，四套主题随心切换。

> **界面层已换成 Cubit 引擎 + ImGui**（`cubit-port/`），这是唯一主线。
> 2026-11-28 起，旧版 WPF 代码、历史快照与发布归档都已从仓库移除，仓库只保留当前这一个版本。

## 🚀 跑起来

```bash
cd cubit-port/PortableDesktop.Cubit
dotnet run
```

打包成单文件 exe：

```powershell
cd cubit-port
.\pack.ps1            # 产物：dist/win-x64/PortableDesktop.Cubit.exe
```

完整参数、主题、探针与「为什么没有安装包」的结论，见 **[cubit-port/README.md](cubit-port/README.md)**。

## 🗂️ 仓库结构

```
便携桌面/
├── cubit-port/                    # 主线：Cubit + ImGui 重写的界面层
│   ├── PortableDesktop.Cubit/     #   宿主程序（窗口、网格、分区、拖放）
│   ├── probes/                    #   实机探针（逐像素 / 真鼠标 / 抓图）
│   ├── pack.ps1                   #   单文件打包
│   └── README.md                  #   ← 具体说明都在这
├── PortableDesktop.Core/          # 纯逻辑类库：Models + 存储/分区/快捷方式服务
├── PortableDesktop.Tests/         # xUnit 单测（77 个，覆盖 Core）
└── PortableDesktop.sln            # Core + Tests
```

条目与分区是纯 JSON，落在 `%LocalAppData%\PortableDesktop\`（`items.json` / `settings.json` / `zones.json`）；
界面状态另存 `%LocalAppData%\PortableDesktop.Cubit\state.json`。
环境变量 `PORTABLE_DESKTOP_DATA` 可以把数据目录指到别处。

## 🛠️ 技术栈

| 技术 | 用途 |
|------|------|
| Cubit 引擎（`Cubit.Core` / `Cubit.Desktop` / `Cubit.ImGui`） | 界面层、无边框窗口、原生对话框 |
| Hexa.NET.ImGui + Silk.NET | 即时模式 UI 与 GLFW 窗口 |
| Win32 Shell API | 提取文件真实图标（移植版走纹理路径） |
| `System.Text.Json` | 轻量本地持久化 |
| xUnit | 单元测试 |

## 🧪 测试

```bash
dotnet test                                              # 77 个单测（Core）
python cubit-port/probes/parity-probe.py                 # 跟旧版逐像素比对
```
