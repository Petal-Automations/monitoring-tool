// Runs the real agent core without Windows, so that the browser tests can use it against a real
// server. It is a test tool: it keeps its secrets unprotected and must never be given to anyone.
//
// Usage: WorkPulse.Agent.Harness <folder> [link]
// Prints one line for each change of state. Reads "quit" from standard input to stop.
using Microsoft.Extensions.Logging.Abstractions;
using WorkPulse.Agent.Core;

using var runtime = new AgentRuntime(
    args[0],
    new Unprotected(),
    new ThisComputer(),
    server => new ApiClient(server, "0.4.0", TimeProvider.System),
    TimeProvider.System,
    NullLogger<AgentRuntime>.Instance);
runtime.StatusChanged += (_, _) => Console.WriteLine($"state: {runtime.Status.State} {runtime.Status.Problem}");
runtime.Start();
if (args.Length > 1)
{
    if (!EnrollmentLink.TryParse(args[1], out var link, out var problem))
    {
        Console.Error.WriteLine(problem);
        return 1;
    }
    await runtime.LinkAsync(link, await runtime.PreviewAsync(link, default), default);
}
using var cancel = new CancellationTokenSource();
var loop = Task.Run(async () =>
{
    // The browser test cannot wait a minute for each heartbeat.
    while (!cancel.IsCancellationRequested)
    {
        await runtime.SyncAsync(default);
        await Task.Delay(TimeSpan.FromSeconds(2), cancel.Token).ContinueWith(_ => { }, TaskScheduler.Default);
    }
});
while (await Console.In.ReadLineAsync() is { } line && line != "quit")
{
}
await cancel.CancelAsync();
await loop;
await runtime.StopAsync(EventKind.ComputerStopping, TimeSpan.FromSeconds(3));
return 0;

internal sealed class ThisComputer : IComputer
{
    public ComputerInfo Info { get; } = new("TEST-PC", "Windows 11 24H2", "0.4.0");

    public DateTimeOffset BootTime { get; } = DateTimeOffset.UtcNow.AddMilliseconds(-Environment.TickCount64);
}

internal sealed class Unprotected : ISecretProtector
{
    public byte[] Protect(byte[] data) => data;

    public byte[] Unprotect(byte[] data) => data;
}
