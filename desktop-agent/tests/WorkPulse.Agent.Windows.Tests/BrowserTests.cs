using System.Diagnostics;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Automation;

// All tests share one screen, and some look at everything on it.
[assembly: CollectionBehavior(DisableTestParallelization = true)]

namespace WorkPulse.Agent.Windows.Tests;

/// <summary>Reads the address bar of the real browsers. The page comes from this test, not the internet.</summary>
public sealed class BrowserTests : IDisposable
{
    private const string PageTitle = "Page of the shop";
    private const int Minimize = 6;

    private readonly TcpListener _listener = new(IPAddress.Loopback, 0);
    private readonly string _profile = Directory.CreateTempSubdirectory("workpulse-browser-").FullName;

    public BrowserTests()
    {
        _listener.Start();
        _ = ServeAsync();
    }

    public static TheoryData<string, string> Browsers => new()
    {
        { @"Microsoft\Edge\Application\msedge.exe", "--inprivate" },
        { @"Google\Chrome\Application\chrome.exe", "--incognito" },
    };

    public void Dispose()
    {
        _listener.Stop();
        try
        {
            Directory.Delete(_profile, recursive: true);
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            // The browser can take a moment to let go of its files. The folder is a temporary one.
        }
    }

    [Theory]
    [MemberData(nameof(Browsers))]
    public void Reads_the_domain_in_an_ordinary_window(string program, string _)
    {
        using var browser = Open(program);
        var window = WaitForPage(browser);
        var address = new BrowserAddress();
        Assert.True(
            Eventually(() => address.DomainIn(window, Path.GetFileName(program)) == "shop.example"),
            Describe(window));
        Assert.Null(address.DomainIn(window, "winword.exe"));
        Assert.True(
            Eventually(() => new ScreenCamera().Look(websites: true) is { PrivateWindow: false } seen
                && seen.Websites.Contains("shop.example")),
            new ScreenCamera().Look(websites: true).ToString());
        browser.Kill(entireProcessTree: true);
    }

    [Theory]
    [MemberData(nameof(Browsers))]
    public void Reads_nothing_in_a_private_window(string program, string privateOption)
    {
        using var browser = Open(program, privateOption);
        var window = WaitForPage(browser);
        var element = AutomationElement.FromHandle(window);
        // The address bar is there and has the expected name, so only the check for privacy hides it.
        Assert.True(Eventually(() => AddressBar(element) is not null), Describe(window));
        Assert.Null(BrowserAddress.FindAddressBar(element));
        Assert.Null(new BrowserAddress().DomainIn(window, Path.GetFileName(program)));
        // Also when it is not in front, but only while it is not minimized.
        using (var form = new Form { TopMost = true, WindowState = FormWindowState.Maximized })
        {
            form.Show();
            Assert.True(new ScreenCamera().Look(websites: false).PrivateWindow);
        }
        ShowWindow(window, Minimize);
        Assert.True(Eventually(() => !new ScreenCamera().Look(websites: false).PrivateWindow), DescribeScreens());
        browser.Kill(entireProcessTree: true);
    }

    [Theory]
    [InlineData("-new-window", false)]
    [InlineData("-private-window", true)]
    public void Tells_private_windows_of_Firefox_apart(string option, bool isPrivate)
    {
        var port = ((IPEndPoint)_listener.LocalEndpoint).Port;
        // Without these, a new profile opens pages of its own.
        File.WriteAllLines(Path.Combine(_profile, "user.js"), [
            "user_pref('browser.aboutwelcome.enabled', false);",
            "user_pref('browser.shell.checkDefaultBrowser', false);",
            "user_pref('datareporting.policy.dataSubmissionEnabled', false);",
            "user_pref('startup.homepage_welcome_url', '');",
            "user_pref('termsofuse.bypassNotification', true);",
        ]);
        using var launcher = Start(
            @"Mozilla Firefox\firefox.exe", "-no-remote", "-profile", _profile, option, $"http://127.0.0.1:{port}/");
        // Firefox starts itself again, so its window belongs to another process than the one from here.
        nint window = 0;
        Assert.True(
            Eventually(() => (window = ScreenCamera.VisibleWindows().Find(
                item => ForegroundWatcher.ProgramOf(item)?.EndsWith(@"\firefox.exe", StringComparison.Ordinal) == true
                    && TitleOf(item).Contains(PageTitle, StringComparison.Ordinal))) != 0),
            DescribeScreens());
        var title = TitleOf(window);
        var expected = isPrivate ? PageKind.PrivateOrUnknown : PageKind.Ordinary;
        Assert.True(new BrowserAddress().Inspect(window, "firefox.exe").Kind == expected, title);
        _ = GetWindowThreadProcessId(window, out var process);
        using var browser = Process.GetProcessById((int)process);
        browser.Kill(entireProcessTree: true);
        browser.WaitForExit(10_000);
    }

