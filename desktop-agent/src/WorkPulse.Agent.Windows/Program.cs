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

        // One agent for each signed-in user. Starting it again shows the window of the first.
        using var show = new EventWaitHandle(false, EventResetMode.AutoReset, InstanceName, out var first);
        if (!first)
        {
            show.Set();
            return 0;
        }
        using var quit = new EventWaitHandle(false, EventResetMode.AutoReset, QuitName);
        SessionWatcher.RestartAfterUpdate("--startup");

        var directory = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "WorkPulse");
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
            var computer = new WindowsComputer();
            using var runtime = new AgentRuntime(
                directory,
                new DataProtection(),
                computer,
                server => new ApiClient(server, computer.Info.AgentVersion, TimeProvider.System),
                TimeProvider.System,
                loggers.CreateLogger<AgentRuntime>());
            using var application = new AgentApplication(
                runtime, computer, show, quit, log, startedByWindows: args.Contains("--startup"));
            Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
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
