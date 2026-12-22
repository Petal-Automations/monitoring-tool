namespace WorkPulse.Agent.Core.Tests;

public sealed class CurrentStateTests : IDisposable
{
    private static readonly ActivitySample Mail =
        new(TimeSpan.Zero, false, "msedge.exe", "Microsoft Edge", "mail.example");

    private readonly Bench _bench = new();

    private FakeServer Server => _bench.Server;

    public void Dispose() => _bench.Dispose();

    [Fact]
    public async Task Tells_what_is_recorded_now_and_since_when()
    {
        using var runtime = await RunWith(Policies.Everything);
        var start = _bench.Clock.GetUtcNow();
        _bench.Desk.Now = Mail;
        _bench.Work(runtime, 12);
        var state = await StateOf(runtime);
        Assert.Equal((ActivityKind.Active, "Microsoft Edge", "mail.example"), (state!.Activity, state.Program, state.Website));
        // Longer than one span, which is cut after five minutes.
        Assert.Equal(start, state.Since, TimeSpan.FromSeconds(10));

        _bench.Desk.Now = Mail with { Locked = true };
        _bench.Work(runtime, 1);
        state = await StateOf(runtime);
        Assert.Equal((ActivityKind.Idle, null, null), (state!.Activity, state.Program, state.Website));

        runtime.SetBreak(true);
        Assert.Equal(ActivityKind.Break, (await StateOf(runtime))!.Activity);
    }

    [Fact]
    public async Task Says_nothing_when_nothing_is_recorded()
    {
        using var runtime = await RunWith(Policies.Everything with { Accepted = false });
        _bench.Desk.Now = Mail;
        _bench.Work(runtime, 1);
        Assert.Null(await StateOf(runtime));
    }

    [Fact]
    public async Task Leaves_out_what_is_excluded_and_what_nobody_has_seen_lately()
    {
        using var runtime = await RunWith(Policies.Everything);
        _bench.Desk.Now = Mail with { Website = "www.bank.example" };
        _bench.Work(runtime, 1);
        Assert.Null((await StateOf(runtime))!.Website);
        _bench.Clock.Advance(TimeSpan.FromMinutes(20)); // the computer slept
        Assert.Null(await StateOf(runtime));
    }

    [Fact]
    public async Task Tells_the_server_right_away_when_the_activity_changes()
    {
        using var runtime = await RunWith(Policies.Everything);
        _bench.Desk.Now = Mail;
        _bench.Work(runtime, 1);
        await runtime.SyncAsync(default);
        using var cancel = new CancellationTokenSource();
        var running = runtime.RunAsync(cancel.Token);
        await Until(() => Server.States.Count > 1 && Server.States[^1]?.Activity == ActivityKind.Active);

        // The clock stands still, so only the change itself can cause a heartbeat.
        _bench.Desk.Now = Mail with { Locked = true };
        runtime.Observe(_bench.Desk, _bench.Screen);
        await Until(() => Server.States[^1]?.Activity == ActivityKind.Idle);
        runtime.SetBreak(true);
        await Until(() => Server.States[^1]?.Activity == ActivityKind.Break);
        var count = Server.States.Count;
        runtime.SetBreak(false);
        _bench.Desk.Now = Mail;
        runtime.Observe(_bench.Desk, _bench.Screen);
        await Until(() => Server.States[^1]?.Activity == ActivityKind.Active);
        // The moment between the break and the first look is not reported as "nothing is recorded".
        Assert.DoesNotContain(null, Server.States.Skip(count));

        await cancel.CancelAsync();
        await running;
    }

    [Fact]
    public async Task Still_reports_the_break_until_the_first_look_after_it()
    {
        using var runtime = await RunWith(Policies.Everything);
        _bench.Desk.Now = Mail;
        _bench.Work(runtime, 1);
        runtime.SetBreak(true);
        runtime.SetBreak(false);
        Assert.Equal(ActivityKind.Break, (await StateOf(runtime))!.Activity);
        runtime.Observe(_bench.Desk, _bench.Screen);
        Assert.Equal(ActivityKind.Active, (await StateOf(runtime))!.Activity);

        runtime.SetBreak(true);
        runtime.SetBreak(false);
        _bench.Clock.Advance(TimeSpan.FromMinutes(1)); // nobody looked, for example because the computer slept
        Assert.Null(await StateOf(runtime));
    }

    [Fact]
    public async Task Does_not_shorten_the_pause_while_there_is_no_connection()
    {
        using var runtime = await RunWith(Policies.Everything);
        _bench.Desk.Now = Mail;
        _bench.Work(runtime, 1);
        var attempts = 0;
        Server.Fail = _ =>
        {
            Interlocked.Increment(ref attempts);
            return new ApiUnreachableException("down");
        };
        using var cancel = new CancellationTokenSource();
        var running = runtime.RunAsync(cancel.Token);
        // The activity before the start asked for one more attempt right after the first. A slow computer
        // makes it later, so waiting for a fixed time is not enough.
        await Until(() => Volatile.Read(ref attempts) == 2);
        runtime.SetBreak(true);
        await Task.Delay(200);
        Assert.Equal(2, Volatile.Read(ref attempts));
        await cancel.CancelAsync();
        await running;
    }

    [Fact]
    public async Task Stays_connected_when_the_server_refuses_the_state()
    {
        using var runtime = await RunWith(Policies.Everything);
        _bench.Desk.Now = Mail;
        _bench.Work(runtime, 1);
        Server.RefuseStates = true;
        Assert.Null(await StateOf(runtime));
        Assert.Equal(ConnectionState.Connected, runtime.Status.State);
        Assert.Equal("event_refused", Server.Heartbeats[^1].LastError);
    }

    private async Task<CurrentState?> StateOf(AgentRuntime runtime)
    {
        await runtime.SyncAsync(default);
        return Server.States[^1];
    }

    private static async Task Until(Func<bool> condition)
    {
        for (var i = 0; i < 500 && !condition(); i++)
        {
            await Task.Delay(10);
        }
        Assert.True(condition());
    }

    private async Task<AgentRuntime> RunWith(DevicePolicy policy)
    {
        Server.Policy = policy;
        return await _bench.RunLinked();
    }
}
