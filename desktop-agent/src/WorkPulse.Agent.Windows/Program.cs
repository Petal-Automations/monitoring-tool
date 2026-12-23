using System.Reflection;
using Microsoft.Extensions.Logging;
using Serilog;
using Serilog.Extensions.Logging;
using Serilog.Formatting.Compact;
using WorkPulse.Agent.Core;

namespace WorkPulse.Agent.Windows;

internal static class Program
{
    private const string InstanceName = @"Local\WorkPulseAgent";
    private const string QuitName = @"Local\WorkPulseAgent.Quit";

    [STAThread]
    private static int Main(string[] args)
    {
        ApplicationConfiguration.Initialize();

        if (args.Contains("--quit"))
        {
            return QuitRunningAgent();
        }
        if (args is ["--check"])
        {
            // The updater asks a new version this. Getting here takes .NET, Windows Forms and the agent's core.
            using var icon = Theme.AppIcon;
            _ = Updater.IsBuiltIn;
            return 0;
        }
        if (args is ["--update"])
        {
            return Update(updater => updater.LookAsync(Assembly.GetExecutingAssembly().GetName().Version!)
                .GetAwaiter().GetResult());
        }
        if (args is ["--apply-update", var target, var version])
        {
            return Update(updater => updater.Apply(version), target);
        }

        var directory = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "WorkPulse");
        var waiting = new WaitingLink(directory, new DataProtection());
        if (args is ["--setup", var setup] && SetupFile.ReadLink(setup) is { } link)
        {
            // Before the next lines, so that an agent that already runs finds it as well.
            waiting.Save(link);
        }

        // One agent for each signed-in user. Starting it again shows the window of the first.
        using var show = new EventWaitHandle(false, EventResetMode.AutoReset, InstanceName, out var first);
        if (!first)
        {
            show.Set();
            return 0;
        }
        using var quit = new EventWaitHandle(false, EventResetMode.AutoReset, QuitName);
        SessionWatcher.RestartAfterUpdate("--startup");

        using var logger = new LoggerConfiguration()
            .WriteTo.File(
                new CompactJsonFormatter(),
                Path.Combine(directory, "logs", "agent-.log"),
                rollingInterval: RollingInterval.Day,
                retainedFileCountLimit: 14,
                fileSizeLimitBytes: 5_000_000)
            .CreateLogger();
        using var loggers = new SerilogLoggerFactory(logger);
        var log = loggers.CreateLogger<AgentApplication>();

        try
        {
            // Windows Forms refuses this after the first window exists.
            Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
            var computer = new WindowsComputer();
            using var runtime = new AgentRuntime(
                directory,
                new DataProtection(),
                computer,
                server => new ApiClient(server, computer.Info.AgentVersion, TimeProvider.System),
                TimeProvider.System,
                loggers.CreateLogger<AgentRuntime>());
            using var application = new AgentApplication(
                runtime, computer, waiting, show, quit, log, startedByWindows: args.Contains("--startup"));
            Application.Run(application);
            return application.ExitCode;
        }
#pragma warning disable CA1031 // The last chance to write down why the agent ends.
        catch (Exception exception)
#pragma warning restore CA1031
        {
            AgentApplication.LogCrash(log, exception);
            MessageBox.Show(
                "The WorkPulse agent has stopped because of a problem. Your work is not being recorded. "
                + "Start it again from the Start menu, and tell your administrator if this returns.",
                "WorkPulse",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error);
            return 1;
        }
    }

    /// <summary>For the scheduled task, which runs without a window and without a signed-in person.</summary>
    private static int Update(Func<Updater, int> work, string? target = null)
    {
        using var logger = new LoggerConfiguration()
            .WriteTo.File(
                new CompactJsonFormatter(),
                Path.Combine(Updater.Workplace, "updates.log"),
                fileSizeLimitBytes: 1_000_000,
                rollOnFileSizeLimit: true,
                retainedFileCountLimit: 2,
                shared: true)
            .CreateLogger();
        using var loggers = new SerilogLoggerFactory(logger);
        var program = target ?? AppContext.BaseDirectory.TrimEnd(Path.DirectorySeparatorChar);
        return work(new Updater(program, Updater.Workplace, loggers.CreateLogger<Updater>()));
    }

    /// <summary>For the uninstaller: ask the agent of this user to stop in order, and wait for it.</summary>
    private static int QuitRunningAgent()
    {
        if (!EventWaitHandle.TryOpenExisting(QuitName, out var quit))
        {
            return 0;
        }
        quit.Set();
        quit.Dispose();
        for (var i = 0; i < 50; i++)
        {
            if (!EventWaitHandle.TryOpenExisting(InstanceName, out var running))
            {
                return 0;
            }
            running.Dispose();
            Thread.Sleep(200);
        }
        return 1;
    }
}
