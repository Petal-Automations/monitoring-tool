using System.ComponentModel;

namespace WorkPulse.Agent.Windows;

/// <summary>
/// The list of what is recorded. It scrolls on a small screen, with the mouse or the keyboard, so that
/// the buttons below it can always be reached.
/// </summary>
internal sealed class NoticePanel : Panel
{
    private readonly Label _text = Theme.Text(width: 520);

    public NoticePanel()
    {
        AutoScroll = true;
        TabStop = true;
        AccessibleName = "What is recorded";
        Margin = _text.Margin;
        _text.Margin = Padding.Empty;
        SetStyle(ControlStyles.Selectable, true);
        Controls.Add(_text);
        _text.SizeChanged += (_, _) => Fit();
        Fit();
    }

    [DesignerSerializationVisibility(DesignerSerializationVisibility.Hidden)]
    public string Notice
    {
        get => _text.Text;
        set => _text.Text = value;
    }

    protected override bool IsInputKey(Keys keyData) =>
        keyData is Keys.Up or Keys.Down or Keys.PageUp or Keys.PageDown || base.IsInputKey(keyData);

    protected override void OnKeyDown(KeyEventArgs e)
    {
        var step = e.KeyCode switch
        {
            Keys.Up => -Font.Height,
            Keys.Down => Font.Height,
            Keys.PageUp => -ClientSize.Height,
            Keys.PageDown => ClientSize.Height,
            _ => 0,
        };
        if (step != 0)
        {
            AutoScrollPosition = new Point(0, step - AutoScrollPosition.Y);
            e.Handled = true;
        }
        base.OnKeyDown(e);
    }

    private void Fit()
    {
        var most = Screen.FromControl(this).WorkingArea.Height / 2;
        Size = new Size(
            _text.Width + SystemInformation.VerticalScrollBarWidth + 4, Math.Min(_text.Height, most));
    }
}
