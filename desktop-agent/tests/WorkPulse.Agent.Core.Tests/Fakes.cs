using System.Security.Cryptography;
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
    public ComputerInfo Info { get; } = new("DESK-7", "Windows 11 24H2", "0.4.0");

    public DateTimeOffset BootTime { get; set; } = clock.GetUtcNow().AddMinutes(-10);
}

/// <summary>A server that keeps what it receives. <c>Fail</c> decides whether a call is refused.</summary>
internal sealed class FakeServer : IAgentApi
{
    public static readonly EnrollmentPreview Notice = new("Lotus", "Ravi Kumar", null, 1, ["Starts"]);

    public Guid DeviceId { get; } = Guid.NewGuid();

    public string Credential { get; private set; } = "credential-1";

    public List<AgentEvent> Events { get; } = [];

    public List<AgentHealth> Heartbeats { get; } = [];

    public List<int> BatchSizes { get; } = [];

    public bool AskForRotation { get; set; }

    public Func<IReadOnlyList<AgentEvent>?, Exception?> Fail { get; set; } = _ => null;

    public IEnumerable<EventKind> Kinds => Events.Select(item => item.Kind);

    public Task<EnrollmentPreview> PreviewAsync(string token, CancellationToken cancel) => Task.FromResult(Notice);

    public Task<Enrollment> EnrollAsync(
        string token, int acceptedNoticeVersion, ComputerInfo computer, CancellationToken cancel) =>
        Answer(new Enrollment(DeviceId, Credential, 60));

    public Task<HeartbeatReply> HeartbeatAsync(
        Guid deviceId, string credential, ComputerInfo computer, AgentHealth health, CancellationToken cancel)
    {
        Assert.Equal((DeviceId, Credential), (deviceId, credential));
        var reply = Answer(new HeartbeatReply(60, AskForRotation));
        Heartbeats.Add(health);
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

    public Task<string> RotateCredentialAsync(Guid deviceId, string credential, CancellationToken cancel)
    {
        AskForRotation = false;
        Credential = "credential-2";
        return Task.FromResult(Credential);
    }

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

    public FakeTimeProvider Clock { get; } = new(new DateTimeOffset(2026, 12, 22, 4, 0, 0, TimeSpan.Zero));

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

    public void Dispose() => Directory.Delete(Folder, recursive: true);
}
