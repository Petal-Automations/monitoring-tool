using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using Microsoft.Win32;
using WorkPulse.Agent.Core;

namespace WorkPulse.Agent.Windows;

/// <summary>
/// Looks at when the computer was last used, and at the program in front. It installs no hooks, so it
/// cannot see keys, clicks or their order. Window titles are never recorded.
/// </summary>
internal sealed partial class ForegroundWatcher : IActivitySource, IDisposable
{
    private const uint QueryLimitedInformation = 0x1000;
    internal const string StoreAppHost = "applicationframehost.exe";

    private readonly BrowserAddress _browser = new();
    private readonly Dictionary<string, string> _names = [];
    private volatile bool _locked;

    public ForegroundWatcher() => SystemEvents.SessionSwitch += OnSessionSwitch;

    public void Dispose() => SystemEvents.SessionSwitch -= OnSessionSwitch;

    public ActivitySample Read(bool programs, bool websites)
    {
        var idle = IdleTime();
        if (_locked || (!programs && !websites) || GetForegroundWindow() is var window && window == 0)
        {
            return new ActivitySample(idle, _locked);
        }
        if (ProgramOf(window) is not { } path)
        {
            return new ActivitySample(idle);
        }
        var file = Path.GetFileName(path).ToLowerInvariant();
        return new ActivitySample(
            idle,
            Program: file,
            ProgramName: programs ? NameOf(path) : null,
            Website: websites ? _browser.DomainIn(window, file) : null);
    }

    internal static TimeSpan IdleTime()
    {
        var info = new LastInputInfo { Size = (uint)Marshal.SizeOf<LastInputInfo>() };
        if (!GetLastInputInfo(ref info))
        {
            throw new Win32Exception(Marshal.GetLastPInvokeError());
        }
        // Both counters are 32 bits wide and start again after 49 days, which this subtraction survives.
        return TimeSpan.FromMilliseconds(unchecked((uint)Environment.TickCount - info.Time));
    }

    /// <summary>The path of the program that owns a window, or null when Windows does not tell.</summary>
    internal static string? ProgramOf(nint window)
    {
        _ = GetWindowThreadProcessId(window, out var process);
        var path = PathOf(process);
        if (path is null || !Path.GetFileName(path).Equals(StoreAppHost, StringComparison.OrdinalIgnoreCase))
        {
            return path;
        }
        // Apps from the store are drawn inside a window of Windows itself. The app owns a window in it.
        uint app = 0;
        EnumChildWindows(
            window,
            (child, unused) =>
            {
                _ = GetWindowThreadProcessId(child, out var owner);
                if (owner != process)
                {
                    app = owner;
                }
                return app == 0;
            },
            0);
        return app == 0 ? path : PathOf(app) ?? path;
    }

    /// <summary>The name that the maker of the program gave it, such as "Microsoft Excel".</summary>
    internal string NameOf(string path)
    {
        if (!_names.TryGetValue(path, out var name))
        {
            string? described = null;
            try
            {
                described = FileVersionInfo.GetVersionInfo(path).FileDescription?.Trim();
            }
            catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
            {
                // The file name is good enough.
            }
            name = string.IsNullOrEmpty(described) ? Path.GetFileName(path) : described;
            _names[path] = name = name[..Math.Min(name.Length, 200)];
        }
        return name;
    }

    private static string? PathOf(uint process)
    {
        var handle = OpenProcess(QueryLimitedInformation, false, process);
        if (handle == 0)
        {
            return null;
        }
        try
        {
            var path = new char[1024];
            var length = path.Length;
            return QueryFullProcessImageName(handle, 0, path, ref length) ? new string(path, 0, length) : null;
        }
        finally
        {
            CloseHandle(handle);
        }
    }

    private void OnSessionSwitch(object sender, SessionSwitchEventArgs change) => _locked = change.Reason switch
    {
        SessionSwitchReason.SessionLock or SessionSwitchReason.ConsoleDisconnect
            or SessionSwitchReason.RemoteDisconnect => true,
        SessionSwitchReason.SessionUnlock => false,
        _ => _locked,
    };

    [StructLayout(LayoutKind.Sequential)]
    private struct LastInputInfo
    {
        public uint Size;
        public uint Time;
    }

    private delegate bool WindowCallback(nint window, nint parameter);

    [LibraryImport("user32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static partial bool GetLastInputInfo(ref LastInputInfo info);

    [LibraryImport("user32.dll")]
    private static partial nint GetForegroundWindow();

    [LibraryImport("user32.dll")]
    private static partial uint GetWindowThreadProcessId(nint window, out uint process);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool EnumChildWindows(nint parent, WindowCallback callback, nint parameter);

    [LibraryImport("kernel32.dll")]
    private static partial nint OpenProcess(
        uint access, [MarshalAs(UnmanagedType.Bool)] bool inherit, uint process);

    [LibraryImport("kernel32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static partial bool CloseHandle(nint handle);

    [LibraryImport(
        "kernel32.dll", EntryPoint = "QueryFullProcessImageNameW", StringMarshalling = StringMarshalling.Utf16)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static partial bool QueryFullProcessImageName(
        nint process, uint flags, [Out] char[] path, ref int length);
}
