using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace WorkPulse.Agent.Core;

/// <summary>
/// Events that the server has not confirmed yet. Each one is a separately encrypted line in a file, so
/// adding an event costs one short write, and a line cut off by a crash damages only itself.
/// </summary>
public sealed class EventOutbox
{
    public const int DefaultCapacity = 50_000;

    private const int NonceSize = 12;
    private const int TagSize = 16;

    private readonly Lock _gate = new();
    private readonly string _path;
    private readonly byte[] _key;
    private readonly int _capacity;
    private readonly List<Recorded> _events = [];

    /// <summary>Opens the queue. <see cref="Damaged"/> counts lines that could not be read.</summary>
    public EventOutbox(string directory, byte[] key, int capacity = DefaultCapacity)
    {
        _path = Path.Combine(directory, "queue.dat");
        _key = key;
        _capacity = capacity;
        if (!File.Exists(_path))
        {
            return;
        }
        foreach (var line in File.ReadLines(_path))
        {
            if (Decrypt(line) is { } item)
            {
                _events.Add(item);
            }
            else
            {
                Damaged++;
            }
        }
        if (Damaged > 0)
        {
            Rewrite();
        }
    }

    public int Damaged { get; }

    public int Count
    {
        get
        {
            lock (_gate)
            {
                return _events.Count;
            }
        }
    }

    /// <summary>Add an event. Returns how many of the oldest events had to go to make room.</summary>
    public int Add(Recorded item)
    {
        lock (_gate)
        {
            _events.Add(item);
            var excess = _events.Count - _capacity;
            if (excess > 0)
            {
                // Drop a tenth at once, so that a full queue does not rewrite the file every time.
                excess = Math.Min(excess + (_capacity / 10), _events.Count - 1);
                _events.RemoveRange(0, excess);
                Rewrite();
                return excess;
            }
            Directory.CreateDirectory(Path.GetDirectoryName(_path)!);
            using var stream = new FileStream(_path, FileMode.Append, FileAccess.Write, FileShare.Read);
            stream.Write(Encoding.ASCII.GetBytes(Encrypt(item) + "\n"));
            stream.Flush(flushToDisk: true);
            return 0;
        }
    }

    public IReadOnlyList<Recorded> Peek(int count)
    {
        lock (_gate)
        {
            return _events.Take(count).ToList();
        }
    }

    public void Remove(IEnumerable<Recorded> confirmed)
    {
        lock (_gate)
        {
            var ids = confirmed.Select(item => item.Id).ToHashSet();
            _events.RemoveAll(item => ids.Contains(item.Id));
            Rewrite();
        }
    }

    public void Delete()
    {
        lock (_gate)
        {
            _events.Clear();
            File.Delete(_path);
        }
    }

    private void Rewrite()
    {
        var text = new StringBuilder();
        foreach (var item in _events)
        {
            text.Append(Encrypt(item)).Append('\n');
        }
        AtomicFile.Write(_path, Encoding.ASCII.GetBytes(text.ToString()));
    }

    private string Encrypt(Recorded item)
    {
        var plain = JsonSerializer.SerializeToUtf8Bytes<Recorded>(item, Json.Options);
        var sealedBytes = new byte[NonceSize + TagSize + plain.Length];
        var nonce = sealedBytes.AsSpan(0, NonceSize);
        RandomNumberGenerator.Fill(nonce);
        using var aes = new AesGcm(_key, TagSize);
        aes.Encrypt(
            nonce,
            plain,
            sealedBytes.AsSpan(NonceSize + TagSize),
            sealedBytes.AsSpan(NonceSize, TagSize));
        return Convert.ToBase64String(sealedBytes);
    }

    private Recorded? Decrypt(string line)
    {
        try
        {
            var sealedBytes = Convert.FromBase64String(line);
            if (sealedBytes.Length < NonceSize + TagSize)
            {
                return null;
            }
            var plain = new byte[sealedBytes.Length - NonceSize - TagSize];
            using var aes = new AesGcm(_key, TagSize);
            aes.Decrypt(
                sealedBytes.AsSpan(0, NonceSize),
                sealedBytes.AsSpan(NonceSize + TagSize),
                sealedBytes.AsSpan(NonceSize, TagSize),
                plain);
            return JsonSerializer.Deserialize<Recorded>(plain, Json.Options);
        }
        catch (Exception exception) when (exception is FormatException or CryptographicException or JsonException
            or NotSupportedException)
        {
            return null;
        }
    }
}
