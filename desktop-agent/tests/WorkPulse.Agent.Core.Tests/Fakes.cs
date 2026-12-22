using System.Security.Cryptography;
using System.Text;
using Microsoft.Extensions.Logging.Abstractions;
using Microsoft.Extensions.Time.Testing;
using WorkPulse.Agent.Core;

namespace WorkPulse.Agent.Core.Tests;

/// <summary>Real encryption with a key in memory, in the place of Windows Data Protection.</summary>
internal sealed class MemoryProtector : ISecretProtector
{
    private readonly byte[] _key = RandomNumberGenerator.GetBytes(32);

    public byte[] Protect(byte[] data)
    {
        using var aes = Aes.Create();
        aes.Key = _key;
        return [.. aes.IV, .. aes.EncryptCbc(data, aes.IV)];
    }

    public byte[] Unprotect(byte[] data)
    {
        using var aes = Aes.Create();
        aes.Key = _key;
        return aes.DecryptCbc(data.AsSpan(16), data.AsSpan(0, 16));
    }
}

internal sealed class FakeComputer(TimeProvider clock) : IComputer
{
    public ComputerInfo Info { get; } = new("DESK-7", "Windows 11 24H2", "0.7.0");

    public DateTimeOffset BootTime { get; set; } = clock.GetUtcNow().AddMinutes(-10);

    public long Free { get; set; } = PictureStore.KeepFree;

    public long FreeSpace(string folder) => Free;
}

internal static class Policies
{
    public static readonly DevicePolicy Nothing = new("v1", ["Starts"], true, false, false, false, 300, [], [], []);

    /// <summary>Everything is recorded, from 04:00 to 13:00 UTC on the day of the tests.</summary>
    public static readonly DevicePolicy Everything = new(
        "v2",
        ["Starts", "Activity"],
        true,
        true,
        true,
        true,
        300,
        ["keepass.exe"],
        ["bank.example"],
        [new RecordingWindow(Bench.Morning, Bench.Morning.AddHours(9))]);

    public static readonly DevicePolicy WithPictures =
        Everything with { TakeScreenshots = true, ScreenshotSeconds = 120, ScreenshotKeepDays = 7 };
}

/// <summary>A person at a computer. It fails when the agent looks at something it may not look at.</summary>
internal sealed class FakeDesk : IActivitySource
{
    public ActivitySample Now { get; set; } = new(TimeSpan.Zero);

    public int Looks { get; private set; }

    public (bool Programs, bool Websites) Asked { get; private set; }

    public ActivitySample Read(bool programs, bool websites)
    {
        Looks++;
        Asked = (programs, websites);
        return Now;
    }
}

/// <summary>Screens with some windows on them.</summary>
internal sealed class FakeScreen : IScreen
{
    public static readonly ScreenContent Work = new(["excel.exe"], []);

    public ScreenContent Content { get; set; } = Work;

    /// <summary>Runs while a picture is taken.</summary>
    public Action WhileTaking { get; set; } = () => { };

    public bool Refuses { get; set; }

    public int Looks { get; private set; }

    public int Taken { get; private set; }

    public ScreenContent Look(bool websites)
    {
        Looks++;
        return Content;
    }

    public ScreenPicture? Take()
    {
        if (Refuses)
        {
            return null;
        }
        Taken++;
        WhileTaking();
        return new ScreenPicture(Encoding.ASCII.GetBytes($"picture {Taken} of a screen"), 1920, 1080);
    }
}

/// <summary>A server that keeps what it receives. <c>Fail</c> decides whether a call is refused.</summary>
internal sealed class FakeServer : IAgentApi
{
    public static readonly EnrollmentPreview Notice = new("Lotus", "Ravi Kumar", null, "v1", ["Starts"]);

    public Guid DeviceId { get; } = Guid.NewGuid();

    public string Credential { get; private set; } = "credential-1";

    public List<AgentEvent> Events { get; } = [];

    public List<AgentHealth> Heartbeats { get; } = [];

    public List<CurrentState?> States { get; } = [];

    /// <summary>Whether the server refuses heartbeats that say what is recorded now.</summary>
    public bool RefuseStates { get; set; }

    public List<int> BatchSizes { get; } = [];

    public bool AskForRotation { get; set; }

    public DevicePolicy Policy { get; set; } = Policies.Nothing;

    /// <summary>The real server changes this together with the policy.</summary>
    public string PolicyVersion { get; set; } = "p1";

    public int PolicyRequests { get; private set; }

    public List<ActivitySpan> Activity { get; } = [];

    public List<UsageSpan> Usage { get; } = [];

    public Func<IReadOnlyList<AgentEvent>?, Exception?> Fail { get; set; } = _ => null;

    public IEnumerable<EventKind> Kinds => Events.Select(item => item.Kind);

    public Task<EnrollmentPreview> PreviewAsync(string token, CancellationToken cancel) => Task.FromResult(Notice);

    public Task<Enrollment> EnrollAsync(
        string token, string acceptedNoticeVersion, ComputerInfo computer, CancellationToken cancel) =>
        Answer(new Enrollment(DeviceId, Credential, 60));

    public Task<HeartbeatReply> HeartbeatAsync(
        Guid deviceId,
        string credential,
        ComputerInfo computer,
        AgentHealth health,
        CurrentState? now,
        CancellationToken cancel)
    {
        Assert.Equal((DeviceId, Credential), (deviceId, credential));
        if (RefuseStates && now is not null)
        {
            throw new ApiRefusedException(422, "invalid_request", "refused");
        }
        var reply = Answer(new HeartbeatReply(60, AskForRotation, PolicyVersion));
        Heartbeats.Add(health);
        States.Add(now);
        return reply;
    }