    [Theory]
    [InlineData("Mozilla Firefox", true)]
    [InlineData("Bank \u2014 Mozilla Firefox", true)]
    [InlineData("Bank \u2014 Mozilla Firefox Private Browsing", false)]
    [InlineData("Banque \u2014 Navigation priv\u00e9e de Mozilla Firefox", false)]
    [InlineData("Bank \u2014 Tor Browser", false)]
    public void Knows_the_titles_of_Firefox(string title, bool ordinary) =>
        Assert.Equal(ordinary, BrowserAddress.IsOrdinaryFirefox(title));

    private static string TitleOf(nint window)
    {
        try
        {
            return AutomationElement.FromHandle(window).Current.Name;
        }
        catch (ElementNotAvailableException)
        {
            return "";
        }
    }

    private static string DescribeScreens() => string.Join(
        " | ",
        ScreenCamera.VisibleWindows().Select(
            window => $"{Path.GetFileName(ForegroundWatcher.ProgramOf(window))}: {TitleOf(window)}"));

    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(nint window, out uint process);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool ShowWindow(nint window, int command);

    private static AutomationElement? AddressBar(AutomationElement window) => window.FindFirst(
        TreeScope.Descendants, new PropertyCondition(AutomationElement.NameProperty, "Address and search bar"));

    private static string Describe(nint window) => string.Join(
        " | ",
        AutomationElement.FromHandle(window)
            .FindAll(TreeScope.Subtree, Condition.TrueCondition)
            .Cast<AutomationElement>()
            .Take(80)
            .Select(item => $"{item.Current.ControlType.ProgrammaticName}: {item.Current.Name}"));

    private static bool Eventually(Func<bool> condition)
    {
        for (var clock = Stopwatch.StartNew(); clock.Elapsed < TimeSpan.FromSeconds(30);)
        {
            if (condition())
            {
                return true;
            }
            Thread.Sleep(250);
        }
        return false;
    }

    private static nint WaitForPage(Process browser)
    {
        Assert.True(
            Eventually(() =>
            {
                browser.Refresh();
                return browser.MainWindowTitle.Contains(PageTitle, StringComparison.Ordinal);
            }),
            $"The page did not open. Exited: {browser.HasExited}");
        return browser.MainWindowHandle;
    }

    private Process Open(string program, params string[] options)
    {
        var port = ((IPEndPoint)_listener.LocalEndpoint).Port;
        return Start(program, [
            .. options,
            $"--user-data-dir={_profile}",
            "--no-first-run",
            "--no-default-browser-check",
            "--lang=en-US",
            "--host-resolver-rules=MAP shop.example 127.0.0.1",
            $"http://shop.example:{port}/cart?user=ravi",
        ]);
    }

    private static Process Start(string program, params string[] options)
    {
        var path = new[] { Environment.SpecialFolder.ProgramFiles, Environment.SpecialFolder.ProgramFilesX86 }
            .Select(folder => Path.Combine(Environment.GetFolderPath(folder), program))
            .FirstOrDefault(File.Exists);
        Assert.True(path is not null, $"This test needs {program}.");
        return Process.Start(path!, options);
    }

    private async Task ServeAsync()
    {
        while (true)
        {
            try
            {
                // Browsers open spare connections that stay silent, so one must not hold up the next.
                _ = AnswerAsync(await _listener.AcceptTcpClientAsync());
            }
            catch (Exception exception) when (exception is SocketException or ObjectDisposedException)
            {
                return;
            }
        }
    }

    private static async Task AnswerAsync(TcpClient connection)
    {
        var body = $"<!doctype html><title>{PageTitle}</title><p>Shop</p>";
        var answer = Encoding.ASCII.GetBytes(
            $"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: {body.Length}\r\nConnection: close\r\n\r\n{body}");
        using var client = connection;
        try
        {
            var stream = client.GetStream();
            if (await stream.ReadAsync(new byte[8192]) > 0)
            {
                await stream.WriteAsync(answer);
            }
        }
        catch (IOException)
        {
            // The browser closed a connection that it opened in advance.
        }
    }
}
