using System.Text;

namespace WorkPulse.Agent.Core.Tests;

public sealed class AgentRuntimeTests : IDisposable
{
    private static readonly TimeSpan Patience = TimeSpan.FromSeconds(1);
    private readonly Bench _bench = new();

    private FakeServer Server => _bench.Server;

    public void Dispose() => _bench.Dispose();

    [Fact]
    public async Task Records_nothing_before_the_computer_is_linked()
    {
        using var runtime = _bench.Run();
        await runtime.SyncAsync(default);
        await runtime.StopAsync(EventKind.AgentStopped, Patience);

        Assert.Equal(ConnectionState.NotLinked, runtime.Status.State);
        Assert.Empty(Directory.GetFiles(_bench.Folder));
        Assert.Empty(Server.Events);
    }

    [Fact]
    public async Task Links_and_reports()
    {
        using var runtime = await _bench.RunLinked();

        Assert.Equal(ConnectionState.Connected, runtime.Status.State);
        Assert.Equal(FakeServer.Notice, runtime.Status.Notice);
        // The computer started before the employee agreed, so that start is not reported.
        Assert.Equal([EventKind.AgentStarted], Server.Kinds);
        Assert.Equal(new AgentHealth(0, 0, null), Server.Heartbeats.Single());
    }

    [Fact]
    public async Task Nothing_readable_is_on_disk()
    {
        using var runtime = await _bench.RunLinked();
        Server.Fail = _ => new ApiUnreachableException("down");
        await runtime.StopAsync(EventKind.AgentStopped, Patience);

        foreach (var file in Directory.GetFiles(_bench.Folder))
        {
            var text = Encoding.UTF8.GetString(File.ReadAllBytes(file));
            Assert.DoesNotContain(Server.Credential, text, StringComparison.Ordinal);
            Assert.DoesNotContain("agent_", text, StringComparison.Ordinal);
            Assert.DoesNotContain("Ravi", text, StringComparison.Ordinal);
        }
    }

    [Fact]
    public async Task Reports_each_start_of_the_computer_once()
    {
        using (var first = await _bench.RunLinked())
        {
            await first.StopAsync(EventKind.ComputerStopping, Patience);
        }
        Server.Events.Clear();

        _bench.Clock.Advance(TimeSpan.FromHours(12));
        _bench.Computer.BootTime = _bench.Clock.GetUtcNow().AddSeconds(-40);
        using (var second = _bench.Run())
        {
            await second.SyncAsync(default);
            await second.StopAsync(EventKind.AgentStopped, Patience);
        }
        Assert.Equal([EventKind.ComputerStarted, EventKind.AgentStarted, EventKind.AgentStopped], Server.Kinds);
        Assert.Equal(_bench.Computer.BootTime, Server.Events[0].OccurredAt);
        Server.Events.Clear();

        // The same boot, seen a few seconds differently.
        _bench.Computer.BootTime += TimeSpan.FromSeconds(3);
        using var third = _bench.Run();
        await third.SyncAsync(default);
        Assert.Equal([EventKind.AgentStarted], Server.Kinds);
    }

    [Fact]
    public async Task Reports_a_crash_with_the_last_time_it_was_alive()
    {
        using var crashed = await _bench.RunLinked();
        _bench.Clock.Advance(TimeSpan.FromMinutes(7));
        await crashed.SyncAsync(default);
        var lastAlive = _bench.Clock.GetUtcNow();
        Server.Events.Clear();

        _bench.Clock.Advance(TimeSpan.FromMinutes(30));
        using var next = _bench.Run();
        await next.SyncAsync(default);
        Assert.Equal([EventKind.AgentInterrupted, EventKind.AgentStarted], Server.Kinds);
        Assert.Equal(lastAlive, Server.Events[0].OccurredAt);
    }

    [Fact]
    public async Task A_sync_after_the_stop_does_not_look_like_a_crash()
    {
        using var runtime = await _bench.RunLinked();
        await runtime.StopAsync(EventKind.AgentStopped, Patience);
        await runtime.SyncAsync(default);
        Server.Events.Clear();

        using var next = _bench.Run();
        await next.SyncAsync(default);
        Assert.Equal([EventKind.AgentStarted], Server.Kinds);
    }

    [Fact]
    public async Task Keeps_events_while_offline_and_sends_them_later()
    {
        using (var offline = await _bench.RunLinked())
        {
            Server.Events.Clear();
            Server.Fail = _ => new ApiUnreachableException("The server cannot be reached.");
            await offline.StopAsync(EventKind.ComputerStopping, Patience);
        }
        using var next = _bench.Run();
        var waits = new List<TimeSpan>();
        for (var i = 0; i < 12; i++)
        {
            waits.Add(await next.SyncAsync(default));
        }
        Assert.Equal(ConnectionState.Disconnected, next.Status.State);
        Assert.Equal(2, next.Status.PendingEvents);
        Assert.InRange(waits[0], TimeSpan.FromSeconds(2.5), TimeSpan.FromSeconds(5));
        Assert.InRange(waits[^1], TimeSpan.FromSeconds(150), TimeSpan.FromSeconds(300));

        Server.Fail = _ => null;
        Assert.Equal(TimeSpan.FromSeconds(60), await next.SyncAsync(default));
        Assert.Equal([EventKind.ComputerStopping, EventKind.AgentStarted], Server.Kinds);
        Assert.Equal((ConnectionState.Connected, 0), (next.Status.State, next.Status.PendingEvents));
    }

