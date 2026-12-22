using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.Extensions.Logging;

namespace WorkPulse.Agent.Core;

/// <summary>What the operating system tells the agent.</summary>
public interface IComputer
{
    ComputerInfo Info { get; }

    /// <summary>When the computer was last started.</summary>
    DateTimeOffset BootTime { get; }
}

public enum ConnectionState
{
    NotLinked,

    /// <summary>Linked, and waiting for the first answer since the agent started.</summary>
    Connecting,
    Connected,

    /// <summary>Linked, but the last attempt failed. The agent keeps events and tries again.</summary>
    Disconnected,

    /// <summary>The server does not accept this computer. It has to be linked again.</summary>
    Rejected,
}

/// <summary>Whether the use of the computer is recorded right now, and if not, why.</summary>
public enum ActivityState
{
    /// <summary>The organization does not record activity, or this computer has no policy yet.</summary>
    Off,

    /// <summary>The employee has not accepted the current notice, so nothing about activity is recorded.</summary>
    NoticeNotAccepted,

    /// <summary>It is not a working hour.</summary>
    OutsideHours,
    Recording,
    OnBreak,
}

/// <summary>What the employee can see about the agent at any time.</summary>
public sealed record AgentStatus(
    ConnectionState State,
    EnrollmentPreview? Notice = null,
    Uri? Server = null,
    DateTimeOffset? LastContact = null,
    int PendingEvents = 0,
    string? Problem = null,
    DevicePolicy? Policy = null,
    ActivityState Activity = ActivityState.Off);

/// <summary>Links the computer, records events, and keeps the server informed.</summary>
public sealed partial class AgentRuntime : IDisposable
{
    public const int BatchSize = 200;

    /// <summary>How often the agent looks at what the computer is used for.</summary>
    public static readonly TimeSpan ObserveEvery = TimeSpan.FromSeconds(5);

    private static readonly TimeSpan MinimumRetry = TimeSpan.FromSeconds(5);
    private static readonly TimeSpan MaximumRetry = TimeSpan.FromMinutes(5);

    // The boot time is calculated from two clocks, so it can differ slightly between runs.
    private static readonly TimeSpan BootTolerance = TimeSpan.FromMinutes(1);

    private readonly string _directory;
    private readonly StateFile _file;
    private readonly IComputer _computer;
    private readonly Func<Uri, IAgentApi> _connect;
    private readonly TimeProvider _clock;
    private readonly ILogger<AgentRuntime> _log;

    // Held by everything that reads and then changes the state. Network calls run under _syncing.
    private readonly Lock _gate = new();
    private readonly SemaphoreSlim _syncing = new(1, 1);
    private readonly SemaphoreSlim _wake = new(0, 1);
    private readonly ActivityTracker _tracker;

    private AgentState? _state;
    private EventOutbox? _queue;
    private IAgentApi? _api;
    private int _failures;
    private string? _lastError;
    private bool _stopped;
    private bool _onBreak;
    private DateTimeOffset _windowEnd;

    public AgentRuntime(
        string directory,
        ISecretProtector protector,
        IComputer computer,
        Func<Uri, IAgentApi> connect,
        TimeProvider clock,
        ILogger<AgentRuntime> log)
    {
        _directory = directory;
        _file = new StateFile(directory, protector);
        _computer = computer;
        _connect = connect;
        _clock = clock;
        _log = log;
        _tracker = new ActivityTracker(Record);
        Status = new AgentStatus(ConnectionState.NotLinked);
    }

    /// <summary>Raised on a background thread.</summary>
    public event EventHandler? StatusChanged;

    public AgentStatus Status { get; private set; }

    /// <summary>Load the saved link and record what happened since the last run.</summary>
    public void Start()
    {
        AgentState? state;
        try
        {
            state = _file.Load();
        }
        catch (Exception exception) when (exception is CryptographicException or JsonException or IOException
            or UnauthorizedAccessException)
        {
            LogStateUnreadable(exception);
            SetStatus(new AgentStatus(
                ConnectionState.NotLinked,
                Problem: "The saved link on this computer cannot be read. Ask your administrator for a new link."));
            return;
        }
        if (state is null)
        {
            LogNotLinked();
            return;
        }
        lock (_gate)
        {
            Open(state);
            if (state.LastAlive is { } alive)
            {
                Record(EventKind.AgentInterrupted, alive);
            }
            RecordBoot();
            Record(EventKind.AgentStarted, _clock.GetUtcNow());
            MarkAlive();
        }
        LogStarted(state.DeviceId);
        SetStatus(Linked(ConnectionState.Connecting));
    }

