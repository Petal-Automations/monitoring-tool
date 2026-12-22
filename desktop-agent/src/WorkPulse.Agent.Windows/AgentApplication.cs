using Microsoft.Extensions.Logging;
using WorkPulse.Agent.Core;

namespace WorkPulse.Agent.Windows;

/// <summary>The icon next to the clock. It is there for as long as the agent runs.</summary>
internal sealed partial class AgentApplication : ApplicationContext
{
    // Windows allows about five seconds when it shuts down.
    private static readonly TimeSpan StopPatience = TimeSpan.FromSeconds(3);

    private readonly AgentRuntime _runtime;
    private readonly ILogger _log;
    private readonly Control _uiThread = new();
    private readonly SessionWatcher _session;
    private readonly NotifyIcon _icon;
    private readonly StatusForm _status;
    private readonly CancellationTokenSource _cancel = new();
    private readonly RegisteredWaitHandle _showRequests;
    private readonly RegisteredWaitHandle _quitRequests;
    private readonly Task _running;
    private ConnectionState? _shown;

    public AgentApplication(
        AgentRuntime runtime, IComputer computer, WaitHandle showRequest, WaitHandle quitRequest, ILogger log, bool startedByWindows)
    {
        _runtime = runtime;
        _log = log;
        _ = _uiThread.Handle; // creates the window that receives calls from other threads

        _status = new StatusForm(computer.Info.AgentVersion);
        _status.LinkRequested += (_, _) => ShowLinkForm();

        var menu = new ContextMenuStrip();
        menu.Items.Add("Show status", null, (_, _) => ShowStatus());
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Quit", null, (_, _) => Quit());
        _icon = new NotifyIcon
        {
            Icon = Theme.AppIcon,
            Text = "WorkPulse",
            ContextMenuStrip = menu,
            Visible = true,
        };
        _icon.MouseClick += (_, click) =>
        {
            if (click.Button == MouseButtons.Left)
            {
                ShowStatus();
            }
        };

        _runtime.StatusChanged += (_, _) => _uiThread.BeginInvoke(Refresh);
        _session = new SessionWatcher(StopAndExit);
        _showRequests = OnSignal(showRequest, ShowStatus);
        _quitRequests = OnSignal(quitRequest, () => StopAndExit(EventKind.AgentStopped));

        _runtime.Start();
        Refresh();
        _running = Task.Run(() => _runtime.RunAsync(_cancel.Token));
        _ = _running.ContinueWith(
            task => _uiThread.BeginInvoke(() => Crash(task.Exception!)),
            CancellationToken.None,
            TaskContinuationOptions.OnlyOnFaulted,
            TaskScheduler.Default);

        if (!startedByWindows || _runtime.Status.State == ConnectionState.NotLinked)
        {
            ShowStatus();
        }
        else
        {
            _icon.ShowBalloonTip(
                5000, "WorkPulse is running", "Click the icon to see what is recorded.", ToolTipIcon.Info);
        }
    }

    public int ExitCode { get; private set; }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            _session.DestroyHandle();
            _showRequests.Unregister(null);
            _quitRequests.Unregister(null);
            _icon.ContextMenuStrip?.Dispose();
            _icon.Dispose();
            _status.Dispose();
            _uiThread.Dispose();
            _cancel.Dispose();
        }
        base.Dispose(disposing);
    }

    private RegisteredWaitHandle OnSignal(WaitHandle signal, Action action) =>
        ThreadPool.RegisterWaitForSingleObject(
            signal, (_, _) => _uiThread.BeginInvoke(action), null, Timeout.Infinite, executeOnlyOnce: false);

    private void Refresh()
    {
        var status = _runtime.Status;
        var (title, _) = Theme.Describe(status);
        _icon.Text = $"WorkPulse: {title}";
        _status.Display(status);
        if (_shown == ConnectionState.Connected && status.State == ConnectionState.NotLinked)
        {
            _icon.ShowBalloonTip(5000, "WorkPulse", status.Problem ?? title, ToolTipIcon.Warning);
        }
        _shown = status.State;
    }

    private void ShowStatus()
    {
        _status.Show();
        _status.WindowState = FormWindowState.Normal;
        _status.Activate();
    }

    private void ShowLinkForm()
    {
        using var form = new LinkForm(_runtime);
        form.ShowDialog(_status);
    }

    private void Quit()
    {
        var linked = _runtime.Status.State != ConnectionState.NotLinked;
        if (linked && MessageBox.Show(
                "If you quit, WorkPulse stops recording until you start it again or sign in to Windows. "
                + "Your organization can see that the agent was stopped.",
                "Quit WorkPulse?",
                MessageBoxButtons.OKCancel,
                MessageBoxIcon.Question) != DialogResult.OK)
        {
            return;
        }
        StopAndExit(EventKind.AgentStopped);
    }

    private void StopAndExit(EventKind reason)
    {
        _cancel.Cancel();
        // On another thread, because this one must not wait for work that needs it.
        Task.Run(() => _runtime.StopAsync(reason, StopPatience)).Wait(StopPatience + TimeSpan.FromSeconds(1));
        ExitThread();
    }

    private void Crash(AggregateException exception)
    {
        ExitCode = 1;
        throw new InvalidOperationException("The background work ended.", exception);
    }

    [LoggerMessage(LogLevel.Critical, "The agent crashed")]
    public static partial void LogCrash(ILogger log, Exception exception);
}
