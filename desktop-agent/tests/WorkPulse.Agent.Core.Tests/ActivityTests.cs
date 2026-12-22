namespace WorkPulse.Agent.Core.Tests;

public sealed class ActivityTests : IDisposable
{
    private static readonly ActivitySample Excel = new(TimeSpan.Zero, false, "excel.exe", "Microsoft Excel");
    private static readonly ActivitySample Mail =
        new(TimeSpan.Zero, false, "msedge.exe", "Microsoft Edge", "mail.example");

    private readonly Bench _bench = new();

    private FakeServer Server => _bench.Server;

    public void Dispose() => _bench.Dispose();

    [Fact]
    public async Task A_day_with_idle_time_a_break_and_a_lost_connection()
    {
        using var runtime = await RunWith(Policies.Everything);
        _bench.Desk.Now = Excel;
        _bench.Work(runtime, 60);
        _bench.Desk.Now = Excel with { IdleFor = TimeSpan.FromMinutes(5) };
        _bench.Work(runtime, 20);
        Server.Fail = _ => new ApiUnreachableException("down");
        await runtime.SyncAsync(default);
        _bench.Desk.Now = Mail;
        _bench.Work(runtime, 60);

        Assert.True(runtime.SetBreak(true));
        Assert.Equal(ActivityState.OnBreak, runtime.Status.Activity);
        _bench.Clock.Advance(TimeSpan.FromMinutes(45)); // the computer sleeps during lunch
        Assert.True(runtime.SetBreak(false));
        _bench.Work(runtime, 30);
        Server.Fail = _ => null;
        await runtime.StopAsync(EventKind.ComputerStopping, TimeSpan.FromSeconds(5));

        AssertMinutes(active: 60 + 60 + 30, idle: 20, onBreak: 45);
        Assert.Equal(60, Minutes("Microsoft Excel"), 0.2);
        Assert.Equal(90, Minutes("mail.example"), 0.2);
        Assert.All(Server.Activity, span => Assert.InRange(
            span.EndedAt - span.StartedAt, TimeSpan.FromTicks(1), ActivityTracker.LongestSpan));
        var ordered = Server.Activity.OrderBy(span => span.StartedAt).ToList();
        Assert.All(ordered.Zip(ordered.Skip(1)), pair => Assert.True(pair.First.EndedAt <= pair.Second.StartedAt));
    }

    [Fact]
    public async Task Records_nothing_that_the_policy_does_not_allow()
    {
        using var runtime = await RunWith(Policies.Everything with { RecordActivity = false });
        _bench.Work(runtime, 10);
        Assert.Equal(0, _bench.Desk.Looks);
        Assert.False(runtime.SetBreak(true));

        await Change(runtime, Policies.Everything with { RecordWebsites = false });
        _bench.Desk.Now = Mail;
        _bench.Work(runtime, 10);
        Assert.Equal((true, false), _bench.Desk.Asked);
        await runtime.StopAsync(EventKind.AgentStopped, TimeSpan.FromSeconds(5));
        Assert.All(Server.Usage, span => Assert.Equal(UsageKind.Application, span.Kind));
        Assert.Equal(10, Minutes(ActivityKind.Active), 0.2);
    }

    [Fact]
    public async Task Leaves_out_what_is_excluded()
    {
        using var runtime = await RunWith(Policies.Everything);
        _bench.Desk.Now = Excel with { Program = "KeePass.exe", ProgramName = "KeePass" };
        _bench.Work(runtime, 5);
        _bench.Desk.Now = Mail with { Website = "www.bank.example" };
        _bench.Work(runtime, 5);
        _bench.Desk.Now = Mail with { Website = "notbank.example" };
        _bench.Work(runtime, 5);
        await runtime.StopAsync(EventKind.AgentStopped, TimeSpan.FromSeconds(5));
        Assert.Equal(["Microsoft Edge", "notbank.example"], Server.Usage.Select(s => s.Name).Distinct().Order());
        Assert.Equal(15, Minutes(ActivityKind.Active), 0.2);
    }

    [Fact]
    public async Task Stops_exactly_at_the_end_of_the_working_hours()
    {
        using var runtime = await RunWith(Policies.Everything);
        _bench.Clock.SetUtcNow(Bench.Morning.AddHours(9).AddMinutes(-3).AddSeconds(2));
        _bench.Desk.Now = Excel;
        _bench.Work(runtime, 30);
        Assert.Equal(ActivityState.OutsideHours, runtime.Status.Activity);
        var looks = _bench.Desk.Looks;
        _bench.Work(runtime, 30);
        Assert.Equal(looks, _bench.Desk.Looks);
        Assert.False(runtime.SetBreak(true));
        await runtime.SyncAsync(default);
        Assert.Equal(Bench.Morning.AddHours(9), Server.Activity.Max(span => span.EndedAt));
        Assert.Equal(3, Minutes(ActivityKind.Active), 0.2);
    }