    /// <summary>Report to the server until cancelled.</summary>
    public async Task RunAsync(CancellationToken cancel)
    {
        while (!cancel.IsCancellationRequested)
        {
            var delay = await SyncAsync(cancel).ConfigureAwait(false);
            using var stopWaiting = CancellationTokenSource.CreateLinkedTokenSource(cancel);
            await Task.WhenAny(Task.Delay(delay, _clock, stopWaiting.Token), _wake.WaitAsync(stopWaiting.Token))
                .ConfigureAwait(false);
            await stopWaiting.CancelAsync().ConfigureAwait(false);
        }
    }

    /// <summary>Observe the use of the computer until cancelled, as far as the policy allows.</summary>
    public async Task ObserveAsync(IActivitySource source, CancellationToken cancel)
    {
        using var timer = new PeriodicTimer(ObserveEvery, _clock);
        try
        {
            while (await timer.WaitForNextTickAsync(cancel).ConfigureAwait(false))
            {
                Observe(source);
            }
        }
        catch (OperationCanceledException)
        {
            // Asked to stop.
        }
    }

    public void Observe(IActivitySource source)
    {
        DevicePolicy? policy;
        lock (_gate)
        {
            policy = CurrentActivity() == ActivityState.Recording ? _state!.Policy : null;
        }
        // Outside the lock, because the operating system can take a while to answer.
        var sample = policy is null ? null : source.Read(policy.RecordApplications, policy.RecordWebsites);
        lock (_gate)
        {
            Track(policy, sample);
        }
        RefreshActivity();
    }

    /// <summary>Start or end a break. Returns false when nothing is recorded now, so a break means nothing.</summary>
    public bool SetBreak(bool onBreak)
    {
        lock (_gate)
        {
            if (CurrentActivity() is not (ActivityState.Recording or ActivityState.OnBreak))
            {
                return false;
            }
            var now = _clock.GetUtcNow();
            if (onBreak != _onBreak)
            {
                // The span before ends exactly now. The next observation starts the span after a break.
                Track(null, null);
                _tracker.End(now, _windowEnd);
                _onBreak = onBreak;
                Track(null, null);
            }
        }
        RefreshActivity();
        return true;
    }

    /// <summary>The employee has read the notice in <paramref name="shown"/> and accepted it.</summary>
    public async Task AcceptNoticeAsync(DevicePolicy shown, CancellationToken cancel)
    {
        await _syncing.WaitAsync(cancel).ConfigureAwait(false);
        try
        {
            if (_state is not { } state)
            {
                return;
            }
            var policy = await _api!
                .AcceptNoticeAsync(state.DeviceId, state.Credential, shown.NoticeVersion, cancel)
                .ConfigureAwait(false);
            lock (_gate)
            {
                Save(_state with { Policy = policy });
            }
            LogNoticeAccepted(policy.NoticeVersion);
        }
        catch (ApiRefusedException refusal) when (refusal.Code == "notice_changed")
        {
            // The next contact brings the current notice.
            lock (_gate)
            {
                Save(_state! with { PolicyVersion = null });
            }
            Wake();
            throw;
        }
        finally
        {
            _syncing.Release();
        }
        RefreshActivity(always: true);
    }

    public async Task<EnrollmentPreview> PreviewAsync(EnrollmentLink link, CancellationToken cancel)
    {
        using var api = _connect(link.Server);
        return await api.PreviewAsync(link.Token, cancel).ConfigureAwait(false);
    }

    /// <summary>Link this computer, after the employee has read and accepted <paramref name="notice"/>.</summary>
    public async Task LinkAsync(EnrollmentLink link, EnrollmentPreview notice, CancellationToken cancel)
    {
        await _syncing.WaitAsync(cancel).ConfigureAwait(false);
        try
        {
            using var api = _connect(link.Server);
            var enrollment = await api
                .EnrollAsync(link.Token, notice.NoticeVersion, _computer.Info, cancel)
                .ConfigureAwait(false);
            lock (_gate)
            {
                Forget();
                var state = new AgentState(
                    link.Server,
                    enrollment.DeviceId,
                    enrollment.Credential,
                    notice,
                    RandomNumberGenerator.GetBytes(32))
                {
                    // The agent was not allowed to record anything before this moment.
                    LastBoot = _computer.BootTime,
                };
                _file.Save(state);
                Open(state);
                Record(EventKind.AgentStarted, _clock.GetUtcNow());
                MarkAlive();
            }
            LogLinked(enrollment.DeviceId);
        }
        finally
        {
            _syncing.Release();
        }
        SetStatus(Linked(ConnectionState.Connecting));
        Wake();
    }

