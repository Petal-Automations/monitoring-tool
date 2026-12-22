using System.Runtime.InteropServices;
using WorkPulse.Agent.Core;

namespace WorkPulse.Agent.Windows;

/// <summary>
/// An invisible window that Windows tells about the end of the session. .NET has an event for this, but
/// it reports an update of the agent as a shutdown of the computer.
/// </summary>
internal sealed partial class SessionWatcher : NativeWindow
{
    private const int EndSession = 0x0016; // WM_ENDSESSION
    private const long CloseApplication = 0x1; // ENDSESSION_CLOSEAPP
    private const long SignOut = 0x80000000; // ENDSESSION_LOGOFF
    private const int NoRestartAfterReboot = 0x8; // RESTART_NO_REBOOT, sign-in starts the agent already

    private readonly Action<EventKind> _ended;

    public SessionWatcher(Action<EventKind> ended)
    {
        _ended = ended;
        CreateHandle(new CreateParams { Caption = "WorkPulse session" });
    }

    /// <summary>Lets the installer start the agent again after it has replaced the files.</summary>
    public static void RestartAfterUpdate(string arguments) =>
        Marshal.ThrowExceptionForHR(RegisterApplicationRestart(arguments, NoRestartAfterReboot));

    internal static EventKind Reason(long flags) =>
        (flags & CloseApplication) != 0 ? EventKind.AgentStopped
        : (flags & SignOut) != 0 ? EventKind.SessionEnding
        : EventKind.ComputerStopping;

    protected override void WndProc(ref Message m)
    {
        // Windows also sends this message, with zero, when the user cancels the shutdown.
        if (m.Msg == EndSession && m.WParam != IntPtr.Zero)
        {
            _ended(Reason(m.LParam.ToInt64()));
        }
        base.WndProc(ref m);
    }

    [LibraryImport("kernel32.dll", StringMarshalling = StringMarshalling.Utf16)]
    private static partial int RegisterApplicationRestart(string commandLine, int flags);
}
