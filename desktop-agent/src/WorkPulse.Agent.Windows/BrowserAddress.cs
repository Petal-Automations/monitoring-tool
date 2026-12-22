using System.Runtime.InteropServices;
using System.Windows.Automation;
using WorkPulse.Agent.Core;

namespace WorkPulse.Agent.Windows;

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

    // Searching a window costs the browser some work, so a window without a result is left alone a while.
    private const int SearchPause = 60_000;

    private nint _window;
    private long _searchAgainAt;
    private AutomationElement? _addressBar;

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
            // While someone types there, it holds what they type and not where they are.
            return _addressBar is null || _addressBar.Current.HasKeyboardFocus
                || !_addressBar.TryGetCurrentPattern(ValuePattern.Pattern, out var value)
                ? null
                : WebAddress.DomainOf(((ValuePattern)value).Current.Value);
        }
        catch (Exception exception) when (exception is ElementNotAvailableException or COMException
            or InvalidOperationException or TimeoutException)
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

    private static bool IsPrivate(string name) =>
        PrivateWords.Any(word => name.Contains(word, StringComparison.OrdinalIgnoreCase));
}
