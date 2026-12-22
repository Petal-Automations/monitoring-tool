using System.Text.Json;
using System.Text.Json.Serialization;

namespace WorkPulse.Agent.Core;

/// <summary>Everything the agent can report. The server refuses any other kind.</summary>
public enum EventKind
{
    ComputerStarted,
    ComputerStopping,
    SessionEnding,
    AgentStarted,
    AgentStopped,
    AgentInterrupted,
}

/// <summary>Anything that waits in the queue until the server has confirmed it.</summary>
[JsonDerivedType(typeof(AgentEvent), "event")]
[JsonDerivedType(typeof(ActivitySpan), "activity")]
[JsonDerivedType(typeof(UsageSpan), "usage")]
public abstract record Recorded(Guid Id);

public sealed record AgentEvent(Guid Id, EventKind Kind, DateTimeOffset OccurredAt) : Recorded(Id);

public enum ActivityKind
{
    Active,
    Idle,
    Break,
}

public sealed record ActivitySpan(Guid Id, ActivityKind Kind, DateTimeOffset StartedAt, DateTimeOffset EndedAt)
    : Recorded(Id);

public enum UsageKind
{
    Application,
    Website,
}

public sealed record UsageSpan(
    Guid Id, UsageKind Kind, string Name, DateTimeOffset StartedAt, DateTimeOffset EndedAt) : Recorded(Id);

/// <summary>A time in which recording is allowed, such as one shift.</summary>
public sealed record RecordingWindow(DateTimeOffset Start, DateTimeOffset End);

/// <summary>What the organization decided. Nothing is recorded unless it is <c>Accepted</c> too.</summary>
public sealed record DevicePolicy(
    string NoticeVersion,
    IReadOnlyList<string> DataCollected,
    bool Accepted,
    bool RecordActivity,
    bool RecordApplications,
    bool RecordWebsites,
    int IdleAfterSeconds,
    IReadOnlyList<string> ExcludedApplications,
    IReadOnlyList<string> ExcludedWebsites,
    IReadOnlyList<RecordingWindow> Windows,
    bool TakeScreenshots = false,
    int ScreenshotSeconds = 120,
    int ScreenshotKeepDays = 30)
{
    /// <summary>The time in which this moment may be recorded, or null when it may not.</summary>
    public RecordingWindow? WindowAt(DateTimeOffset moment) => Accepted && RecordActivity
        ? Windows.FirstOrDefault(window => window.Start <= moment && moment < window.End)
        : null;

    public bool ExcludesProgram(string? program) =>
        program is not null && ExcludedApplications.Contains(program, StringComparer.OrdinalIgnoreCase);

    public bool ExcludesWebsite(string domain) => ExcludedWebsites.Any(
        item => domain == item || domain.EndsWith("." + item, StringComparison.Ordinal));

    /// <summary>Whether nothing on the screens stands against a picture. In doubt, there is none.</summary>
    public bool AllowsPictureOf(ScreenContent content) =>
        TakeScreenshots
        && !content.PrivateWindow
        && !content.Programs.Any(ExcludesProgram)
        && !content.Websites.Any(ExcludesWebsite)
        && !(content.UnknownProgram && ExcludedApplications.Count > 0)
        && !(content.UnknownWebsite && ExcludedWebsites.Count > 0);
}

/// <summary>What an employee reads before the computer is linked.</summary>
public sealed record EnrollmentPreview(
    string OrganizationName,
    string EmployeeName,
    string? PrivacyContactEmail,
    string NoticeVersion,
    IReadOnlyList<string> DataCollected);

public sealed record Enrollment(Guid DeviceId, string Credential, int HeartbeatSeconds);

/// <summary>What is recorded at this moment, for the live page of the organization.</summary>
public sealed record CurrentState(ActivityKind Activity, DateTimeOffset Since, string? Program, string? Website);

public sealed record HeartbeatReply(int HeartbeatSeconds, bool RotateCredential, string PolicyVersion);

public enum PictureStatus
{
    /// <summary>The server does not have the picture. If there is an address, send it there.</summary>
    Upload,
    Stored,

    /// <summary>The policy does not allow this picture, or it arrived damaged. Delete it.</summary>
    Discard,
}

public sealed record PictureAnswer(
    PictureStatus Status, Uri? Url = null, IReadOnlyDictionary<string, string>? Headers = null);

/// <summary>State of the agent itself. <c>LastError</c> is a fixed code, never free text.</summary>
public sealed record AgentHealth(int PendingEvents, int LostEvents, string? LastError);

public sealed record ComputerInfo(string Name, string OsVersion, string AgentVersion);

internal static class Json
{
    public static readonly JsonSerializerOptions Options = new(JsonSerializerDefaults.Web)
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        Converters = { new JsonStringEnumConverter(JsonNamingPolicy.SnakeCaseLower) },
    };
}
