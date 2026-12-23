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
    private readonly WaitingLink _waiting;
    private readonly Control _uiThread = new();
    private readonly SessionWatcher _session;
    private readonly NotifyIcon _icon;
    private readonly StatusForm _status;
    private readonly CancellationTokenSource _cancel = new();
    private readonly RegisteredWaitHandle _showRequests;
    private readonly RegisteredWaitHandle _quitRequests;
    private readonly Task _running;
    private readonly ForegroundWatcher _watcher = new();
    private readonly ToolStripMenuItem _break = new("Start a break") { Visible = false };
    private readonly System.Windows.Forms.Timer _breakReminder = new() { Interval = 60_000 };
    private readonly System.Windows.Forms.Timer _pictureSign = new() { Interval = 4_000 };
    private bool _toldAboutPictures;
    private DateTime _nextReminder;
    private AgentStatus? _shown;
    private NoticeForm? _noticeForm;
    private bool _linking;

    public AgentApplication(
        AgentRuntime runtime,
        IComputer computer,
        WaitingLink waiting,
        WaitHandle showRequest,
        WaitHandle quitRequest,
        ILogger log,
        bool startedByWindows)
    {
        _runtime = runtime;
        _log = log;
        _waiting = waiting;
        _ = _uiThread.Handle; // creates the window that receives calls from other threads

        _status = new StatusForm(computer.Info.AgentVersion);
        _status.LinkRequested += (_, _) => ShowLinkForm();

        _status.BreakRequested += (_, _) => ToggleBreak();
        _status.NoticeRequested += (_, _) => ShowNotice();
        _break.Click += (_, _) => ToggleBreak();
        _breakReminder.Tick += (_, _) => RemindOfBreak();
        _breakReminder.Start();
        _pictureSign.Tick += (_, _) =>
        {
            _pictureSign.Stop();
            _icon!.Icon = Theme.AppIcon;
        };

        var menu = new ContextMenuStrip();
        menu.Items.Add("Show status", null, (_, _) => ShowStatus());
        menu.Items.Add(_break);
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
        _runtime.PictureTaken += (_, _) => _uiThread.BeginInvoke(ShowPictureTaken);
        _session = new SessionWatcher(StopAndExit);
        _showRequests = OnSignal(showRequest, () =>
        {
            ShowStatus();
            _ = OfferWaitingLinkAsync();
        });
        _quitRequests = OnSignal(quitRequest, () => StopAndExit(EventKind.AgentStopped));

        _runtime.Start();
        Refresh();
        _running = Task.WhenAny(
            Task.Run(() => _runtime.RunAsync(_cancel.Token)),
            Task.Run(() => _runtime.ObserveAsync(_watcher, new ScreenCamera(), _cancel.Token))).Unwrap();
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
        // After the constructor, because the window for it holds the caller until it is closed.
        _uiThread.BeginInvoke(() => _ = OfferWaitingLinkAsync());
    }

    public int ExitCode { get; private set; }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            _breakReminder.Dispose();
            _pictureSign.Dispose();
            _watcher.Dispose();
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
        _break.Visible = status.Activity is ActivityState.Recording or ActivityState.OnBreak;
        _break.Text = Theme.BreakAction(status);
        if (_shown?.State == ConnectionState.Connected && status.State == ConnectionState.NotLinked)
        {
            _icon.ShowBalloonTip(5000, "WorkPulse", status.Problem ?? title, ToolTipIcon.Warning);
        }
        var before = _shown;
        _shown = status;
        if (status.Activity == ActivityState.NoticeNotAccepted
            && (before?.Activity != status.Activity || before.Policy?.NoticeVersion != status.Policy?.NoticeVersion))
        {
            ShowNotice();
        }
    }

    /// <summary>The icon gets a red dot for a moment. The first time, a message explains it.</summary>
    private void ShowPictureTaken()
    {
        _icon.Icon = Theme.PictureIcon;
        _pictureSign.Stop();
        _pictureSign.Start();
        if (!_toldAboutPictures)
        {
            _toldAboutPictures = true;
            _icon.ShowBalloonTip(
                5000,
                "WorkPulse took a picture of your screens",
                "The icon shows a red dot each time. You can see your pictures on your WorkPulse page.",
                ToolTipIcon.Info);
        }
    }

    private void ShowStatus()
    {
        _status.Show();
        _status.WindowState = FormWindowState.Normal;
        _status.Activate();
    }

    private void ShowNotice()
    {
        if (_runtime.Status is not { Activity: ActivityState.NoticeNotAccepted, Notice: { } notice, Policy: { } policy })
        {
            return;
        }
        _noticeForm?.Close();
        _noticeForm = new NoticeForm(_runtime, notice, policy);
        _noticeForm.Show();
        _noticeForm.Activate();
    }

    private void ToggleBreak()
    {
        _runtime.SetBreak(_runtime.Status.Activity != ActivityState.OnBreak);
        _nextReminder = DateTime.UtcNow.AddMinutes(1);
    }

    /// <summary>People forget to end a break, and then their work does not count.</summary>
    private void RemindOfBreak()
    {
        if (_runtime.Status.Activity == ActivityState.OnBreak
            && DateTime.UtcNow >= _nextReminder
            && ForegroundWatcher.IdleTime() < TimeSpan.FromMinutes(1))
        {
            _nextReminder = DateTime.UtcNow.AddMinutes(15);
            _icon.ShowBalloonTip(
                5000, "You are still on a break", "If you are back at work, end the break here.", ToolTipIcon.Info);
        }
    }

    private void ShowLinkForm()
    {
        if (_linking)
        {
            return;
        }
        _linking = true;
        try
        {
            using var form = new LinkForm(_runtime, _waiting);
            form.ShowDialog(_status);
        }
        finally
        {
            _linking = false;
        }
    }

    /// <summary>Show the notice for the link that came with the installer, without another click.</summary>
    private async Task OfferWaitingLinkAsync()
    {
        if (_linking || _waiting.Load() is not { } text || !EnrollmentLink.TryParse(text, out var link, out _))
        {
            return;
        }
        if (_runtime.Status.State is not (ConnectionState.NotLinked or ConnectionState.Rejected))
        {
            // Somebody installed the agent again. Only a link that still works is worth a question.
            try
            {
                await _runtime.PreviewAsync(link, _cancel.Token);
            }
            catch (ApiRefusedException)
            {
                _waiting.Delete();
                return;
            }
            catch (Exception exception) when (exception is ApiUnreachableException or OperationCanceledException)
            {
                return;
            }
        }
        ShowStatus();
        ShowLinkForm();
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
