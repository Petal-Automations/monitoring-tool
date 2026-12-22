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
        1,
        [
            "When this computer starts and shuts down, and when you sign out of Windows",
            "When the WorkPulse agent starts, stops and is connected",
            "The computer's name, its Windows version and the agent's version",
        ]);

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
        };
        using var status = new StatusForm("0.4.0");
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
        using var form = new LinkForm(runtime);
        Draw(form, "link-1");
        form.ShowNotice(Notice);
        Draw(form, "link-2");
    });

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern nint SendMessage(nint window, int message, nint wParam, nint lParam);

    private static void Draw(Form form, string name)
    {
        form.Show();
        Application.DoEvents();
        Assert.InRange(form.Width, 300, 1500);
        Assert.InRange(form.Height, 150, 1200);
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
