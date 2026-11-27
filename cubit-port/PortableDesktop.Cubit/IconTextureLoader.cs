using System.Runtime.InteropServices;
using Cubit.ImGui.Rendering;

namespace Cubit.Apps.PortableDesktop;

/// <summary>
/// 把 Shell 的 HICON 转成 ImGui 能上传的 RGBA8 纹理。
///
/// 旧版靠 WPF 的 Imaging.CreateBitmapSourceFromHIcon 一行完成，
/// Cubit 没有 WPF，所以这里自己做：GetIconInfo 取色位图 → GetDIBits 读 BGRA →
/// 转成 RGBARGBA 顺序。32bpp 图标通常带 alpha，alpha 全 0 的老图标退回用 mask 位推导透明区。
/// </summary>
internal sealed class IconTextureLoader : IDisposable
{
    private readonly ImGuiRenderer _renderer;

    /// <summary>失败结果也缓存：缺图标的条目不该每帧都重走一次 Shell API。</summary>
    private readonly Dictionary<string, ImGuiTextureHandle?> _cache = new(StringComparer.OrdinalIgnoreCase);
    private readonly List<ImGuiTextureHandle> _created = [];
    private bool _disposed;

    public IconTextureLoader(ImGuiRenderer renderer)
    {
        _renderer = renderer ?? throw new ArgumentNullException(nameof(renderer));
    }

    public int CachedCount => _created.Count;

    /// <summary>取图标纹理；任何失败都返回 null，调用方画占位块即可。</summary>
    public ImGuiTextureHandle? Get(string? filePath, int iconIndex = 0)
    {
        if (string.IsNullOrWhiteSpace(filePath))
        {
            return null;
        }

        var key = iconIndex + "|" + filePath;
        if (_cache.TryGetValue(key, out var cached))
        {
            return cached;
        }

        ImGuiTextureHandle? handle = null;
        if (TryLoadPixels(filePath, iconIndex, out var pixels, out var width, out var height))
        {
            try
            {
                handle = _renderer.CreateStaticTexture(pixels, width, height);
                _created.Add(handle.Value);
            }
            catch (Exception)
            {
                // 纹理上传失败属于显示问题，不该让整个面板挂掉
                handle = null;
            }
        }

        _cache[key] = handle;
        return handle;
    }

    public void Dispose()
    {
        if (_disposed)
        {
            return;
        }

        _disposed = true;
        foreach (var handle in _created)
        {
            _renderer.ReleaseStaticTexture(handle);
        }

        _created.Clear();
        _cache.Clear();
    }

    private static bool TryLoadPixels(string path, int iconIndex, out byte[] pixels, out int width, out int height)
    {
        pixels = [];
        width = 0;
        height = 0;

        var icon = ExtractIcon(path, iconIndex);
        if (icon == IntPtr.Zero)
        {
            return false;
        }

        try
        {
            return TryConvertIcon(icon, out pixels, out width, out height);
        }
        finally
        {
            DestroyIcon(icon);
        }
    }

    private static IntPtr ExtractIcon(string path, int iconIndex)
    {
        if (Directory.Exists(path) || File.Exists(path))
        {
            if (iconIndex != 0)
            {
                var large = new IntPtr[1];
                if (ExtractIconEx(path, iconIndex, large, null, 1) > 0 && large[0] != IntPtr.Zero)
                {
                    return large[0];
                }
            }

            return ShellIcon(path, 0, useFileAttributes: false);
        }

        // 目标被移动/删除：按扩展名向外壳要一个类型图标，比灰块有信息量
        return ShellIcon(path, FileAttributeNormal, useFileAttributes: true);
    }

    private static IntPtr ShellIcon(string path, uint attributes, bool useFileAttributes)
    {
        var info = new SHFILEINFO();
        var flags = ShgfiIcon | ShgfiLargeIcon | (useFileAttributes ? ShgfiUseFileAttributes : 0u);
        var result = SHGetFileInfo(path, attributes, ref info, (uint)Marshal.SizeOf<SHFILEINFO>(), flags);
        return result != IntPtr.Zero ? info.hIcon : IntPtr.Zero;
    }

    private static bool TryConvertIcon(IntPtr icon, out byte[] pixels, out int width, out int height)
    {
        pixels = [];
        width = 0;
        height = 0;

        if (!GetIconInfo(icon, out var info))
        {
            return false;
        }

        try
        {
            if (info.hbmColor == IntPtr.Zero)
            {
                // 单色图标（只有 mask），没有可靠的颜色信息，直接放弃
                return false;
            }

            var bitmap = default(BITMAP);
            if (GetObject(info.hbmColor, Marshal.SizeOf<BITMAP>(), ref bitmap) == 0)
            {
                return false;
            }

            width = bitmap.bmWidth;
            height = bitmap.bmHeight;
            if (width <= 0 || height <= 0 || width > 1024 || height > 1024)
            {
                return false;
            }

            var dc = GetDC(IntPtr.Zero);
            if (dc == IntPtr.Zero)
            {
                return false;
            }

            try
            {
                var bgra = new byte[width * height * 4];
                if (!ReadBits(dc, info.hbmColor, width, height, bgra))
                {
                    return false;
                }

                pixels = ToRgba(bgra, width, height);

                // 32bpp 但 alpha 全 0：老式图标不写 alpha，透明区只在 mask 里
                if (!HasAnyAlpha(pixels))
                {
                    ApplyMaskAlpha(dc, info.hbmMask, width, height, pixels);
                }

                return true;
            }
            finally
            {
                ReleaseDC(IntPtr.Zero, dc);
            }
        }
        finally
        {
            if (info.hbmColor != IntPtr.Zero)
            {
                DeleteObject(info.hbmColor);
            }

            if (info.hbmMask != IntPtr.Zero)
            {
                DeleteObject(info.hbmMask);
            }
        }
    }

