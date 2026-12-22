using System.Diagnostics;
using System.Reflection;
using Microsoft.Extensions.Logging;
using WorkPulse.Agent.Core;

namespace WorkPulse.Agent.Windows;

/// <summary>
/// Replaces the program with a signed newer one. A scheduled task of Windows runs it, because an
/// employee has no right to change programs. It never stops a running agent: the update waits until
/// nobody is signed in, usually until the computer starts the next time.
/// </summary>
internal sealed partial class Updater(string program, string workplace, ILogger log)
{
    private const string FileName = "WorkPulseAgent.exe";
    private readonly string _previous = Path.Combine(workplace, "previous");
    private readonly string _setup = Path.Combine(workplace, "setup.exe");
    private readonly string _ready = Path.Combine(workplace, "ready-version.txt");
    private readonly string _refused = Path.Combine(workplace, "refused-version.txt");

    /// <summary>Only administrators can write here, as in the folder of the program itself.</summary>
    public static string Workplace => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "WorkPulse Updates");

    public static bool IsBuiltIn
    {
        get
        {
            using var source = UpdateSource.BuiltIn(Assembly.GetExecutingAssembly());
            return source is not null;
        }
    }

    /// <summary>Look for a newer version, fetch it, and hand over to a copy of this program.</summary>
    public async Task<int> LookAsync(Version current)
    {
        using var source = UpdateSource.BuiltIn(Assembly.GetExecutingAssembly());
        if (source is null)
        {
            LogNothing(log, "this build has no updates");
            return 0;
        }
        try
        {
            // Fetched earlier, so it needs no network now. The computer may just have started.
            if (Ready() is { } waiting && waiting > current && !IsAgentRunning())
            {
                HandOver(current, waiting);
                return 0;
            }
            var offer = await source.FindAsync(current, CancellationToken.None).ConfigureAwait(false);
            if (offer is null)
            {
                LogNothing(log, "this is the newest version");
                return 0;
            }
            if (File.Exists(_refused) && File.ReadAllText(_refused) == offer.Version.ToString())
            {
                LogNothing(log, "the newest version did not work on this computer");
                return 0;
            }
            if (Ready() != offer.Version)
            {
                Directory.CreateDirectory(workplace);
                File.Delete(_ready);
                await source.DownloadAsync(offer, _setup, CancellationToken.None).ConfigureAwait(false);
                await File.WriteAllTextAsync(_ready, offer.Version.ToString()).ConfigureAwait(false);
            }
            if (IsAgentRunning())
            {
                LogNothing(log, "it is ready, and waits until nobody is signed in");
                return 0;
            }
            HandOver(current, offer.Version);
            return 0;
        }
        catch (Exception exception) when (exception is HttpRequestException or TaskCanceledException
            or UpdateRefusedException or IOException or UnauthorizedAccessException)
        {
            LogFailed(log, exception);
            return 1;
        }
    }

    /// <summary>In the copy: run the installer, try the new program, and go back if it does not work.</summary>
    public int Apply(string version)
    {
        var works = false;
        try
        {
            var installed = Run(
                _setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", $"/LOG={Path.Combine(workplace, "setup.log")}");
            works = installed == 0 && Run(Path.Combine(program, FileName), "--check") == 0;
            if (!works)
            {
                LogGoingBack(log, version, installed);
                Copy(_previous, program);
                if (installed == 0)
                {
                    File.WriteAllText(_refused, version);
                }
            }
            else
            {
                LogUpdated(log, version);
            }
        }
        finally
        {
            File.Delete(_ready);
            File.Delete(_setup);
            // Somebody may have signed in meanwhile, when the program was not there. Nothing happens otherwise.
            _ = Run("schtasks.exe", "/Run", "/TN", @"WorkPulse\Start");
        }
        return works ? 0 : 1;
    }

    /// <summary>The version whose complete installer is on this computer.</summary>
    private Version? Ready() =>
        File.Exists(_setup) && File.Exists(_ready) && Version.TryParse(File.ReadAllText(_ready), out var version)
            ? version
            : null;

    private void HandOver(Version current, Version next)
    {
        if (Directory.Exists(_previous))
        {
            Directory.Delete(_previous, recursive: true);
        }
        Copy(program, _previous);
        LogUpdating(log, current, next);
        // This file cannot be replaced while it runs, so the copy does the rest. It is also the way back.
        using var copy = Process.Start(
            Path.Combine(_previous, FileName), ["--apply-update", program, next.ToString()]);
    }

    private static bool IsAgentRunning()
    {
        var found = Process.GetProcessesByName(Path.GetFileNameWithoutExtension(FileName));
        var others = found.Any(process => process.Id != Environment.ProcessId);
        foreach (var process in found)
        {
            process.Dispose();
        }
        return others;
    }

    private static int Run(string file, params string[] arguments)
    {
        using var process = Process.Start(new ProcessStartInfo(file, arguments) { CreateNoWindow = true })!;
        if (process.WaitForExit(TimeSpan.FromMinutes(10)))
        {
            return process.ExitCode;
        }
        process.Kill(entireProcessTree: true);
        return -1;
    }

    private static void Copy(string from, string to)
    {
        foreach (var file in Directory.EnumerateFiles(from, "*", SearchOption.AllDirectories))
        {
            var target = Path.Combine(to, Path.GetRelativePath(from, file));
            Directory.CreateDirectory(Path.GetDirectoryName(target)!);
            File.Copy(file, target, overwrite: true);
        }
    }

    [LoggerMessage(LogLevel.Information, "No update: {Reason}")]
    private static partial void LogNothing(ILogger log, string reason);

    [LoggerMessage(LogLevel.Information, "Updating from {Current} to {Version}")]
    private static partial void LogUpdating(ILogger log, Version current, Version version);

    [LoggerMessage(LogLevel.Information, "Version {Version} is installed")]
    private static partial void LogUpdated(ILogger log, string version);

    [LoggerMessage(LogLevel.Error, "Version {Version} does not work, so the one before is back. Installer: {Code}")]
    private static partial void LogGoingBack(ILogger log, string version, int code);

    [LoggerMessage(LogLevel.Warning, "The update did not work and is tried again later")]
    private static partial void LogFailed(ILogger log, Exception exception);
}
