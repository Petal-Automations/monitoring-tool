using WorkPulse.Agent.Core;

namespace WorkPulse.Agent.Windows;

/// <summary>Two steps: enter the link, then read what will be recorded and agree to it.</summary>
internal sealed class LinkForm : Form
{
    private readonly AgentRuntime _runtime;
    private readonly CancellationTokenSource _cancel = new();
    private readonly Label _intro = Theme.Text(
        "Paste the link that your administrator gave you. You then see what will be recorded, before anything starts.");
    private readonly TextBox _input = new()
    {
        Width = 400,
        AccessibleName = "Link from your administrator",
        Margin = new Padding(0, 0, 0, 8),
    };
    private readonly Label _notice = Theme.Text();
    private readonly Label _problem = Theme.Text(color: Theme.Warning);
    private readonly Button _next = Theme.Button("Continue", primary: true);
    private EnrollmentLink? _link;
    private EnrollmentPreview? _preview;

    public LinkForm(AgentRuntime runtime)
    {
        _runtime = runtime;
        var column = Theme.Prepare(this, "Link this computer");
        StartPosition = FormStartPosition.CenterParent;
        var buttons = new FlowLayoutPanel { AutoSize = true, Margin = Padding.Empty };
        var cancel = Theme.Button("Cancel");
        cancel.Click += (_, _) => Close();
        buttons.Controls.AddRange([_next, cancel]);
        column.Controls.AddRange([_intro, _input, _notice, _problem, buttons]);
        _notice.Visible = _problem.Visible = false;
        AcceptButton = _next;
        CancelButton = cancel;
        _next.Click += async (_, _) => await ContinueAsync();
    }

    /// <summary>The second step. The employee agrees by pressing the button that says so.</summary>
    internal void ShowNotice(EnrollmentPreview preview)
    {
        _preview = preview;
        _input.Visible = false;
        _intro.Font = Theme.Heading;
        _intro.Text = $"{preview.OrganizationName} wants to link this computer to {preview.EmployeeName}";
        var contact = preview.PrivacyContactEmail is { } email
            ? $"{Environment.NewLine}{Environment.NewLine}Questions about monitoring: {email}"
            : "";
        _notice.Text = "While the agent runs, it records:" + Environment.NewLine + Environment.NewLine
            + Theme.Bullets(preview.DataCollected) + Environment.NewLine + Environment.NewLine
            + "It does not record what you type, your screen, camera or microphone. "
            + "The WorkPulse icon next to the clock shows that the agent is running."
            + contact;
        _notice.Visible = true;
        _next.Text = "I understand, link this computer";
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        _cancel.Cancel();
        base.OnFormClosed(e);
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            _cancel.Dispose();
        }
        base.Dispose(disposing);
    }

    private async Task ContinueAsync()
    {
        _problem.Visible = false;
        if (_link is null || _preview is null)
        {
            if (!EnrollmentLink.TryParse(_input.Text, out _link, out var problem))
            {
                ShowProblem(problem);
                return;
            }
        }
        _next.Enabled = _input.Enabled = false;
        try
        {
            if (_preview is null)
            {
                ShowNotice(await _runtime.PreviewAsync(_link, _cancel.Token));
            }
            else
            {
                await _runtime.LinkAsync(_link, _preview, _cancel.Token);
                Close();
            }
        }
        catch (OperationCanceledException)
        {
            // The window was closed.
        }
        catch (Exception exception) when (exception is ApiRefusedException or ApiUnreachableException
            or IOException or UnauthorizedAccessException)
        {
            ShowProblem(exception.Message);
        }
        finally
        {
            if (!IsDisposed)
            {
                _next.Enabled = _input.Enabled = true;
            }
        }
    }

    private void ShowProblem(string problem)
    {
        _problem.Text = problem;
        _problem.Visible = true;
    }
}
