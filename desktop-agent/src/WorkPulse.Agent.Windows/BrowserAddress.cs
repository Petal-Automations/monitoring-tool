using System.Runtime.InteropServices;
using System.Windows.Automation;
using WorkPulse.Agent.Core;

namespace WorkPulse.Agent.Windows;

internal enum PageKind
{
    /// <summary>Not a browser.</summary>
    None,
    Ordinary,

    /// <summary>A private window, or a browser window that cannot be told from one.</summary>
    PrivateOrUnknown,
}

/// <summary>
/// Reads the domain from the address bar of Edge or Chrome, through the interface that screen readers use.
/// When it is not certain that a window is an ordinary one, it reads nothing.
/// </summary>
internal sealed class BrowserAddress
{
    // Private windows can only be recognized by a word, and that word depends on the language of the
    // browser. The name of the address bar proves that the language is English. In any other language the
    // agent finds no address bar, and records no website.
    private const string AddressBarName = "Address and search bar";

    private static readonly string[] Browsers = ["msedge.exe", "chrome.exe"];
    private static readonly string[] PrivateWords = ["InPrivate", "Incognito", "Guest"];

    // Browsers whose private windows the agent cannot recognize.
    private static readonly string[] OtherBrowsers =
    [
        "arc.exe", "brave.exe", "browser.exe", "chromium.exe", "comet.exe", "duckduckgo.exe", "iexplore.exe",
        "librewolf.exe", "maxthon.exe", "opera.exe", "palemoon.exe", "vivaldi.exe", "waterfox.exe", "zen.exe",
    ];

    // Searching a window costs the browser some work, so a window without a result is left alone a while.
    private const int SearchPause = 60_000;

    private nint _window;
    private long _searchAgainAt;
    private AutomationElement? _addressBar;
    private readonly Dictionary<nint, AutomationElement> _addressBars = [];

    /// <summary>
    /// What kind of page any window shows, also one that is not in front. In doubt it counts as private.
    /// </summary>
    public (PageKind Kind, string? Domain) Inspect(nint window, string program)
    {
        if (OtherBrowsers.Contains(program))
        {
            return (PageKind.PrivateOrUnknown, null);
        }
        try
        {
            if (program == "firefox.exe")
            {
                return (IsOrdinaryFirefox(AutomationElement.FromHandle(window).Current.Name)
                    ? PageKind.Ordinary : PageKind.PrivateOrUnknown, null);
            }
            if (!Browsers.Contains(program))
            {
                return (PageKind.None, null);
            }
            if (!_addressBars.TryGetValue(window, out var bar))
            {
                if (FindAddressBar(AutomationElement.FromHandle(window)) is not { } found)
                {
                    return (PageKind.PrivateOrUnknown, null);
                }
                _addressBars[window] = bar = found;
            }
            return (PageKind.Ordinary, DomainShownIn(bar));
        }
        catch (Exception exception) when (IsWindowGone(exception))
        {
            _addressBars.Remove(window);
            return (PageKind.PrivateOrUnknown, null);
        }
    }

    /// <summary>
    /// Firefox adds its name after a dash, and more words around the name in a private window, in every
    /// language.
    /// </summary>
    internal static bool IsOrdinaryFirefox(string title) =>
        title == "Mozilla Firefox" || title.EndsWith(" \u2014 Mozilla Firefox", StringComparison.Ordinal);

    /// <summary>The domain in front, or null for anything else, such as a private window.</summary>
    public string? DomainIn(nint window, string program)
    {
        if (!Browsers.Contains(program))
        {
            return null;
        }
        try
        {
            if (window != _window || (_addressBar is null && Environment.TickCount64 >= _searchAgainAt))
            {
                _window = window;
                _searchAgainAt = Environment.TickCount64 + SearchPause;
                _addressBar = FindAddressBar(AutomationElement.FromHandle(window));
            }
            return _addressBar is null ? null : DomainShownIn(_addressBar);
        }
        catch (Exception exception) when (IsWindowGone(exception))
        {
            // The window closed or changed just now. The next look starts again.
            _window = 0;
            return null;
        }
    }

    /// <summary>The address bar of an ordinary window, or null.</summary>
    internal static AutomationElement? FindAddressBar(AutomationElement window)
    {
        if (IsPrivate(window.Current.Name))
        {
            return null;
        }
        var bar = window.FindFirst(TreeScope.Descendants, new AndCondition(
            new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Edit),
            new PropertyCondition(AutomationElement.NameProperty, AddressBarName)));
        // The browser also shows the word on a button in the same bar.
        for (var parent = bar; parent is not null && parent != window;)
        {
            parent = TreeWalker.ControlViewWalker.GetParent(parent);
            if (parent is null || parent == window)
            {
                break;
            }
            var buttons = parent.FindAll(
                TreeScope.Children,
                new OrCondition(
                    new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Button),
                    new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.MenuItem)));
            if (buttons.Cast<AutomationElement>().Any(button => IsPrivate(button.Current.Name)))
            {
                return null;
            }
        }
        return bar;
    }

    private static string? DomainShownIn(AutomationElement bar)
    {
        // While someone types there, it holds what they type and not where they are.
        return bar.Current.HasKeyboardFocus || !bar.TryGetCurrentPattern(ValuePattern.Pattern, out var value)
            ? null
            : WebAddress.DomainOf(((ValuePattern)value).Current.Value);
    }

    private static bool IsWindowGone(Exception exception) => exception is ElementNotAvailableException
        or COMException or InvalidOperationException or TimeoutException;

    private static bool IsPrivate(string name) =>
        PrivateWords.Any(word => name.Contains(word, StringComparison.OrdinalIgnoreCase));
}
