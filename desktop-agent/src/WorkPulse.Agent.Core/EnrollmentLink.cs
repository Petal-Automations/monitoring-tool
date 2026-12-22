using System.Diagnostics.CodeAnalysis;

namespace WorkPulse.Agent.Core;

/// <summary>The link an administrator creates. It names the server and carries a one-time secret.</summary>
public sealed record EnrollmentLink(Uri Server, string Token)
{
    private const string Path = "/link-computer";
    private const string TokenPrefix = "#token=";

    public static bool TryParse(
        string? text,
        [NotNullWhen(true)] out EnrollmentLink? link,
        [NotNullWhen(false)] out string? problem)
    {
        link = null;
        problem = "This is not a link from WorkPulse. Copy the whole link and try again.";
        if (!Uri.TryCreate(text?.Trim(), UriKind.Absolute, out var uri)
            || uri.AbsolutePath != Path
            || uri.UserInfo.Length > 0
            || !uri.Fragment.StartsWith(TokenPrefix, StringComparison.Ordinal))
        {
            return false;
        }
        if (!IsAllowed(uri))
        {
            problem = "This link does not use a secure connection (https).";
            return false;
        }
        var token = uri.Fragment[TokenPrefix.Length..];
        if (token.Length < 40)
        {
            return false;
        }
        link = new EnrollmentLink(new Uri(uri.GetLeftPart(UriPartial.Authority)), token);
        problem = null;
        return true;
    }

    /// <summary>Plain http is accepted for a server on this same computer, which is a developer's.</summary>
    internal static bool IsAllowed(Uri server) =>
        server.Scheme == Uri.UriSchemeHttps || (server.Scheme == Uri.UriSchemeHttp && server.IsLoopback);
}
