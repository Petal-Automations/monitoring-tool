using System.ComponentModel;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using WorkPulse.Agent.Core;

namespace WorkPulse.Agent.Windows;

/// <summary>
/// Takes pictures of all screens with the ordinary interface of Windows. Windows that protect themselves
/// against pictures stay black in them.
/// </summary>
internal sealed partial class ScreenCamera : IScreen
{
    /// <summary>The largest file that the server accepts.</summary>
    internal const int LargestFile = 3_000_000;

    private const int LongestSide = 3840;
    private const long Quality = 60;
    private const int Cloaked = 14;

    private static readonly ImageCodecInfo Jpeg =
        ImageCodecInfo.GetImageEncoders().Single(codec => codec.FormatID == ImageFormat.Jpeg.Guid);

    private readonly BrowserAddress _browser = new();

    public ScreenContent Look(bool websites)
    {
        var programs = new HashSet<string>();
        var domains = new HashSet<string>();
        var (hidden, unknownProgram, unknownWebsite) = (false, false, false);
        foreach (var window in VisibleWindows())
        {
            var file = Path.GetFileName(ForegroundWatcher.ProgramOf(window))?.ToLowerInvariant();
            if (file is null or ForegroundWatcher.StoreAppHost)
            {
                unknownProgram = true;
                continue;
            }
            programs.Add(file);
            var page = _browser.Inspect(window, file);
            hidden |= page.Kind == PageKind.PrivateOrUnknown;
            if (websites && page.Kind == PageKind.Ordinary)
            {
                unknownWebsite |= page.Domain is null;
                if (page.Domain is not null)
                {
                    domains.Add(page.Domain);
                }
            }
        }
        return new ScreenContent(programs, domains, hidden, unknownProgram, unknownWebsite);
    }

    public ScreenPicture? Take()
    {
        var area = SystemInformation.VirtualScreen;
        try
        {
            using var screens = new Bitmap(area.Width, area.Height, PixelFormat.Format24bppRgb);
            using (var graphics = Graphics.FromImage(screens))
            {
                graphics.CopyFromScreen(area.Location, Point.Empty, area.Size);
            }
            return Encode(screens);
        }
        catch (Exception exception) when (exception is Win32Exception or ExternalException or ArgumentException)
        {
            // Windows refuses while the screen is locked or asks for an administrator, for example.
            return null;
        }
    }

    /// <summary>Make a JPEG that the server accepts, smaller than the screens if it has to be.</summary>
    internal static ScreenPicture Encode(Bitmap screens)
    {
        for (var scale = Math.Min(1.0, (double)LongestSide / Math.Max(screens.Width, screens.Height)); ; scale *= 0.7)
        {
            var size = new Size(
                Math.Max(1, (int)(screens.Width * scale)), Math.Max(1, (int)(screens.Height * scale)));
            using var picture = new Bitmap(size.Width, size.Height, PixelFormat.Format24bppRgb);
            using (var graphics = Graphics.FromImage(picture))
            {
                graphics.InterpolationMode = InterpolationMode.HighQualityBicubic;
                graphics.PixelOffsetMode = PixelOffsetMode.HighQuality;
                graphics.DrawImage(screens, new Rectangle(Point.Empty, size));
            }
            using var file = new MemoryStream();
            using var options = new EncoderParameters(1);
            options.Param[0] = new EncoderParameter(Encoder.Quality, Quality);
            picture.Save(file, Jpeg, options);
            if (file.Length <= LargestFile)
            {
                return new ScreenPicture(file.ToArray(), size.Width, size.Height);
            }
        }
    }

    /// <summary>
    /// All windows that are open and not minimized, also behind others. Whether another window really
    /// covers one completely is hard to know, and a wrong guess would show what must stay hidden.
    /// </summary>
    internal static List<nint> VisibleWindows()
    {
        var found = new List<nint>();
        EnumWindows(
            (window, _) =>
            {
                if (IsWindowVisible(window) && !IsIconic(window)
                    && DwmGetWindowAttribute(window, Cloaked, out var cloaked, sizeof(int)) == 0 && cloaked == 0
                    && GetWindowRect(window, out var area) && area.Right > area.Left && area.Bottom > area.Top)
                {
                    found.Add(window);
                }
                return true;
            },
            0);
        return found;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct Area
    {
        public int Left;
        public int Top;
        public int Right;
        public int Bottom;
    }

    private delegate bool WindowCallback(nint window, nint parameter);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool EnumWindows(WindowCallback callback, nint parameter);

    [LibraryImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static partial bool IsWindowVisible(nint window);

    [LibraryImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static partial bool IsIconic(nint window);

    [LibraryImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static partial bool GetWindowRect(nint window, out Area area);

    [LibraryImport("dwmapi.dll")]
    private static partial int DwmGetWindowAttribute(nint window, int attribute, out int value, int size);
}