    [Fact]
    public async Task One_event_the_server_cannot_accept_does_not_block_the_rest()
    {
        using (var runtime = await _bench.RunLinked())
        {
            Server.Fail = _ => new ApiUnreachableException("down");
            await runtime.StopAsync(EventKind.ComputerStopping, Patience);
        }
        Server.Events.Clear();
        Server.Fail = events => events?.Any(item => item.Kind == EventKind.ComputerStopping) == true
            ? new ApiRefusedException(422, "validation_error", "no")
            : null;
        using var next = _bench.Run();
        await next.SyncAsync(default);

        Assert.Equal([EventKind.AgentStarted], Server.Kinds);
        Assert.Equal(new AgentHealth(0, 1, "event_refused"), Server.Heartbeats[^1]);
        await next.SyncAsync(default);
        Assert.Equal(new AgentHealth(0, 1, null), Server.Heartbeats[^1]);
    }

    [Fact]
    public async Task Revocation_removes_everything_from_the_computer()
    {
        using var runtime = await _bench.RunLinked();
        Server.Fail = _ => new ApiRefusedException(401, "device_revoked", "no");
        await runtime.SyncAsync(default);

        Assert.Equal(ConnectionState.NotLinked, runtime.Status.State);
        Assert.NotNull(runtime.Status.Problem);
        Assert.Empty(Directory.GetFiles(_bench.Folder));
        Server.Events.Clear();
        Server.Fail = _ => null;
        await runtime.SyncAsync(default);
        await runtime.StopAsync(EventKind.AgentStopped, Patience);
        Assert.Empty(Server.Events);
    }

    [Theory]
    [InlineData(401, "invalid_device_credential", ConnectionState.Rejected)]
    [InlineData(403, "organization_suspended", ConnectionState.Disconnected)]
    public async Task Other_refusals_keep_the_link_and_are_shown(int status, string code, ConnectionState expected)
    {
        using var runtime = await _bench.RunLinked();
        Server.Fail = _ => new ApiRefusedException(status, code, "Shown to the employee.");
        Assert.Equal(TimeSpan.FromMinutes(5), await runtime.SyncAsync(default));
        Assert.Equal((expected, "Shown to the employee."), (runtime.Status.State, runtime.Status.Problem));

        Server.Fail = _ => null;
        await runtime.SyncAsync(default);
        Assert.Equal((ConnectionState.Connected, null), (runtime.Status.State, runtime.Status.Problem));
    }

    [Fact]
    public async Task Uses_and_keeps_a_renewed_credential()
    {
        using (var runtime = await _bench.RunLinked())
        {
            Server.AskForRotation = true;
            await runtime.SyncAsync(default);
            // The fake server checks the credential of every call.
            await runtime.SyncAsync(default);
            await runtime.StopAsync(EventKind.AgentStopped, Patience);
        }
        Assert.Equal("credential-2", Server.Credential);
        using var next = _bench.Run();
        await next.SyncAsync(default);
        Assert.Equal(ConnectionState.Connected, next.Status.State);
    }

    [Fact]
    public async Task Says_so_when_the_saved_link_belongs_to_another_user()
    {
        using (await _bench.RunLinked())
        {
        }
        _bench.Protector = new MemoryProtector();
        using var other = _bench.Run();
        Assert.Equal(ConnectionState.NotLinked, other.Status.State);
        Assert.NotNull(other.Status.Problem);
        await other.LinkAsync(Bench.Link, FakeServer.Notice, default);
        await other.SyncAsync(default);
        Assert.Equal(ConnectionState.Connected, other.Status.State);
    }

    [Fact]
    public async Task Linking_wakes_the_loop_and_cancelling_ends_it()
    {
        using var runtime = _bench.Run();
        using var cancel = new CancellationTokenSource();
        var connected = new TaskCompletionSource();
        runtime.StatusChanged += (_, _) =>
        {
            if (runtime.Status.State == ConnectionState.Connected)
            {
                connected.TrySetResult();
            }
        };
        var loop = Task.Run(() => runtime.RunAsync(cancel.Token));
        await runtime.LinkAsync(Bench.Link, FakeServer.Notice, default);
        await connected.Task.WaitAsync(TimeSpan.FromSeconds(10));
        await cancel.CancelAsync();
        await loop.WaitAsync(TimeSpan.FromSeconds(10));
    }
}
