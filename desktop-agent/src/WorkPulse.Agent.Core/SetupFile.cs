using System.Security.Cryptography;
using System.Text;

namespace WorkPulse.Agent.Core;

/// <summary>An installer from the web application carries the link for one computer behind its end.</summary>
public static class SetupFile
{
    // The server writes the same: backend/app/devices/installer.py.
    private const string Mark = "\nWORKPULSE-LINK:";
    private const int LongestEnd = 1024;

    /// <summary>The link in an installer, or null when it has none or cannot be read.</summary>
    public static string? ReadLink(string path)
    {
        try
        {
            using var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            var end = new byte[Math.Min(LongestEnd, file.Length)];
            file.Seek(-end.Length, SeekOrigin.End);
            file.ReadExactly(end);
            var text = Encoding.Latin1.GetString(end);
            var at = text.LastIndexOf(Mark, StringComparison.Ordinal);
            var link = at < 0 ? null : text[(at + Mark.Length)..];
            return EnrollmentLink.TryParse(link, out _, out _) ? link : null;
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException
            or ArgumentException or NotSupportedException)
        {
            return null;
        }
    }
}

/// <summary>
/// A link that waits until the employee has read the notice. It stays when they close the window, so that
/// they do not need the installer again.
/// </summary>
public sealed class WaitingLink(string directory, ISecretProtector protector)
{
    private readonly string _path = Path.Combine(directory, "link.dat");

    public void Save(string link) => AtomicFile.Write(_path, protector.Protect(Encoding.UTF8.GetBytes(link)));

    public string? Load()
    {
        try
        {
            return File.Exists(_path) ? Encoding.UTF8.GetString(protector.Unprotect(File.ReadAllBytes(_path))) : null;
        }
        catch (Exception exception) when (exception is CryptographicException or IOException
            or UnauthorizedAccessException)
        {
            return null;
        }
    }

    public void Delete() => File.Delete(_path);
}
