using WorkPulse.Agent.Core;

namespace WorkPulse.Agent.Windows;

/// <summary>Shows a changed notice. Activity is recorded only after the employee accepts it here.</summary>
internal sealed class NoticeForm : Form
{
    private readonly AgentRuntime _runtime;
    private readonly DevicePolicy _policy;
    private readonly CancellationTokenSource _cancel = new();
    private readonly Label _problem = Theme.Text(color: Theme.Warning);
    private readonly Button _accept = Theme.Button("I understand, continue", primary: true);

    public NoticeForm(AgentRuntime runtime, EnrollmentPreview organization, DevicePolicy policy)
    {
        _runtime = runtime;
        _policy = policy;
        var column = Theme.Prepare(this, "What is recorded has changed");
        var later = Theme.Button("Not now");
        later.Click += (_, _) => Close();
        _accept.Click += async (_, _) => await AcceptAsync();
        var buttons = new FlowLayoutPanel { AutoSize = true, Margin = Padding.Empty };
        buttons.Controls.AddRange([_accept, later]);
        var contact = organization.PrivacyContactEmail is { } email ? $" Questions about monitoring: {email}" : "";
        column.Controls.AddRange(
        [
            Theme.Text($"{organization.OrganizationName} changed what is recorded", Theme.Heading),
            new NoticePanel
            {
                Notice = "From now on, the agent records:" + Environment.NewLine + Environment.NewLine
                    + Theme.Bullets(policy.DataCollected),
            },
            Theme.Text("Until you accept this, your activity is not recorded, and your organization can see that."
                + contact),
            _problem,
            buttons,
        ]);
        _problem.Visible = false;
        CancelButton = later;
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

    private async Task AcceptAsync()
    {
        _accept.Enabled = false;
        try
        {
            await _runtime.AcceptNoticeAsync(_policy, _cancel.Token);
            Close();
        }
        catch (OperationCanceledException)
        {
            // The window was closed.
        }
        catch (Exception exception) when (exception is ApiRefusedException or ApiUnreachableException)
        {
            _problem.Text = exception.Message;
            _problem.Visible = true;
        }
        finally
        {
            if (!IsDisposed)
            {
                _accept.Enabled = true;
            }
        }
    }
}
