// Runs the real agent core without Windows, so that the browser tests can use it against a real
// server. It is a test tool: it keeps its secrets unprotected and must never be given to anyone.
//
// Usage: WorkPulse.Agent.Harness <folder> [link, or a setup file from the web application]
// Prints one line for each change of state. Reads commands from standard input:
//   work <program file> [website]   what is in front, with someone at the keyboard
//   idle                            nobody at the keyboard
//   break, back, accept, quit
using Microsoft.Extensions.Logging.Abstractions;
using WorkPulse.Agent.Core;

using var runtime = new AgentRuntime(
    args[0],
    new Unprotected(),
    new ThisComputer(),
    server => new ApiClient(server, "0.7.0", TimeProvider.System),
    TimeProvider.System,
    NullLogger<AgentRuntime>.Instance);
runtime.StatusChanged += (_, _) => Console.WriteLine(
    $"state: {runtime.Status.State} {runtime.Status.Activity} {runtime.Status.Problem}");
runtime.PictureTaken += (_, _) => Console.WriteLine("picture taken");
runtime.Start();
if (args.Length > 1)
{
    if (!EnrollmentLink.TryParse(File.Exists(args[1]) ? SetupFile.ReadLink(args[1]) : args[1], out var link, out var problem))
    {
        Console.Error.WriteLine(problem);
        return 1;
    }
    await runtime.LinkAsync(link, await runtime.PreviewAsync(link, default), default);
}
var desk = new Desk();
using var cancel = new CancellationTokenSource();
var loop = Task.Run(async () =>
{
    // The browser test cannot wait a minute for each heartbeat.
    while (!cancel.IsCancellationRequested)
    {
        await runtime.SyncAsync(default);
        runtime.Observe(desk, new Screen());
        await Task.Delay(TimeSpan.FromSeconds(1), cancel.Token).ContinueWith(_ => { }, TaskScheduler.Default);
    }
});
while (await Console.In.ReadLineAsync() is { } line && line != "quit")
{
    var words = line.Split(' ');
    switch (words[0])
    {
        case "work":
            desk.Now = new ActivitySample(TimeSpan.Zero, false, words[1], null, words.ElementAtOrDefault(2));
            break;
        case "idle":
            desk.Now = new ActivitySample(TimeSpan.FromHours(1));
            break;
        case "break" or "back":
            Console.WriteLine($"{line}: {runtime.SetBreak(line == "break")}");
            break;
        case "accept":
            await runtime.AcceptNoticeAsync(runtime.Status.Policy!, default);
            break;
        default:
            Console.Error.WriteLine($"Unknown command: {line}");
            return 1;
    }
    runtime.Observe(desk, new Screen());
}
await cancel.CancelAsync();
await loop;
await runtime.StopAsync(EventKind.ComputerStopping, TimeSpan.FromSeconds(3));
return 0;

internal sealed class Desk : IActivitySource
{
    public ActivitySample Now { get; set; } = new(TimeSpan.FromHours(1));

    public ActivitySample Read(bool programs, bool websites) => Now;
}

/// <summary>Screens that always show the same picture.</summary>
internal sealed class Screen : IScreen
{
    public ScreenContent Look(bool websites) => new(["excel.exe"], []);

    public ScreenPicture? Take() => new(File.ReadAllBytes(Path.Combine(AppContext.BaseDirectory, "screen.jpg")), 1280, 720);
}

internal sealed class ThisComputer : IComputer
{
    public ComputerInfo Info { get; } = new("TEST-PC", "Windows 11 24H2", "0.7.0");

    public DateTimeOffset BootTime { get; } = DateTimeOffset.UtcNow.AddMilliseconds(-Environment.TickCount64);

    public long FreeSpace(string folder) => long.MaxValue;
}

internal sealed class Unprotected : ISecretProtector
{
    public byte[] Protect(byte[] data) => data;

    public byte[] Unprotect(byte[] data) => data;
}
