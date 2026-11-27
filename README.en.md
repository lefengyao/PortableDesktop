<div align="center">

# 🖥️ Portable Desktop

**A tiny Windows desktop launcher that keeps your everyday files and apps in one tidy icon panel**

[简体中文](README.md) | English

![.NET](https://img.shields.io/badge/.NET-9.0-512BD4?logo=dotnet&logoColor=white)
![UI](https://img.shields.io/badge/UI-Cubit%20%2B%20ImGui-4B8BBE)
![Windows](https://img.shields.io/badge/Platform-Windows%2010%2B-0078D4?logo=windows11&logoColor=white)
![Tests](https://img.shields.io/badge/Tests-77%20passed-512BD4?logo=xunit&logoColor=white)

</div>

---

Drag a file, folder or shortcut into the window and it becomes a neat icon tile. Click once to launch it.
A borderless rounded window stays on your desktop, with four themes to switch between.

> **The UI layer now runs on the Cubit engine + ImGui** (`cubit-port/`), which is the only mainline.
> As of 2026-11-28 the legacy WPF code, historical snapshots and release archives have been removed
> from the repository — only the current version is kept.

## 🚀 Run it

```bash
cd cubit-port/PortableDesktop.Cubit
dotnet run
```

Package as a single-file exe:

```powershell
cd cubit-port
.\pack.ps1            # output: dist/win-x64/PortableDesktop.Cubit.exe
```

Command-line flags, themes, probes and the "why no installer" conclusion live in
**[cubit-port/README.md](cubit-port/README.md)** (Chinese).

## 🗂️ Repository layout

```
便携桌面/
├── cubit-port/                    # mainline: Cubit + ImGui UI layer
│   ├── PortableDesktop.Cubit/     #   host app (window, grid, zones, drag & drop)
│   ├── probes/                    #   end-to-end probes (pixel diff, real mouse, screenshots)
│   ├── pack.ps1                   #   single-file packaging
│   └── README.md                  #   ← all the details
├── PortableDesktop.Core/          # pure logic: models + storage/zone/shortcut services
├── PortableDesktop.Tests/         # xUnit tests (77, covering Core)
└── PortableDesktop.sln            # Core + Tests
```

Items and zones are plain JSON under `%LocalAppData%\PortableDesktop\`
(`items.json` / `settings.json` / `zones.json`); UI state lives in
`%LocalAppData%\PortableDesktop.Cubit\state.json`.
Set `PORTABLE_DESKTOP_DATA` to relocate the data directory.

## 🛠️ Stack

| Tech | Role |
|------|------|
| Cubit engine (`Cubit.Core` / `Cubit.Desktop` / `Cubit.ImGui`) | UI layer, borderless window, native dialogs |
| Hexa.NET.ImGui + Silk.NET | Immediate-mode UI and GLFW window |
| Win32 Shell API | Real file icons (texture-based in the port) |
| `System.Text.Json` | Lightweight local persistence |
| xUnit | Unit tests |

```bash
dotnet test
```
