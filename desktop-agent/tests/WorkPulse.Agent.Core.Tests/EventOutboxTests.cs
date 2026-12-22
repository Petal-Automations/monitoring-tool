using System.Security.Cryptography;

namespace WorkPulse.Agent.Core.Tests;

public sealed class EventOutboxTests : IDisposable
{
    private readonly string _folder = Directory.CreateTempSubdirectory("workpulse-").FullName;
    private readonly byte[] _key = RandomNumberGenerator.GetBytes(32);

    private string FilePath => Path.Combine(_folder, "queue.dat");

    public void Dispose() => Directory.Delete(_folder, recursive: true);

    [Fact]
    public void Survives_a_restart_in_order()
    {
        var events = Fill(new EventOutbox(_folder, _key), 5);
        var reopened = new EventOutbox(_folder, _key);
        Assert.Equal(events, reopened.Peek(10));
        reopened.Remove(events[..2]);
        Assert.Equal(events[2..], new EventOutbox(_folder, _key).Peek(10));
    }

    [Fact]
    public void A_line_cut_off_by_a_crash_costs_only_itself()
    {
        var events = Fill(new EventOutbox(_folder, _key), 3);
        File.WriteAllText(FilePath, File.ReadAllText(FilePath)[..^20]);

        var reopened = new EventOutbox(_folder, _key);
        Assert.Equal(1, reopened.Damaged);
        Assert.Equal(events[..2], reopened.Peek(10));
        var added = Fill(reopened, 1);
        var again = new EventOutbox(_folder, _key);
        Assert.Equal(0, again.Damaged);
        Assert.Equal([.. events[..2], .. added], again.Peek(10));
    }

    [Fact]
    public void Changed_or_foreign_lines_are_refused()
    {
        Fill(new EventOutbox(_folder, _key), 1);
        var other = new EventOutbox(_folder, RandomNumberGenerator.GetBytes(32));
        Assert.Equal((1, 0), (other.Damaged, other.Count));
    }

    [Fact]
    public void A_full_outbox_drops_the_oldest_and_says_how_many()
    {
        var outbox = new EventOutbox(_folder, _key, capacity: 20);
        var events = Fill(outbox, 20);
        var newest = NewEvent();
        Assert.Equal(3, outbox.Add(newest));
        Assert.Equal([.. events[3..], newest], outbox.Peek(100));
        Assert.Equal(outbox.Peek(100), new EventOutbox(_folder, _key).Peek(100));
    }

    [Fact]
    public void Keeps_every_kind_of_record()
    {
        var now = DateTimeOffset.UtcNow;
        Recorded[] items =
        [
            NewEvent(),
            new ActivitySpan(Guid.NewGuid(), ActivityKind.Idle, now, now.AddMinutes(5)),
            new UsageSpan(Guid.NewGuid(), UsageKind.Website, "example.com", now, now.AddMinutes(5)),
        ];
        var outbox = new EventOutbox(_folder, _key);
        Assert.All(items, item => Assert.Equal(0, outbox.Add(item)));
        Assert.Equal(items, new EventOutbox(_folder, _key).Peek(10));
    }

    private static AgentEvent NewEvent() => new(Guid.NewGuid(), EventKind.AgentStarted, DateTimeOffset.UtcNow);

    private static Recorded[] Fill(EventOutbox outbox, int count)
    {
        var events = Enumerable.Range(0, count).Select(Recorded (_) => NewEvent()).ToArray();
        foreach (var item in events)
        {
            Assert.Equal(0, outbox.Add(item));
        }
        return events;
    }
}
