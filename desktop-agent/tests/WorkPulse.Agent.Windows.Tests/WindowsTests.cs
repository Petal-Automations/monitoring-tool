using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using Microsoft.Extensions.Logging.Abstractions;
using WorkPulse.Agent.Core;

namespace WorkPulse.Agent.Windows.Tests;

public sealed class WindowsTests
{
    private static readonly EnrollmentPreview Notice = new(
        "Lotus Support",
        "Ravi Kumar",
        "privacy@lotus.example",
        "v1",
        [
            "When this computer starts and shuts down, and when you sign out of Windows",
            "When the WorkPulse agent starts, stops and is connected",
            "The computer's name, its Windows version and the agent's version",
        ]);

    private static readonly DevicePolicy Policy = new(
        "v2",
        [
            .. Notice.DataCollected,
            "Whether you use the computer, during your working hours. After 5 minutes without keyboard or mouse "
                + "use, the time counts as idle. Keys and clicks themselves are never recorded",
            "The breaks that you start and end in the agent. Nothing else is recorded during a break",
            "Which program is in front, by its name. Window titles are never recorded",
            "A picture of your screens about every 2 minutes while you are active, deleted after 30 days. The "
                + "WorkPulse icon shows each picture. None is taken during breaks, when the computer is idle or "
                + "locked, or while a private browsing window or something on your organization's exclusion list "
                + "is visible",
        ],
        true,
        true,
        true,
        false,
        300,
        [],
        [],
        []);

    [Fact]
    public void Data_protection_hides_and_restores()
    {
        var protector = new DataProtection();
        var secret = "credential"u8.ToArray();
        var hidden = protector.Protect(secret);
        Assert.Equal(-1, hidden.AsSpan().IndexOf(secret));
        Assert.Equal(secret, protector.Unprotect(hidden));
        hidden[^1] ^= 1;
        Assert.ThrowsAny<CryptographicException>(() => protector.Unprotect(hidden));
    }

    [Fact]
    public void Windows_reports_the_last_boot()
    {
        var counter = DateTimeOffset.UtcNow.AddMilliseconds(-Environment.TickCount64);
        var logged = WindowsComputer.LastBootFromEventLog();
        Assert.NotNull(logged);
        Assert.InRange(logged.Value, counter.AddMinutes(-10), DateTimeOffset.UtcNow);
        var info = new WindowsComputer().Info;
        Assert.StartsWith("Windows", info.OsVersion, StringComparison.Ordinal);
        Assert.InRange(info.OsVersion.Length, 10, 80);
        Assert.Matches(@"^\d+\.\d+\.\d+$", info.AgentVersion);
    }

    [Theory]
    [InlineData(0x0, EventKind.ComputerStopping)]
    [InlineData(0x80000000, EventKind.SessionEnding)]
    [InlineData(0x1, EventKind.AgentStopped)]
    public void The_end_of_a_session_has_the_right_reason(long flags, EventKind expected) => OnUiThread(() =>
    {
        var reported = new List<EventKind>();
        var watcher = new SessionWatcher(reported.Add);
        const int endSession = 0x0016;
        SendMessage(watcher.Handle, endSession, 0, (nint)flags); // a cancelled shutdown
        Assert.Empty(reported);
        SendMessage(watcher.Handle, endSession, 1, (nint)flags);
        Assert.Equal([expected], reported);
        watcher.DestroyHandle();
    });

    [Fact]
    public void Knows_programs_and_idle_time() => OnUiThread(() =>
    {
        Assert.InRange(ForegroundWatcher.IdleTime(), TimeSpan.Zero, TimeSpan.FromDays(50));
        using var form = new Form();
        form.Show();
        Assert.Equal(Environment.ProcessPath, ForegroundWatcher.ProgramOf(form.Handle), ignoreCase: true);
        using var watcher = new ForegroundWatcher();
        var notepad = Path.Combine(Environment.SystemDirectory, "notepad.exe");
        Assert.Equal("Notepad", watcher.NameOf(notepad));
        var sample = watcher.Read(programs: false, websites: false);
        Assert.Equal((null, null, null), (sample.Program, sample.ProgramName, sample.Website));
    });

    [Fact]
    public void Takes_a_picture_of_what_is_visible() => OnUiThread(() =>
    {
        var camera = new ScreenCamera();
        using var form = new Form
        {
            BackColor = Color.Red,
            TopMost = true,
            FormBorderStyle = FormBorderStyle.None,
            StartPosition = FormStartPosition.Manual,
            Bounds = new Rectangle(0, 0, 300, 300),
        };
        form.Show();
        // Other programs can keep a window above every topmost one, as the terminal of a CI machine does. Those
        // step aside for a moment.
        const uint root = 2;
        const int minimize = 7, restore = 4;
        var center = new Point(150, 150);
        var aside = new List<nint>();
        for (var i = 0; i < 20; i++)
        {
            Application.DoEvents();
            Thread.Sleep(50);
            var front = GetAncestor(WindowFromPoint(center), root);
            if (front != form.Handle && !aside.Contains(front))
            {
                aside.Add(front);
                _ = ShowWindow(front, minimize);
            }
        }
        var own = Path.GetFileName(Environment.ProcessPath!).ToLowerInvariant();
        Assert.Contains(own, camera.Look(websites: false).Programs);

        var picture = camera.Take();
        Assert.NotNull(picture);
        using (var decoded = new Bitmap(new MemoryStream(picture.Jpeg)))
        {
            Assert.Equal(ImageFormat.Jpeg, decoded.RawFormat);
            Assert.Equal((picture.Width, picture.Height), (decoded.Width, decoded.Height));
            var area = SystemInformation.VirtualScreen;
            var color = decoded.GetPixel(
                (150 - area.X) * decoded.Width / area.Width, (150 - area.Y) * decoded.Height / area.Height);
            var front = ForegroundWatcher.ProgramOf(WindowFromPoint(center));
            Assert.True(color is { R: > 230, G: < 30, B: < 30 }, $"{color}, on top: {front}");
        }

        Assert.Contains(form.Handle, ScreenCamera.VisibleWindows());
        form.WindowState = FormWindowState.Minimized;
        Application.DoEvents();
        Assert.DoesNotContain(form.Handle, ScreenCamera.VisibleWindows());
        aside.ForEach(window => ShowWindow(window, restore));
    });