    /// <summary>Record an orderly stop and try briefly to send it. Unsent events wait on disk.</summary>
    public async Task StopAsync(EventKind reason, TimeSpan patience)
    {
        lock (_gate)
        {
            _stopped = true;
            if (_state is null)
            {
                return;
            }
            _tracker.End(_clock.GetUtcNow(), _windowEnd);
            Record(reason, _clock.GetUtcNow());
            Save(_state with { LastAlive = null });
        }
        LogStopping(reason);
        using var timeout = new CancellationTokenSource(patience);
        try
        {
            await _syncing.WaitAsync(timeout.Token).ConfigureAwait(false);
            try
            {
                await SendEventsAsync(timeout.Token).ConfigureAwait(false);
            }
            finally
            {
                _syncing.Release();
            }
        }
        catch (Exception exception) when (exception is OperationCanceledException or ApiUnreachableException
            or ApiRefusedException)
        {
            LogNotSent(exception.Message);
        }
    }

    /// <summary>Send events and one heartbeat. Returns how long to wait before the next time.</summary>
    public async Task<TimeSpan> SyncAsync(CancellationToken cancel)
    {
        await _syncing.WaitAsync(cancel).ConfigureAwait(false);
        try
        {
            if (_state is null)
            {
                return MaximumRetry;
            }
            MarkAlive();
            await SendEventsAsync(cancel).ConfigureAwait(false);
            var reply = await BeatAsync(cancel).ConfigureAwait(false);
            _failures = 0;
            SetStatus(Linked(ConnectionState.Connected) with { LastContact = _clock.GetUtcNow() });
            return TimeSpan.FromSeconds(Math.Clamp(reply.HeartbeatSeconds, 10, 3600));
        }
        catch (ApiRefusedException refusal)
        {
            return Refused(refusal);
        }
        catch (ApiUnreachableException exception)
        {
            LogUnreachable(exception.Message);
            SetStatus(Linked(ConnectionState.Disconnected) with { Problem = exception.Message });
            return Backoff();
        }
        finally
        {
            _syncing.Release();
        }
    }

    public void Dispose()
    {
        _api?.Dispose();
        _syncing.Dispose();
        _wake.Dispose();
    }

    private async Task SendEventsAsync(CancellationToken cancel)
    {
        while (_state is { } state && _queue is { Count: > 0 } queue)
        {
            // Events and spans go to different places, so a batch holds only one of the two.
            var waiting = queue.Peek(BatchSize);
            var batch = waiting.Where(item => item is AgentEvent == waiting[0] is AgentEvent).ToList();
            try
            {
                await SendAsync(state, batch, cancel).ConfigureAwait(false);
            }
            catch (ApiRefusedException refusal) when (refusal.Status is 413 or 422)
            {
                await SendOneByOneAsync(state, queue, batch, cancel).ConfigureAwait(false);
                continue;
            }
            Confirm(queue, batch);
        }
    }

    private Task SendAsync(AgentState state, List<Recorded> batch, CancellationToken cancel) =>
        batch[0] is AgentEvent
            ? _api!.SendEventsAsync(state.DeviceId, state.Credential, [.. batch.Cast<AgentEvent>()], cancel)
            : _api!.SendActivityAsync(
                state.DeviceId,
                state.Credential,
                [.. batch.OfType<ActivitySpan>()],
                [.. batch.OfType<UsageSpan>()],
                cancel);

    /// <summary>One event that the server cannot accept must not hold back all the others.</summary>
    private async Task SendOneByOneAsync(
        AgentState state, EventOutbox queue, List<Recorded> batch, CancellationToken cancel)
    {
        foreach (var item in batch)
        {
            try
            {
                await SendAsync(state, [item], cancel).ConfigureAwait(false);
            }
            catch (ApiRefusedException refusal) when (refusal.Status is 413 or 422)
            {
                LogEventRefused(item.GetType().Name, item.Id, refusal.Code);
                _lastError = "event_refused";
                CountLost(1);
            }
            Confirm(queue, [item]);
        }
    }

