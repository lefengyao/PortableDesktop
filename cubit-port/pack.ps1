# 把 PortableDesktop.Cubit 打成可独立分发的单文件 exe（不依赖目标机器装 .NET）。
#
#   .\pack.ps1                  -> dist\win-x64\PortableDesktop.Cubit.exe
#   .\pack.ps1 -Zip             -> 再打一份 zip，便于传给别人
#   .\pack.ps1 -Framework       -> 依赖运行时的小体积版本（目标机器需装 .NET 9 运行时，
#                                  只需 Microsoft.NETCore.App；本工程不用 WPF，不要 Desktop 版）
#
# 两个必须带的参数，原因见 README「打包」一节：
#   IncludeNativeLibrariesForSelfExtract  原生库（glfw3 / cimgui）要能从 exe 里解压出来
#   EnableCompressionInSingleFile          39MB -> 不压缩会到 70MB 左右

param(
    [string]$Runtime = "win-x64",
    [string]$Output = "",
    [switch]$Zip,
    [switch]$Framework
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Push-Location $root

try {
    if ([string]::IsNullOrEmpty($Output)) {
        $suffix = if ($Framework) { "-fdd" } else { "" }
        $Output = "dist/$Runtime$suffix"
    }

    Get-Process PortableDesktop.Cubit -ErrorAction SilentlyContinue | Stop-Process -Force
    if (Test-Path $Output) { Remove-Item $Output -Recurse -Force }
    New-Item -ItemType Directory -Path $Output -Force | Out-Null

    $arguments = @(
        "publish", "PortableDesktop.Cubit/PortableDesktop.Cubit.csproj",
        "-c", "Release",
        "-r", $Runtime,
        "-p:DebugType=none",
        "-o", $Output
    )

    if ($Framework) {
        $arguments += @("--self-contained", "false", "-p:PublishSingleFile=true")
    }
    else {
        $arguments += @(
            "--self-contained", "true",
            "-p:PublishSingleFile=true",
            "-p:IncludeNativeLibrariesForSelfExtract=true",
            "-p:EnableCompressionInSingleFile=true"
        )
    }

    & dotnet @arguments
    if ($LASTEXITCODE -ne 0) { throw "dotnet publish failed: $LASTEXITCODE" }

    $files = Get-ChildItem $Output -File
    $total = ($files | Measure-Object -Property Length -Sum).Sum
    Write-Host ""
    $files | Sort-Object Length -Descending |
        ForEach-Object { Write-Host ("  {0,-32} {1,8:N1} MB" -f $_.Name, ($_.Length / 1MB)) }
    Write-Host ("  共 {0} 个文件，{1:N1} MB" -f $files.Count, ($total / 1MB))

    if ($Zip) {
        $archive = Join-Path (Split-Path -Parent $Output) ((Split-Path -Leaf $Output) + ".zip")
        if (Test-Path $archive) { Remove-Item $archive -Force }
        Compress-Archive -Path (Join-Path $Output "*") -DestinationPath $archive
        Write-Host ("  已打包 {0}（{1:N1} MB）" -f $archive, ((Get-Item $archive).Length / 1MB))
    }
}
finally {
    Pop-Location
}
