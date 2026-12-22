using System.Diagnostics;
using WorkPulse.Agent.Core;

namespace WorkPulse.Agent.Windows;

/// <summary>Shows the employee whether recording is on, for whom, and what it covers.</summary>
internal sealed class StatusForm : Form
{
    private readonly Label _title = Theme.Text(font: Theme.Heading, width: 368);
    private readonly Label _detail = Theme.Text(width: 368);
    private readonly FlowLayoutPanel _banner;
    private readonly NoticePanel _notice = new();
    private readonly Label _contact = Theme.Text(color: Theme.Muted);
    private readonly Button _link = Theme.Button("Link this computer…", primary: true);
    private readonly Button _break = Theme.Button("Start a break", primary: true);
    private readonly Button _read = Theme.Button("Read and decide…", primary: true);
    private readonly Button _myPage = Theme.Button("Open my page");
    private AgentStatus _status = new(ConnectionState.NotLinked);

    public StatusForm(string version)
    {
        var about = Updater.IsBuiltIn
            ? $"Version {version}. New versions are installed by themselves when the computer starts."
            : $"Version {version}";
        var column = Theme.Prepare(this, "WorkPulse");
        _banner = new FlowLayoutPanel
        {
            FlowDirection = FlowDirection.TopDown,
            WrapContents = false,
            AutoSize = true,
            MinimumSize = new Size(400, 0),
            Padding = new Padding(16, 12, 16, 6),
            Margin = new Padding(0, 0, 0, 16),
        };
        _banner.Controls.AddRange([_title, _detail]);
        var buttons = new FlowLayoutPanel { AutoSize = true, Margin = Padding.Empty };
        var close = Theme.Button("Close");
        close.Click += (_, _) => Hide();
        buttons.Controls.AddRange([_link, _read, _break, _myPage, close]);
        CancelButton = close;
        column.Controls.AddRange(
            [_banner, _notice, _contact, Theme.Text(about, color: Theme.Muted), buttons]);

        _link.Click += (_, _) => LinkRequested?.Invoke(this, EventArgs.Empty);
        _break.Click += (_, _) => BreakRequested?.Invoke(this, EventArgs.Empty);
        _read.Click += (_, _) => NoticeRequested?.Invoke(this, EventArgs.Empty);
        _myPage.Click += (_, _) => OpenMyPage();
        Display(_status);
    }

    public event EventHandler? LinkRequested;

    public event EventHandler? BreakRequested;

    public event EventHandler? NoticeRequested;

    public void Display(AgentStatus status)
    {
        _status = status;
        SuspendLayout();
        var (title, good) = Theme.Describe(status);
        _title.Text = title;
        _title.ForeColor = good ? Theme.Brand : Theme.Warning;
        _banner.BackColor = good ? Theme.BrandSoft : Theme.WarningSoft;
        _detail.Text = Detail(status);
        _notice.Notice = status.Notice is { } notice
            ? $"{notice.OrganizationName} records this about {notice.EmployeeName}:"
                + Environment.NewLine + Environment.NewLine + Theme.Bullets(AcceptedLines(status, notice))
            : "Nothing is recorded until this computer is linked. Your administrator gives you a link for that.";
        _contact.Text = status.Notice?.PrivacyContactEmail is { } email
            ? $"Questions about monitoring: {email}"
            : "";
        _contact.Visible = _contact.Text.Length > 0;
        _link.Visible = status.State is ConnectionState.NotLinked or ConnectionState.Rejected;
        _read.Visible = status.Activity == ActivityState.NoticeNotAccepted;
        _break.Visible = status.Activity is ActivityState.Recording or ActivityState.OnBreak;
        _break.Text = Theme.BreakAction(status);
        _myPage.Visible = status.Server is not null;
        ResumeLayout(performLayout: true);
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        // Closing the window does not stop the agent. The icon stays, and its menu has "Quit".
        if (e.CloseReason == CloseReason.UserClosing)
        {
            e.Cancel = true;
            Hide();
        }
        base.OnFormClosing(e);
    }

    /// <summary>What is recorded now. A changed notice only counts after it was accepted.</summary>
    private static IReadOnlyList<string> AcceptedLines(AgentStatus status, EnrollmentPreview notice) =>
        status.Policy is { Accepted: true } policy ? policy.DataCollected : notice.DataCollected;

    private static string? Explain(ActivityState activity) => activity switch
    {
        ActivityState.NoticeNotAccepted =>
            "Your organization changed what is recorded. Your activity is not recorded until you accept that.",
        ActivityState.OutsideHours => "Your organization records nothing at this time, for example because these are not your working hours.",
        ActivityState.OnBreak => "Only the length of your break is recorded.",
        _ => null,
    };

    private static string Detail(AgentStatus status)
    {
        var parts = new List<string>();
        if (Explain(status.Activity) is { } explanation)
        {
            parts.Add(explanation);
        }
        if (status.Problem is not null)
        {
            parts.Add(status.Problem);
        }
        if (status.LastPicture is { } picture)
        {
            parts.Add($"Last picture of your screens: {picture.ToLocalTime():t}.");
        }
        if (status.LastContact is { } contact)
        {
            parts.Add($"Last contact with the server: {contact.ToLocalTime():t}.");
        }
        if (status.PendingEvents > 0)
        {
            parts.Add($"{status.PendingEvents} saved on this computer until the connection returns.");
        }
        return parts.Count > 0
            ? string.Join(Environment.NewLine, parts)
            : status.State == ConnectionState.NotLinked ? "This computer is not linked." : "Contacting the server.";
    }

    private void OpenMyPage()
    {
        var page = new Uri(_status.Server!, "/app/me").AbsoluteUri;
        using var browser = Process.Start(new ProcessStartInfo(page) { UseShellExecute = true });
    }
}
