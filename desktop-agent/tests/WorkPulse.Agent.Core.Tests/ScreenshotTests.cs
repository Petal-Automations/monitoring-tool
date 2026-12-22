using System.Text;
using Microsoft.Extensions.Time.Testing;

namespace WorkPulse.Agent.Core.Tests;

public sealed class ScreenshotTests : IDisposable
{
    private readonly Bench _bench = new();

    private FakeServer Server => _bench.Server;

    private FakeScreen Screen => _bench.Screen;

    private string Folder => Path.Combine(_bench.Folder, "pictures");

    public void Dispose() => _bench.Dispose();

    [Fact]
    public async Task Takes_a_picture_at_each_interval_tells_the_employee_and_uploads_it()
    {
        using var runtime = await RunWith(Policies.WithPictures);
        var told = 0;
        runtime.PictureTaken += (_, _) => told++;
        _bench.Desk.Now = new ActivitySample(TimeSpan.Zero, false, "excel.exe", "Microsoft Excel");
        _bench.Work(runtime, 1.9);
        Assert.Equal(0, Screen.Taken);
        _bench.Work(runtime, 8.2);
        Assert.InRange(Screen.Taken, 4, 5);
        Assert.Equal(Screen.Taken, told);
        Assert.NotNull(runtime.Status.LastPicture);

        // On disk there is nothing that can be read.
        Assert.Equal(Screen.Taken, Directory.GetFiles(Folder).Length);
        Assert.All(Directory.GetFiles(Folder), file => Assert.DoesNotContain(
            "picture", Encoding.ASCII.GetString(File.ReadAllBytes(file)), StringComparison.Ordinal));

        await runtime.SyncAsync(default);
        Assert.Equal(Screen.Taken, Server.Storage.Count);
        Assert.Equal("picture 1 of a screen", Encoding.ASCII.GetString(Server.Storage[Server.Pictures[0].Id]));
        Assert.All(Server.Pictures, picture => Assert.Equal("Microsoft Excel", picture.Program));
        Assert.Empty(Directory.GetFiles(Folder));
        Assert.Equal(0, runtime.Status.PendingEvents);
    }

    [Fact]
    public async Task Takes_none_without_the_policy_the_notice_or_working_hours()
    {
        using var runtime = await RunWith(Policies.Everything);
        _bench.Work(runtime, 10);
        await Change(runtime, Policies.WithPictures with { Accepted = false });
        _bench.Work(runtime, 10);
        await Change(runtime, Policies.WithPictures);
        _bench.Clock.SetUtcNow(Bench.Morning.AddHours(9));
        _bench.Work(runtime, 10);
        Assert.Equal((0, 0), (Screen.Looks, Screen.Taken));
    }

    [Fact]
    public async Task Takes_none_during_a_break_or_when_nobody_is_there()
    {
        using var runtime = await RunWith(Policies.WithPictures);
        _bench.Work(runtime, 1);
        Assert.True(runtime.SetBreak(true));
        _bench.Work(runtime, 10);
        Assert.True(runtime.SetBreak(false));
        _bench.Work(runtime, 1.9); // a whole interval starts after the break
        _bench.Desk.Now = new ActivitySample(TimeSpan.Zero, Locked: true);
        _bench.Work(runtime, 10);
        _bench.Desk.Now = new ActivitySample(TimeSpan.FromMinutes(5));
        _bench.Work(runtime, 10);
        Assert.Equal((0, 0), (Screen.Looks, Screen.Taken));
        _bench.Desk.Now = new ActivitySample(TimeSpan.Zero);
        _bench.Work(runtime, 0.1);
        Assert.Equal(1, Screen.Taken);
    }

    public static TheoryData<string, ScreenContent> Forbidden => new()
    {
        { "program", new(["excel.exe", "KeePass.exe"], []) },
        { "website", new(["msedge.exe"], ["news.example", "www.bank.example"]) },
        { "private window", FakeScreen.Work with { PrivateWindow = true } },
        { "unknown program", FakeScreen.Work with { UnknownProgram = true } },
        { "unknown website", FakeScreen.Work with { UnknownWebsite = true } },
    };

    [Theory]
    [MemberData(nameof(Forbidden))]
    public async Task Takes_none_while_something_forbidden_is_visible(string _, ScreenContent content)
    {
        using var runtime = await RunWith(Policies.WithPictures);
        Screen.Content = content;
        _bench.Work(runtime, 10);
        Assert.Equal(0, Screen.Taken);

        // It opens in the moment of the picture.
        Screen.Content = FakeScreen.Work;
        Screen.WhileTaking = () => Screen.Content = content;
        _bench.Work(runtime, 10);
        Assert.Equal(1, Screen.Taken);
        Assert.Equal(0, Waiting());
        Assert.Null(runtime.Status.LastPicture);
    }

    [Fact]
    public async Task Unknown_windows_matter_only_when_something_is_excluded()
    {
        using var runtime = await RunWith(
            Policies.WithPictures with { ExcludedApplications = [], ExcludedWebsites = [] });
        Screen.Content = FakeScreen.Work with { UnknownProgram = true, UnknownWebsite = true };
        _bench.Work(runtime, 3);
        Assert.Equal(1, Screen.Taken);
    }

    [Fact]
    public async Task A_break_that_starts_during_the_picture_wins()
    {
        using var runtime = await RunWith(Policies.WithPictures);
        Screen.WhileTaking = () => runtime.SetBreak(true);
        _bench.Work(runtime, 5);
        Assert.Equal((1, 0), (Screen.Taken, Waiting()));
    }

