using System.Security.Cryptography;
using System.Text.Json;

namespace WorkPulse.Agent.Core;

/// <summary>Encrypts small secrets with a key that the operating system keeps for this user.</summary>
public interface ISecretProtector
{
    byte[] Protect(byte[] data);

    /// <exception cref="CryptographicException">The data is damaged or belongs to another user.</exception>
    byte[] Unprotect(byte[] data);
}

/// <summary>What the agent keeps between runs. A linked agent always has all of it.</summary>
public sealed record AgentState(
    Uri Server,
    Guid DeviceId,
    string Credential,
    EnrollmentPreview Notice,
    byte[] QueueKey)
{
    public DateTimeOffset? LastBoot { get; init; }

    /// <summary>Set while the agent runs, and cleared by an orderly stop.</summary>
    public DateTimeOffset? LastAlive { get; init; }

    public int LostEvents { get; init; }

    /// <summary>The last policy from the server. It also applies while there is no connection.</summary>
    public DevicePolicy? Policy { get; init; }

    public string? PolicyVersion { get; init; }

    // The generated ToString would print the credential, for example in a log.
    public override string ToString() => $"AgentState {{ DeviceId = {DeviceId} }}";
}

public sealed class StateFile(string directory, ISecretProtector protector)
{
    private readonly string _path = Path.Combine(directory, "agent.dat");

    /// <summary>The saved state, or null when this computer is not linked.</summary>
    /// <exception cref="CryptographicException">The file cannot be decrypted.</exception>
    /// <exception cref="JsonException">The file was decrypted but does not hold a state.</exception>
    public AgentState? Load()
    {
        if (!File.Exists(_path))
        {
            return null;
        }
        var plain = protector.Unprotect(File.ReadAllBytes(_path));
        return JsonSerializer.Deserialize<AgentState>(plain, Json.Options);
    }

    public void Save(AgentState state) =>
        AtomicFile.Write(_path, protector.Protect(JsonSerializer.SerializeToUtf8Bytes(state, Json.Options)));

    public void Delete() => File.Delete(_path);
}

internal static class AtomicFile
{
    /// <summary>Replace a file completely or not at all, also when the power fails halfway.</summary>
    public static void Write(string path, byte[] content)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        var temporary = path + ".new";
        using (var stream = new FileStream(temporary, FileMode.Create, FileAccess.Write, FileShare.None))
        {
            stream.Write(content);
            stream.Flush(flushToDisk: true);
        }
        File.Move(temporary, path, overwrite: true);
    }
}