    [Fact]
    public void Large_screens_still_give_a_picture_that_the_server_accepts()
    {
        using var noise = new Bitmap(7680, 2160, PixelFormat.Format24bppRgb);
        var data = noise.LockBits(new Rectangle(Point.Empty, noise.Size), ImageLockMode.WriteOnly, noise.PixelFormat);
        Marshal.Copy(RandomNumberGenerator.GetBytes(data.Stride * data.Height), 0, data.Scan0, data.Stride * data.Height);
        noise.UnlockBits(data);
        var picture = ScreenCamera.Encode(noise);
        Assert.InRange(picture.Jpeg.Length, 100_000, ScreenCamera.LargestFile);
        Assert.InRange(picture.Width, 500, 3840);
        Assert.Equal(7680.0 / 2160, (double)picture.Width / picture.Height, 0.01);
    }

    /// <summary>Draws every window. CI keeps the pictures, so that a person can look at them.</summary>
    [Fact]
    public void Windows_can_be_drawn() => OnUiThread(() =>
    {
        var link = new Uri("https://app.workpulse.example");
        var now = DateTimeOffset.UtcNow;
        var states = new Dictionary<string, AgentStatus>
        {
            ["status-off"] = new(ConnectionState.NotLinked),
            ["status-connected"] = new(ConnectionState.Connected, Notice, link, now),
            ["status-offline"] = new(
                ConnectionState.Disconnected, Notice, link, now.AddHours(-1), 3, "The server cannot be reached."),
            ["status-recording"] = Status(ActivityState.Recording),
            ["status-break"] = Status(ActivityState.OnBreak),
            ["status-outside-hours"] = Status(ActivityState.OutsideHours),
            ["status-new-notice"] = Status(ActivityState.NoticeNotAccepted),
        };
        using var status = new StatusForm("0.7.0");
        foreach (var (name, state) in states)
        {
            status.Display(state);
            Draw(status, name);
        }

        using var runtime = new AgentRuntime(
            Path.GetTempPath(),
            new DataProtection(),
            new WindowsComputer(),
            _ => throw new InvalidOperationException("No connection is expected."),
            TimeProvider.System,
            NullLogger<AgentRuntime>.Instance);
        var folder = Directory.CreateTempSubdirectory("workpulse-link-").FullName;
        using var form = new LinkForm(runtime, new WaitingLink(folder, new DataProtection()));
        Draw(form, "link-1");
        form.ShowNotice(Notice);
        Draw(form, "link-2");
        // The longest list that the server sends today.
        var longest = Notice with { DataCollected = [.. Enumerable.Repeat(new string('w', 40) + string.Concat(Enumerable.Repeat(" more words", 20)), 8)] };
        form.ShowNotice(longest);
        Draw(form, "link-long");
        status.Display(Status(ActivityState.Recording) with { Notice = longest, Policy = null });
        Draw(status, "status-long");
        using var notice = new NoticeForm(runtime, Notice, Policy);
        Draw(notice, "notice");
    });

    private static AgentStatus Status(ActivityState activity) => new(
        ConnectionState.Connected,
        Notice,
        new Uri("https://app.workpulse.example"),
        DateTimeOffset.UtcNow,
        Policy: Policy with { Accepted = activity != ActivityState.NoticeNotAccepted },
        Activity: activity,
        LastPicture: activity == ActivityState.Recording ? DateTimeOffset.UtcNow.AddMinutes(-1) : null);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool ShowWindow(nint window, int command);

    [DllImport("user32.dll")]
    private static extern nint GetAncestor(nint window, uint flags);

    [DllImport("user32.dll")]
    private static extern nint WindowFromPoint(Point place);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern nint SendMessage(nint window, int message, nint wParam, nint lParam);

    private static void Draw(Form form, string name)
    {
        form.Show();
        Application.DoEvents();
        Assert.InRange(form.Width, 300, 1500);
        Assert.InRange(form.Height, 150, 1200);
        var screen = Screen.FromControl(form).WorkingArea;
        Assert.True(screen.Contains(form.Bounds), $"{name} at {form.Bounds} does not fit on {screen}");
        using var picture = new Bitmap(form.Width, form.Height);
        form.DrawToBitmap(picture, new Rectangle(Point.Empty, form.Size));
        var folder = Environment.GetEnvironmentVariable("SCREENSHOT_DIR")
            ?? Path.Combine(AppContext.BaseDirectory, "screenshots");
        Directory.CreateDirectory(folder);
        picture.Save(Path.Combine(folder, name + ".png"), ImageFormat.Png);
    }

    private static void OnUiThread(Action action)
    {
        Exception? failure = null;
        var thread = new Thread(() =>
        {
            try
            {
                Application.EnableVisualStyles();
                action();
            }
#pragma warning disable CA1031 // Passed on to the test thread.
            catch (Exception exception)
#pragma warning restore CA1031
            {
                failure = exception;
            }
        });
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        thread.Join();
        if (failure is not null)
        {
            throw new InvalidOperationException("The window failed.", failure);
        }
    }
}