    private async Task<HeartbeatReply> BeatAsync(CancellationToken cancel)
    {
        var state = _state!;
        var health = new AgentHealth(_queue!.Count, state.LostEvents, _lastError);
        var reply = await _api!
            .HeartbeatAsync(state.DeviceId, state.Credential, _computer.Info, health, cancel)
            .ConfigureAwait(false);
        // The problem has been reported. If it is still there, it will be set again.
        _lastError = null;
        if (reply.RotateCredential)
        {
            var renewed = await _api
                .RotateCredentialAsync(state.DeviceId, state.Credential, cancel)
                .ConfigureAwait(false);
            lock (_gate)
            {
                // The old credential works until the new one is used, so it is only dropped once the
                // new one is safely on disk.
                if (!Save(_state! with { Credential = renewed }))
                {
                    _state = _state with { Credential = state.Credential };
                }
            }
            LogRotated();
        }
        if (reply.PolicyVersion != _state!.PolicyVersion)
        {
            await FetchPolicyAsync(reply.PolicyVersion, cancel).ConfigureAwait(false);
        }
        return reply;
    }

    private async Task FetchPolicyAsync(string version, CancellationToken cancel)
    {
        var state = _state!;
        var policy = await _api!.PolicyAsync(state.DeviceId, state.Credential, cancel).ConfigureAwait(false);
        lock (_gate)
        {
            Save(_state! with { Policy = policy, PolicyVersion = version });
        }
        LogPolicy(policy.NoticeVersion, policy.Accepted);
    }

    private ActivityState CurrentActivity()
    {
        if (_stopped || _state?.Policy is not { RecordActivity: true } policy)
        {
            return ActivityState.Off;
        }
        return !policy.Accepted ? ActivityState.NoticeNotAccepted
            : policy.WindowAt(_clock.GetUtcNow()) is null ? ActivityState.OutsideHours
            : _onBreak ? ActivityState.OnBreak
            : ActivityState.Recording;
    }

    /// <summary>Record this moment under the current policy, which can have changed since the sample.</summary>
    private void Track(DevicePolicy? sampledUnder, ActivitySample? sample)
    {
        var now = _clock.GetUtcNow();
        var activity = CurrentActivity();
        if (activity is ActivityState.Recording or ActivityState.OnBreak)
        {
            var policy = _state!.Policy!;
            var window = policy.WindowAt(now)!;
            _windowEnd = window.End;
            if (activity == ActivityState.OnBreak)
            {
                _tracker.ObserveBreak(now, window);
            }
            else if (sample is not null && ReferenceEquals(policy, sampledUnder))
            {
                _tracker.Observe(now, sample, policy, window);
            }
            return;
        }
        _onBreak = false;
        _tracker.End(now, _windowEnd);
    }

    private void RefreshActivity(bool always = false)
    {
        if (_state is not null && (always || CurrentActivity() != Status.Activity))
        {
            SetStatus(Linked(Status.State) with { Problem = Status.Problem });
        }
    }

    private TimeSpan Refused(ApiRefusedException refusal)
    {
        LogRefused(refusal.Status, refusal.Code);
        if (refusal.Code == "device_revoked")
        {
            lock (_gate)
            {
                Forget();
            }
            SetStatus(new AgentStatus(
                ConnectionState.NotLinked, Problem: "Your organization unlinked this computer. Nothing is recorded."));
            return MaximumRetry;
        }
        var state = refusal.Status == 401 ? ConnectionState.Rejected : ConnectionState.Disconnected;
        SetStatus(Linked(state) with { Problem = refusal.Message });
        return MaximumRetry;
    }

    private TimeSpan Backoff()
    {
        var wait = MinimumRetry * Math.Pow(2, Math.Min(_failures++, 10));
        wait = wait < MaximumRetry ? wait : MaximumRetry;
        // Spread out, so that a whole company does not return in the same second after an outage.
        return wait * (0.5 + (Random.Shared.NextDouble() / 2));
    }

    private void Open(AgentState state)
    {
        _state = state;
        _api?.Dispose();
        _api = _connect(state.Server);
        _queue = OpenOutbox(state);
        _failures = 0;
    }

    private EventOutbox OpenOutbox(AgentState state)
    {
        var queue = new EventOutbox(_directory, state.QueueKey);
        if (queue.Damaged > 0)
        {
            LogQueueDamaged(queue.Damaged);
            _lastError = "queue_damaged";
            CountLost(queue.Damaged);
        }
        return queue;
    }

    /// <summary>Remove the credential and all events from this computer.</summary>
    private void Forget()
    {
        _tracker.Discard();
        _onBreak = false;
        _queue?.Delete();
        _file.Delete();
        _api?.Dispose();
        _state = null;
        _queue = null;
        _api = null;
        _lastError = null;
    }