    private static bool ReadBits(IntPtr dc, IntPtr bitmap, int width, int height, byte[] destination)
    {
        var info = new BITMAPINFO
        {
            bmiHeader = new BITMAPINFOHEADER
            {
                biSize = (uint)Marshal.SizeOf<BITMAPINFOHEADER>(),
                biWidth = width,
                biHeight = -height,
                biPlanes = 1,
                biBitCount = 32,
                biCompression = BiRgb,
            },
        };

        return GetDIBits(dc, bitmap, 0, (uint)height, destination, ref info, DibRgbColors) != 0;
    }

    private static byte[] ToRgba(byte[] bgra, int width, int height)
    {
        var rgba = new byte[bgra.Length];
        for (var index = 0; index < bgra.Length; index += 4)
        {
            rgba[index] = bgra[index + 2];
            rgba[index + 1] = bgra[index + 1];
            rgba[index + 2] = bgra[index];
            rgba[index + 3] = bgra[index + 3];
        }

        return rgba;
    }

    private static bool HasAnyAlpha(byte[] rgba)
    {
        for (var index = 3; index < rgba.Length; index += 4)
        {
            if (rgba[index] != 0)
            {
                return true;
            }
        }

        return false;
    }

    /// <summary>mask 里 bit=1 表示该像素透明，1bpp 每行按 4 字节对齐。</summary>
    private static void ApplyMaskAlpha(IntPtr dc, IntPtr maskBitmap, int width, int height, byte[] rgba)
    {
        if (maskBitmap == IntPtr.Zero)
        {
            for (var index = 3; index < rgba.Length; index += 4)
            {
                rgba[index] = 255;
            }

            return;
        }

        var stride = ((width + 31) / 32) * 4;
        var mask = new byte[stride * height];
        var info = new BITMAPINFO
        {
            bmiHeader = new BITMAPINFOHEADER
            {
                biSize = (uint)Marshal.SizeOf<BITMAPINFOHEADER>(),
                biWidth = width,
                biHeight = -height,
                biPlanes = 1,
                biBitCount = 1,
                biCompression = BiRgb,
            },
        };

        if (GetDIBits(dc, maskBitmap, 0, (uint)height, mask, ref info, DibRgbColors) == 0)
        {
            for (var index = 3; index < rgba.Length; index += 4)
            {
                rgba[index] = 255;
            }

            return;
        }

        for (var y = 0; y < height; y++)
        {
            for (var x = 0; x < width; x++)
            {
                var bit = (mask[y * stride + (x / 8)] >> (7 - (x % 8))) & 1;
                var alphaIndex = (y * width + x) * 4 + 3;
                rgba[alphaIndex] = bit == 1 ? (byte)0 : (byte)255;
            }
        }
    }

    private const uint ShgfiIcon = 0x0000_0100;
    private const uint ShgfiLargeIcon = 0x0000_0000;
    private const uint ShgfiUseFileAttributes = 0x0000_0010;
    private const uint FileAttributeNormal = 0x0000_0080;
    private const uint BiRgb = 0;
    private const uint DibRgbColors = 0;

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct SHFILEINFO
    {
        public IntPtr hIcon;
        public int iIcon;
        public uint dwAttributes;

        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 260)]
        public string szDisplayName;

        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 80)]
        public string szTypeName;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct ICONINFO
    {
        public int fIcon;
        public int xHotspot;
        public int yHotspot;
        public IntPtr hbmMask;
        public IntPtr hbmColor;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct BITMAP
    {
        public int bmType;
        public int bmWidth;
        public int bmHeight;
        public int bmWidthBytes;
        public ushort bmPlanes;
        public ushort bmBitsPixel;
        public IntPtr bmBits;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct BITMAPINFOHEADER
    {
        public uint biSize;
        public int biWidth;
        public int biHeight;
        public ushort biPlanes;
        public ushort biBitCount;
        public uint biCompression;
        public uint biSizeImage;
        public int biXPelsPerMeter;
        public int biYPelsPerMeter;
        public uint biClrUsed;
        public uint biClrImportant;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct BITMAPINFO
    {
        public BITMAPINFOHEADER bmiHeader;
        public uint bmiColors;
    }

    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr SHGetFileInfo(string pszPath, uint dwFileAttributes, ref SHFILEINFO psfi, uint cbFileInfo, uint uFlags);

    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    private static extern uint ExtractIconEx(string lpszFile, int nIconIndex, IntPtr[]? phiconLarge, IntPtr[]? phiconSmall, uint nIcons);

    [DllImport("user32.dll")]
    private static extern bool DestroyIcon(IntPtr hIcon);

    [DllImport("user32.dll")]
    private static extern bool GetIconInfo(IntPtr hIcon, out ICONINFO piconinfo);

    [DllImport("user32.dll")]
    private static extern IntPtr GetDC(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern int ReleaseDC(IntPtr hWnd, IntPtr hDC);

    [DllImport("gdi32.dll")]
    private static extern int GetObject(IntPtr hObject, int nCount, ref BITMAP lpObject);

    [DllImport("gdi32.dll")]
    private static extern int GetDIBits(IntPtr hdc, IntPtr hbm, uint start, uint cLines, byte[] lpvBits, ref BITMAPINFO lpbmi, uint usage);

    [DllImport("gdi32.dll")]
    private static extern bool DeleteObject(IntPtr hObject);
}
