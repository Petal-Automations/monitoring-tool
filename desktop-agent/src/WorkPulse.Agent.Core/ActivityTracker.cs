namespace WorkPulse.Agent.Core;

/// <summary>What the operating system says about this moment. It never contains input or window titles.</summary>
/// <param name="IdleFor">Time since the last use of keyboard or mouse. Not what was used.</param>
/// <param name="Locked">The session is locked, or shown nowhere.</param>
/// <param name="Program">The file name of the program in front, such as excel.exe.</param>
/// <param name="ProgramName">Its name for people.</param>
/// <param name="Website">The domain in front, or null for none, a private window, or one not known.</param>
public sealed record ActivitySample(
    TimeSpan IdleFor, bool Locked = false, string? Program = null, string? ProgramName = null, string? Website = null);

public interface IActivitySource
{
    /// <summary>
    /// Look at the computer once. The source must not even look at programs or websites that it is not asked for.
    /// </summary>
    ActivitySample Read(bool programs, bool websites);
}

/// <summary>
/// Turns moments into spans of time. Time that nobody observed, such as when the computer slept, is in no
/// span, because the agent does not know what happened then.
/// </summary>
public sealed class ActivityTracker(Action<Recorded> record)
{
    /// <summary>Long spans are cut, so that the server hears about them and a crash loses little.</summary>
    public static readonly TimeSpan LongestSpan = TimeSpan.FromMinutes(5);

    /// <summary>A longer silence between two observations is time that nobody observed.</summary>
    public static readonly TimeSpan LongestGap = TimeSpan.FromSeconds(30);

    /// <summary>People close the computer during a break, so a break continues over a longer silence.</summary>
    public static readonly TimeSpan LongestBreakGap = TimeSpan.FromHours(2);

    private readonly Track _activity = new((_, kind, start, end) =>
        record(new ActivitySpan(Guid.NewGuid(), kind, start, end)));

    private readonly Track _program = new((name, _, start, end) =>
        record(new UsageSpan(Guid.NewGuid(), UsageKind.Application, name, start, end)));

    private readonly Track _website = new((name, _, start, end) =>
        record(new UsageSpan(Guid.NewGuid(), UsageKind.Website, name, start, end)));

    /// <summary>What is recorded at this moment, or null for nothing.</summary>
    public CurrentState? StateAt(DateTimeOffset now) =>
        _activity.CurrentAt(now) is { } activity
            ? new CurrentState(
                activity.Kind, activity.Since, _program.CurrentAt(now)?.Name, _website.CurrentAt(now)?.Name)
            : null;

    /// <summary>Observe a moment inside <paramref name="window"/>, in which recording is allowed.</summary>
    public void Observe(DateTimeOffset now, ActivitySample sample, DevicePolicy policy, RecordingWindow window)
    {
        // Something recorded before this window began ends where its own window ended.
        Stop(window.Start);
        var idle = sample.Locked || sample.IdleFor >= TimeSpan.FromSeconds(policy.IdleAfterSeconds);
        _activity.Continue(now, "", idle ? ActivityKind.Idle : ActivityKind.Active);

        // A program that stands in front of nobody is not used, so it counts only during active time.
        var excluded = idle || policy.ExcludesProgram(sample.Program);
        var program = policy.RecordApplications && !excluded ? sample.ProgramName ?? sample.Program : null;
        var website = policy.RecordWebsites && !excluded && sample.Website is { } domain
            && !policy.ExcludesWebsite(domain) ? domain : null;
        _program.Continue(now, program, default);
        _website.Continue(now, website, default);
    }

    /// <summary>The employee is on a break. Nothing else is recorded meanwhile.</summary>
    public void ObserveBreak(DateTimeOffset now, RecordingWindow window)
    {
        Stop(window.Start);
        _activity.Continue(now, "", ActivityKind.Break);
        _program.Continue(now, null, default);
        _website.Continue(now, null, default);
    }

    /// <summary>Recording ended, at the latest at <paramref name="limit"/>.</summary>
    public void End(DateTimeOffset now, DateTimeOffset limit)
    {
        foreach (var track in new[] { _activity, _program, _website })
        {
            track.End(now < limit ? now : limit);
        }
    }

    /// <summary>Forget what is not recorded yet.</summary>
    public void Discard()
    {
        foreach (var track in new[] { _activity, _program, _website })
        {
            track.Discard();
        }
    }

    private void Stop(DateTimeOffset windowStart)
    {
        foreach (var track in new[] { _activity, _program, _website })
        {
            track.EndIfBefore(windowStart);
        }
    }

    /// <summary>One thing at a time, such as the program in front.</summary>
    private sealed class Track(Action<string, ActivityKind, DateTimeOffset, DateTimeOffset> emit)
    {
        private (string Name, ActivityKind Kind)? _current;
        private DateTimeOffset _began;
        private DateTimeOffset _start;
        private DateTimeOffset _seen;

        public void Continue(DateTimeOffset now, string? name, ActivityKind kind)
        {
            (string, ActivityKind)? next = name is null ? null : (name, kind);
            if (_current is { } current)
            {
                if (next == current && IsWithin(now, GapOf(kind)))
                {
                    _seen = now;
                    while (now - _start >= LongestSpan)
                    {
                        Emit(_start + LongestSpan);
                    }
                    return;
                }
                End(now);
            }
            (_current, _began, _start, _seen) = (next, now, now, now);
        }

        /// <summary>The start is that of the whole time, also when it was cut into several spans.</summary>
        public (string Name, ActivityKind Kind, DateTimeOffset Since)? CurrentAt(DateTimeOffset now) =>
            _current is { } current && IsWithin(now, GapOf(current.Kind))
                ? (current.Name, current.Kind, _began)
                : null;

        public void EndIfBefore(DateTimeOffset moment)
        {
            if (_start < moment)
            {
                End(moment);
            }
        }

        /// <summary>End at the given moment, or at the last observation if that is too long ago.</summary>
        public void End(DateTimeOffset at)
        {
            var end = IsWithin(at, LongestGap) || at < _seen ? at : _seen;
            while (_current is not null && end > _start)
            {
                Emit(end - _start > LongestSpan ? _start + LongestSpan : end);
            }
            _current = null;
        }

        public void Discard() => _current = null;

        private static TimeSpan GapOf(ActivityKind kind) => kind == ActivityKind.Break ? LongestBreakGap : LongestGap;

        // A clock that was set back makes the length unknown, just like a long silence.
        private bool IsWithin(DateTimeOffset now, TimeSpan gap) => now >= _seen && now - _seen <= gap;

        private void Emit(DateTimeOffset end)
        {
            var (name, kind) = _current!.Value;
            emit(name, kind, _start, end);
            _start = end;
        }
    }
}