    private void RecordBoot()
    {
        var boot = _computer.BootTime;
        if (_state!.LastBoot is { } last && (boot - last).Duration() < BootTolerance)
        {
            return;
        }
        // The same boot always gets the same ID, so a crash right here cannot count it twice.
        var name = $"{_state.DeviceId}|boot|{boot.ToUnixTimeSeconds()}";
        var id = new Guid(SHA256.HashData(Encoding.UTF8.GetBytes(name)).AsSpan(0, 16));
        Record(EventKind.ComputerStarted, boot, id);
        Save(_state with { LastBoot = boot });
    }

    private void Record(EventKind kind, DateTimeOffset at, Guid? id = null) =>
        Record(new AgentEvent(id ?? Guid.NewGuid(), kind, at));

    private void Record(Recorded item)
    {
        try
        {
            var dropped = _queue!.Add(item);
            if (dropped > 0)
            {
                LogQueueFull(dropped);
                CountLost(dropped);
            }
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            // It is still in memory and is sent from there, unless the agent stops first.
            StorageFailed(exception);
        }
    }

    private void Confirm(EventOutbox queue, IReadOnlyList<Recorded> sent)
    {
        try
        {
            queue.Remove(sent);
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            // The next run sends these again, and the server ignores events it already has.
            StorageFailed(exception);
        }
    }

    private void CountLost(int count)
    {
        lock (_gate)
        {
            Save(_state! with { LostEvents = _state.LostEvents + count });
        }
    }

    private void MarkAlive()
    {
        lock (_gate)
        {
            if (_state is not null && !_stopped)
            {
                Save(_state with { LastAlive = _clock.GetUtcNow() });
            }
        }
    }

    private bool Save(AgentState state)
    {
        _state = state;
        try
        {
            _file.Save(state);
            return true;
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            StorageFailed(exception);
            return false;
        }
    }

    private void StorageFailed(Exception exception)
    {
        LogStorageFailed(exception);
        _lastError = "storage_failed";
    }

    private AgentStatus Linked(ConnectionState state) => new(
        state,
        _state?.Notice,
        _state?.Server,
        Status.LastContact,
        _queue?.Count ?? 0,
        Policy: _state?.Policy,
        Activity: CurrentActivity());

    private void SetStatus(AgentStatus status)
    {
        Status = status;
        StatusChanged?.Invoke(this, EventArgs.Empty);
    }

    private void Wake()
    {
        if (_wake.CurrentCount == 0)
        {
            _wake.Release();
        }
    }

    [LoggerMessage(LogLevel.Information, "Agent started for device {DeviceId}")]
    private partial void LogStarted(Guid deviceId);

    [LoggerMessage(LogLevel.Information, "This computer is not linked, so nothing is recorded")]
    private partial void LogNotLinked();

    [LoggerMessage(LogLevel.Information, "Computer linked as device {DeviceId}")]
    private partial void LogLinked(Guid deviceId);

    [LoggerMessage(LogLevel.Information, "Agent stopping: {Reason}")]
    private partial void LogStopping(EventKind reason);

    [LoggerMessage(LogLevel.Information, "Last events not sent, they stay in the queue: {Problem}")]
    private partial void LogNotSent(string problem);

    [LoggerMessage(LogLevel.Information, "Policy with notice {NoticeVersion} received, accepted: {Accepted}")]
    private partial void LogPolicy(string noticeVersion, bool accepted);

    [LoggerMessage(LogLevel.Information, "The employee accepted notice {NoticeVersion}")]
    private partial void LogNoticeAccepted(string noticeVersion);

    [LoggerMessage(LogLevel.Information, "Device credential renewed")]
    private partial void LogRotated();

    [LoggerMessage(LogLevel.Warning, "Server unreachable: {Problem}")]
    private partial void LogUnreachable(string problem);

    [LoggerMessage(LogLevel.Warning, "Server refused the device: {Status} {Code}")]
    private partial void LogRefused(int status, string code);

    [LoggerMessage(LogLevel.Warning, "Server refused event {Kind} {Id}: {Code}")]
    private partial void LogEventRefused(string kind, Guid id, string code);

    [LoggerMessage(LogLevel.Warning, "Queue is full, {Count} of the oldest events were dropped")]
    private partial void LogQueueFull(int count);

    [LoggerMessage(LogLevel.Error, "{Count} events in the queue could not be read")]
    private partial void LogQueueDamaged(int count);

    [LoggerMessage(LogLevel.Error, "The saved link could not be read")]
    private partial void LogStateUnreadable(Exception exception);

    [LoggerMessage(LogLevel.Error, "Writing to disk failed")]
    private partial void LogStorageFailed(Exception exception);
}