    public Task SendEventsAsync(
        Guid deviceId, string credential, IReadOnlyList<AgentEvent> events, CancellationToken cancel)
    {
        Assert.Equal((DeviceId, Credential), (deviceId, credential));
        if (Fail(events) is { } exception)
        {
            throw exception;
        }
        BatchSizes.Add(events.Count);
        Events.AddRange(events);
        return Task.CompletedTask;
    }

    public Task SendActivityAsync(
        Guid deviceId,
        string credential,
        IReadOnlyList<ActivitySpan> activity,
        IReadOnlyList<UsageSpan> usage,
        CancellationToken cancel)
    {
        Assert.Equal((DeviceId, Credential), (deviceId, credential));
        if (Fail(null) is { } exception)
        {
            throw exception;
        }
        BatchSizes.Add(activity.Count + usage.Count);
        Activity.AddRange(activity);
        Usage.AddRange(usage);
        return Task.CompletedTask;
    }

    public Task<DevicePolicy> PolicyAsync(Guid deviceId, string credential, CancellationToken cancel)
    {
        PolicyRequests++;
        return Answer(Policy);
    }

    public Task<DevicePolicy> AcceptNoticeAsync(
        Guid deviceId, string credential, string noticeVersion, CancellationToken cancel)
    {
        if (noticeVersion != Policy.NoticeVersion)
        {
            throw new ApiRefusedException(409, "notice_changed", "The notice has changed.");
        }
        return Answer(Policy = Policy with { Accepted = true });
    }

    public Task<string> RotateCredentialAsync(Guid deviceId, string credential, CancellationToken cancel)
    {
        AskForRotation = false;
        Credential = "credential-2";
        return Task.FromResult(Credential);
    }

    public List<PictureInfo> Pictures { get; } = [];

    /// <summary>What arrived in the storage, by the ID of the picture.</summary>
    public Dictionary<Guid, byte[]> Storage { get; } = [];

    public PictureStatus Decision { get; set; } = PictureStatus.Upload;

    public Exception? StorageProblem { get; set; }

    public Task<PictureAnswer> AuthorizePictureAsync(
        Guid deviceId, string credential, PictureInfo picture, byte[] jpeg, CancellationToken cancel)
    {
        Assert.Equal((DeviceId, Credential), (deviceId, credential));
        var known = Storage.ContainsKey(picture.Id) ? PictureStatus.Stored : Decision;
        return Answer(new PictureAnswer(known, new Uri($"https://files.test/{picture.Id}?{picture.Program}")))
            .ContinueWith(
                answer =>
                {
                    Pictures.Add(picture);
                    return answer.Result;
                },
                TaskScheduler.Default);
    }

    public Task UploadPictureAsync(PictureAnswer target, byte[] jpeg, CancellationToken cancel)
    {
        if (StorageProblem is not null)
        {
            throw StorageProblem;
        }
        Storage[Guid.Parse(target.Url!.AbsolutePath[1..])] = jpeg;
        return Task.CompletedTask;
    }

    public Task<PictureAnswer> ConfirmPictureAsync(
        Guid deviceId, string credential, Guid pictureId, CancellationToken cancel) =>
        Answer(new PictureAnswer(
            Storage.ContainsKey(pictureId) ? PictureStatus.Stored : PictureStatus.Upload));

    public void Dispose()
    {
    }

    private Task<T> Answer<T>(T value) => Fail(null) is { } exception ? throw exception : Task.FromResult(value);
}

/// <summary>One computer whose agent can be stopped and started again.</summary>
internal sealed class Bench : IDisposable
{
    public static readonly EnrollmentLink Link = new(new Uri("https://workpulse.test"), new string('t', 50));

    public Bench() => Computer = new FakeComputer(Clock);

    public string Folder { get; } = Directory.CreateTempSubdirectory("workpulse-").FullName;

    public static readonly DateTimeOffset Morning = new(2026, 12, 22, 4, 0, 0, TimeSpan.Zero);

    public FakeTimeProvider Clock { get; } = new(Morning);

    public FakeDesk Desk { get; } = new();

    public FakeScreen Screen { get; } = new();

    public MemoryProtector Protector { get; set; } = new();

    public FakeComputer Computer { get; }

    public FakeServer Server { get; } = new();

    public AgentRuntime Run()
    {
        var runtime = new AgentRuntime(
            Folder, Protector, Computer, _ => Server, Clock, NullLogger<AgentRuntime>.Instance);
        runtime.Start();
        return runtime;
    }

    public async Task<AgentRuntime> RunLinked()
    {
        var runtime = Run();
        await runtime.LinkAsync(Link, FakeServer.Notice, default);
        await runtime.SyncAsync(default);
        return runtime;
    }

    /// <summary>Let time pass while the agent observes, as its timer does.</summary>
    public void Work(AgentRuntime runtime, double minutes)
    {
        for (var end = Clock.GetUtcNow().AddMinutes(minutes); Clock.GetUtcNow() < end;)
        {
            Clock.Advance(AgentRuntime.ObserveEvery);
            runtime.Observe(Desk, Screen);
        }
    }

    public void Dispose() => Directory.Delete(Folder, recursive: true);
}