    [Fact]
    public async Task A_break_that_nobody_ends_stops_with_the_working_hours()
    {
        using var runtime = await RunWith(Policies.Everything);
        _bench.Clock.SetUtcNow(Bench.Morning.AddHours(8));
        Assert.True(runtime.SetBreak(true));
        _bench.Work(runtime, 180);
        await runtime.SyncAsync(default);
        Assert.Equal(60, Minutes(ActivityKind.Break), 0.2);

        var tomorrow = Policies.Everything.Windows[0].Start.AddDays(1);
        _bench.Clock.SetUtcNow(tomorrow);
        await Change(runtime, Policies.Everything with { Windows = [new(tomorrow, tomorrow.AddHours(9))] });
        _bench.Work(runtime, 1);
        Assert.Equal(ActivityState.Recording, runtime.Status.Activity);
    }

    [Fact]
    public async Task Waits_until_a_changed_notice_is_accepted()
    {
        using var runtime = await RunWith(Policies.Everything);
        _bench.Work(runtime, 5);
        var stricter = Policies.Everything with { NoticeVersion = "v3", Accepted = false };
        await Change(runtime, stricter);
        Assert.Equal(ActivityState.NoticeNotAccepted, runtime.Status.Activity);
        var looks = _bench.Desk.Looks;
        _bench.Work(runtime, 10);
        Assert.Equal(looks, _bench.Desk.Looks);

        // What the employee saw is no longer the current notice, so it cannot be accepted.
        Server.Policy = stricter with { NoticeVersion = "v4" };
        await Assert.ThrowsAsync<ApiRefusedException>(() => runtime.AcceptNoticeAsync(stricter, default));
        await runtime.SyncAsync(default);
        await runtime.AcceptNoticeAsync(runtime.Status.Policy!, default);
        Assert.Equal(ActivityState.Recording, runtime.Status.Activity);
        _bench.Work(runtime, 5);
        await runtime.StopAsync(EventKind.AgentStopped, TimeSpan.FromSeconds(5));
        Assert.Equal(10, Minutes(ActivityKind.Active), 0.2);
    }

    [Fact]
    public async Task Sleep_a_lock_and_a_changed_clock_are_not_active_time()
    {
        using var runtime = await RunWith(Policies.Everything);
        _bench.Work(runtime, 2);
        _bench.Clock.Advance(TimeSpan.FromHours(1)); // asleep
        _bench.Work(runtime, 2);
        _bench.Desk.Now = new ActivitySample(TimeSpan.Zero, Locked: true);
        _bench.Work(runtime, 2);
        await runtime.StopAsync(EventKind.AgentStopped, TimeSpan.FromSeconds(5));
        AssertMinutes(active: 4, idle: 2, onBreak: 0);
    }

    [Fact]
    public async Task Follows_the_saved_policy_without_a_connection_and_asks_once_for_each_version()
    {
        using (var first = await RunWith(Policies.Everything))
        {
            await first.SyncAsync(default);
            await first.SyncAsync(default);
            Assert.Equal(1, Server.PolicyRequests);
            await first.StopAsync(EventKind.AgentStopped, TimeSpan.FromSeconds(5));
        }
        Server.Fail = _ => new ApiUnreachableException("down");
        using var offline = _bench.Run();
        _bench.Work(offline, 11);
        await offline.SyncAsync(default);
        Assert.Equal(ActivityState.Recording, offline.Status.Activity);
        Assert.Equal(3, offline.Status.PendingEvents); // the start and two spans of five minutes

        // Without contact for longer than the known working hours, nothing is recorded.
        _bench.Clock.Advance(TimeSpan.FromDays(9));
        var looks = _bench.Desk.Looks;
        _bench.Work(offline, 10);
        Assert.Equal(looks, _bench.Desk.Looks);
    }

    [Fact]
    public async Task Revocation_forgets_what_was_just_observed()
    {
        using var runtime = await RunWith(Policies.Everything);
        _bench.Work(runtime, 3);
        Server.Fail = _ => new ApiRefusedException(401, "device_revoked", "no");
        await runtime.SyncAsync(default);
        _bench.Work(runtime, 3);
        Assert.Empty(Directory.GetFiles(_bench.Folder));
        Assert.Equal(ActivityState.Off, runtime.Status.Activity);
    }

    private void AssertMinutes(double active, double idle, double onBreak)
    {
        Assert.Equal(active, Minutes(ActivityKind.Active), 0.3);
        Assert.Equal(idle, Minutes(ActivityKind.Idle), 0.3);
        Assert.Equal(onBreak, Minutes(ActivityKind.Break), 0.3);
    }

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

    private double Minutes(ActivityKind kind) =>
        Server.Activity.Where(span => span.Kind == kind).Sum(span => (span.EndedAt - span.StartedAt).TotalMinutes);

    private double Minutes(string name) =>
        Server.Usage.Where(span => span.Name == name).Sum(span => (span.EndedAt - span.StartedAt).TotalMinutes);
}
