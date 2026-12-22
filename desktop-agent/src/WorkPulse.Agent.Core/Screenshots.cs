using System.Globalization;
using System.Security.Cryptography;
using System.Text.Json;

namespace WorkPulse.Agent.Core;

/// <summary>What can be seen on the screens: the windows that are open and not minimized.</summary>
/// <param name="Programs">File names of their programs, such as excel.exe.</param>
/// <param name="Websites">Domains that browsers show. Only filled when it was asked for.</param>
/// <param name="PrivateWindow">A private browsing window, or one that cannot be told from it.</param>
/// <param name="UnknownProgram">A window whose program Windows does not name.</param>
/// <param name="UnknownWebsite">A browser window whose address cannot be read.</param>
public sealed record ScreenContent(
    IReadOnlyCollection<string> Programs,
    IReadOnlyCollection<string> Websites,
    bool PrivateWindow = false,
    bool UnknownProgram = false,
    bool UnknownWebsite = false);

/// <summary>A JPEG of all screens.</summary>
public sealed record ScreenPicture(byte[] Jpeg, int Width, int Height);

public interface IScreen
{
    ScreenContent Look(bool websites);

    /// <summary>Take one picture, or return null when the operating system does not allow it now.</summary>
    ScreenPicture? Take();
}

/// <summary>What is known about a picture that waits on this computer.</summary>
public sealed record PictureInfo(Guid Id, DateTimeOffset TakenAt, string? Program, int Width, int Height);

/// <summary>Pictures that the server does not have yet. Each one is a separately encrypted file.</summary>
public sealed class PictureStore
{
    public const int Capacity = 1000;
    public const long CapacityBytes = 500_000_000;

    /// <summary>The disk belongs to the employee's work, so the agent leaves this much alone.</summary>
    public const long KeepFree = 1_000_000_000;

    private const string Extension = ".picture";

    private readonly Lock _gate = new();
    private readonly string _directory;
    private readonly byte[] _key;
    private readonly List<(string Path, DateTimeOffset TakenAt, long Size)> _files = [];

    public PictureStore(string directory, byte[] key)
    {
        _directory = Path.Combine(directory, "pictures");
        _key = key;
        if (!Directory.Exists(_directory))
        {
            return;
        }
        foreach (var path in Directory.GetFiles(_directory).Order(StringComparer.Ordinal))
        {
            // The name starts with the time. Anything else is half of a file that a crash cut off.
            var name = Path.GetFileNameWithoutExtension(path).Split('-')[0];
            if (Path.GetExtension(path) == Extension
                && long.TryParse(name, NumberStyles.None, CultureInfo.InvariantCulture, out var time))
            {
                _files.Add((path, DateTimeOffset.FromUnixTimeMilliseconds(time), new FileInfo(path).Length));
            }
            else
            {
                File.Delete(path);
            }
        }
    }

    public int Count
    {
        get
        {
            lock (_gate)
            {
                return _files.Count;
            }
        }
    }

    /// <summary>Keep a picture. Returns how many of the oldest ones had to go to make room.</summary>
    public int Add(PictureInfo info, byte[] jpeg)
    {
        var header = JsonSerializer.SerializeToUtf8Bytes(info, Json.Options);
        var closed = Sealed.Close(_key, [.. BitConverter.GetBytes(header.Length), .. header, .. jpeg]);
        lock (_gate)
        {
            var dropped = 0;
            while (_files.Count > 0
                && (_files.Count >= Capacity || _files.Sum(file => file.Size) + closed.Length > CapacityBytes))
            {
                RemoveAt(0);
                dropped++;
            }
            var time = info.TakenAt.ToUnixTimeMilliseconds().ToString("D15", CultureInfo.InvariantCulture);
            var path = Path.Combine(_directory, $"{time}-{info.Id:N}{Extension}");
            AtomicFile.Write(path, closed);
            _files.Add((path, info.TakenAt, closed.Length));
            return dropped;
        }
    }

    /// <summary>The files of the oldest pictures.</summary>
    public IReadOnlyList<string> Peek(int count)
    {
        lock (_gate)
        {
            return _files.Take(count).Select(file => file.Path).ToList();
        }
    }

    /// <summary>Open one picture, or return null when it is damaged.</summary>
    public (PictureInfo Info, byte[] Jpeg)? Read(string path)
    {
        try
        {
            var plain = Sealed.Open(_key, File.ReadAllBytes(path));
            var start = sizeof(int) + BitConverter.ToInt32(plain);
            var info = JsonSerializer.Deserialize<PictureInfo>(plain.AsSpan(sizeof(int)..start), Json.Options);
            return info is null ? null : (info, plain[start..]);
        }
        catch (Exception exception) when (exception is CryptographicException or JsonException
            or FileNotFoundException)
        {
            return null;
        }
    }

    public void Remove(string path)
    {
        lock (_gate)
        {
            var index = _files.FindIndex(file => file.Path == path);
            if (index >= 0)
            {
                RemoveAt(index);
            }
        }
    }

    /// <summary>Delete pictures that the server would have deleted by now.</summary>
    public void RemoveTakenBefore(DateTimeOffset limit)
    {
        lock (_gate)
        {
            for (var i = _files.Count - 1; i >= 0; i--)
            {
                if (_files[i].TakenAt < limit)
                {
                    RemoveAt(i);
                }
            }
        }
    }

    public void Delete()
    {
        lock (_gate)
        {
            _files.Clear();
            if (Directory.Exists(_directory))
            {
                Directory.Delete(_directory, recursive: true);
            }
        }
    }

    private void RemoveAt(int index)
    {
        File.Delete(_files[index].Path);
        _files.RemoveAt(index);
    }
}