    [Fact]
    public async Task Keeps_pictures_through_an_outage_and_a_restart_and_sends_each_once()
    {
        using (var first = await RunWith(Policies.WithPictures))
        {
            Server.Fail = _ => new ApiUnreachableException("down");
            _bench.Work(first, 6.5);
            await first.SyncAsync(default);
            Assert.Equal(ConnectionState.Disconnected, first.Status.State);
            await first.StopAsync(EventKind.ComputerStopping, TimeSpan.FromSeconds(1));
        }
        Assert.Equal(3, Waiting());
        // A crash left half of a file, and one picture is damaged.
        await File.WriteAllTextAsync(Path.Combine(Folder, "1-x.picture.new"), "half");
        var damaged = Directory.GetFiles(Folder, "*.picture").Order().First();
        var bytes = await File.ReadAllBytesAsync(damaged);
        bytes[^1] ^= 1;
        await File.WriteAllBytesAsync(damaged, bytes);

        Server.Fail = _ => null;
        Server.StorageProblem = new ApiUnreachableException("storage down");
        using var second = _bench.Run();
        await second.SyncAsync(default);
        // The storage alone is down. The computer is connected, and the next heartbeat tells of it.
        Assert.Equal(ConnectionState.Connected, second.Status.State);
        Assert.Equal(2, Waiting());
        await second.SyncAsync(default);
        Assert.Equal("screenshots_not_sent", Server.Heartbeats[^1].LastError);
        Assert.Equal((2, 1), (Server.Heartbeats[^1].PendingEvents, Server.Heartbeats[^1].LostEvents));

        Server.StorageProblem = null;
        await second.SyncAsync(default);
        Assert.Equal((0, 2), (Waiting(), Server.Storage.Count));
    }

    [Fact]
    public async Task Sends_many_waiting_pictures_in_parts_that_the_server_allows()
    {
        using var runtime = await RunWith(Policies.WithPictures);
        Server.Fail = _ => new ApiUnreachableException("down");
        _bench.Work(runtime, 51);
        Assert.Equal(25, Waiting());
        Server.Fail = _ => null;
        Assert.Equal(TimeSpan.FromSeconds(30), await runtime.SyncAsync(default));
        Assert.Equal(5, Waiting());
        Assert.Equal(TimeSpan.FromSeconds(60), await runtime.SyncAsync(default));
        Assert.Equal(0, Waiting());
    }

    [Fact]
    public async Task Deletes_what_the_server_does_not_want()
    {
        using var runtime = await RunWith(Policies.WithPictures);
        _bench.Work(runtime, 5);
        Server.Decision = PictureStatus.Discard;
        await runtime.SyncAsync(default);
        Assert.Equal((0, 0), (Waiting(), Server.Storage.Count));
    }

    [Fact]
    public async Task Pictures_expire_and_disappear_without_a_connection_too()
    {
        using var runtime = await RunWith(Policies.WithPictures);
        Server.Fail = _ => new ApiUnreachableException("down");
        _bench.Work(runtime, 5);
        _bench.Clock.Advance(TimeSpan.FromDays(6.9));
        await runtime.SyncAsync(default);
        Assert.Equal(2, Waiting());
        _bench.Clock.Advance(TimeSpan.FromDays(0.2));
        await runtime.SyncAsync(default);
        Assert.Equal(0, Waiting());
    }

    [Fact]
    public async Task Revocation_deletes_waiting_pictures()
    {
        using var runtime = await RunWith(Policies.WithPictures);
        _bench.Work(runtime, 5);
        Server.Fail = _ => new ApiRefusedException(401, "device_revoked", "no");
        await runtime.SyncAsync(default);
        Assert.False(Directory.Exists(Folder));
        Assert.Equal(ConnectionState.NotLinked, runtime.Status.State);
    }

    [Fact]
    public async Task Reports_when_the_computer_refuses_a_picture()
    {
        using var runtime = await RunWith(Policies.WithPictures);
        Screen.Refuses = true;
        _bench.Work(runtime, 3);
        await runtime.SyncAsync(default);
        Assert.Equal("screenshot_failed", Server.Heartbeats[^1].LastError);

        Screen.Refuses = false;
        _bench.Computer.Free = PictureStore.KeepFree - 1;
        _bench.Work(runtime, 3);
        await runtime.SyncAsync(default);
        Assert.Equal((0, "disk_full"), (Screen.Taken, Server.Heartbeats[^1].LastError));
    }

    [Fact]
    public void A_full_store_drops_the_oldest()
    {
        var clock = new FakeTimeProvider(Bench.Morning);
        var store = new PictureStore(_bench.Folder, new byte[32]);
        var dropped = 0;
        for (var i = 0; i < PictureStore.Capacity + 2; i++)
        {
            clock.Advance(TimeSpan.FromMinutes(1));
            dropped += store.Add(new PictureInfo(Guid.NewGuid(), clock.GetUtcNow(), null, 1, i + 1), [1, 2, 3]);
        }
        Assert.Equal((2, PictureStore.Capacity), (dropped, store.Count));
        var again = new PictureStore(_bench.Folder, new byte[32]);
        Assert.Equal(3, again.Read(again.Peek(1)[0])!.Value.Info.Height);
        Assert.Null(new PictureStore(_bench.Folder, [.. new byte[31], 1]).Read(again.Peek(1)[0]));
    }

    private int Waiting() => Directory.Exists(Folder) ? Directory.GetFiles(Folder, "*.picture").Length : 0;

    private async Task<AgentRuntime> RunWith(DevicePolicy policy)
    {
        Server.Policy = policy;
        return await _bench.RunLinked();
    }

    private async Task Change(AgentRuntime runtime, DevicePolicy policy)
    {
        Server.Policy = policy;
        Server.PolicyVersion += "+";
        await runtime.SyncAsync(default);
    }
}
