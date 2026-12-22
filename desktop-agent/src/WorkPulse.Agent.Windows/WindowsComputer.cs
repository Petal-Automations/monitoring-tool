using System.Diagnostics.Eventing.Reader;
using System.Security.Cryptography;
using Microsoft.Win32;
using WorkPulse.Agent.Core;

namespace WorkPulse.Agent.Windows;

internal sealed class WindowsComputer : IComputer
{
    public WindowsComputer()
    {
        Info = new ComputerInfo(Environment.MachineName, WindowsVersion(), Application.ProductVersion);
        BootTime = LastBootFromEventLog() ?? DateTimeOffset.UtcNow.AddMilliseconds(-Environment.TickCount64);
    }

    public ComputerInfo Info { get; }

    public long FreeSpace(string folder) =>
        new DriveInfo(Path.GetPathRoot(Path.GetFullPath(folder))!).AvailableFreeSpace;

    public DateTimeOffset BootTime { get; }

    /// <summary>
    /// With "fast startup", which is on by default, shutting down does not reset the uptime counter. The
    /// kernel still logs every start, so the log comes first and the counter is the fallback.
    /// </summary>
    internal static DateTimeOffset? LastBootFromEventLog()
    {
        const string query = "*[System[Provider[@Name='Microsoft-Windows-Kernel-Boot'] and EventID=27]]";
        try
        {
            using var reader = new EventLogReader(
                new EventLogQuery("System", PathType.LogName, query) { ReverseDirection = true });
            using var newest = reader.ReadEvent();
            return newest?.TimeCreated is { } time ? new DateTimeOffset(time) : null;
        }
        catch (Exception exception) when (exception is EventLogException or UnauthorizedAccessException)
        {
            return null;
        }
    }

    private static string WindowsVersion()
    {
        var version = Environment.OSVersion.Version;
        // Windows 11 still calls itself 10.0 and differs only in the build number.
        var name = version.Build >= 22000 ? "Windows 11" : "Windows 10";
        using var key = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\Windows NT\CurrentVersion");
        if (key?.GetValue("InstallationType") as string == "Server")
        {
            name = key.GetValue("ProductName") as string ?? "Windows Server";
        }
        return $"{name} {key?.GetValue("DisplayVersion")} (build {version.Build})";
    }
}

/// <summary>Windows Data Protection: only this Windows user on this computer can decrypt.</summary>
internal sealed class DataProtection : ISecretProtector
{
    private static readonly byte[] Purpose = "WorkPulse agent state"u8.ToArray();

    public byte[] Protect(byte[] data) => ProtectedData.Protect(data, Purpose, DataProtectionScope.CurrentUser);

    public byte[] Unprotect(byte[] data) => ProtectedData.Unprotect(data, Purpose, DataProtectionScope.CurrentUser);
}
