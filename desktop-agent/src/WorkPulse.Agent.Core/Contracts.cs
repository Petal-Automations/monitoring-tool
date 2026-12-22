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

public sealed record AgentEvent(Guid Id, EventKind Kind, DateTimeOffset OccurredAt);

/// <summary>What an employee reads before the computer is linked.</summary>
public sealed record EnrollmentPreview(
    string OrganizationName,
    string EmployeeName,
    string? PrivacyContactEmail,
    int NoticeVersion,
    IReadOnlyList<string> DataCollected);

public sealed record Enrollment(Guid DeviceId, string Credential, int HeartbeatSeconds);

public sealed record HeartbeatReply(int HeartbeatSeconds, bool RotateCredential);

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
