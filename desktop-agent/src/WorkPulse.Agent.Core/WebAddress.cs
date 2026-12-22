using System.Text.RegularExpressions;

namespace WorkPulse.Agent.Core;

/// <summary>Reduces what an address bar shows to the domain. Everything else is dropped at once.</summary>
public static partial class WebAddress
{
    /// <summary>The domain, or null when the text is not surely the address of a website.</summary>
    public static string? DomainOf(string shown)
    {
        var match = Address().Match(shown);
        if (!match.Success)
        {
            return null;
        }
        var domain = match.Groups["domain"].Value.ToLowerInvariant().TrimEnd('.');
        return domain.Length <= 253 ? domain : null;
    }

    // Without a dot it could be a word that someone typed, and with an @ it could be an email address or
    // a password, so neither counts. Browsers show their own pages as edge:// or chrome://.
    [GeneratedRegex(
        @"^(https?://)?(?<domain>([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{1,63}\.?)(:\d{1,5})?([/?#][^\s]*)?$",
        RegexOptions.IgnoreCase | RegexOptions.ExplicitCapture | RegexOptions.CultureInvariant,
        matchTimeoutMilliseconds: 100)]
    private static partial Regex Address();
}
