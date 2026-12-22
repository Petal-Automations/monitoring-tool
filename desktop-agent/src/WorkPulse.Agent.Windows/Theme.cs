using System.Reflection;
using WorkPulse.Agent.Core;

namespace WorkPulse.Agent.Windows;

/// <summary>Colors, fonts and wording shared by the windows. The colors match the website.</summary>
internal static class Theme
{
    public static readonly Color Brand = Color.FromArgb(0x0E, 0x5A, 0x6B);
    public static readonly Color BrandSoft = Color.FromArgb(0xDC, 0xEC, 0xEF);
    public static readonly Color Warning = Color.FromArgb(0x9A, 0x4B, 0x00);
    public static readonly Color WarningSoft = Color.FromArgb(0xFD, 0xF0, 0xDF);
    public static readonly Color Muted = Color.FromArgb(0x52, 0x63, 0x6A);

    public static readonly Font Body = new("Segoe UI", 9.75f);
    public static readonly Font Heading = new("Segoe UI Semibold", 13f);

    public static Icon AppIcon { get; } = new(
        Assembly.GetExecutingAssembly().GetManifestResourceStream("workpulse.ico")!, SystemInformation.SmallIconSize);

    /// <summary>The same icon with a red dot, for the moment after a picture of the screens.</summary>
    public static Icon PictureIcon { get; } = WithDot(AppIcon);

    public static (string Title, bool Good) Describe(AgentStatus status) => status.State switch
    {
        ConnectionState.Connected or ConnectionState.Connecting or ConnectionState.Disconnected
            when status.Activity == ActivityState.NoticeNotAccepted => ("Read what has changed", false),
        ConnectionState.Connected or ConnectionState.Connecting
            when status.Activity == ActivityState.OnBreak => ("You are on a break", true),
        ConnectionState.Connected or ConnectionState.Connecting
            when status.Activity == ActivityState.OutsideHours => ("Activity is not recorded now", true),
        ConnectionState.Connected => ("Recording is on", true),
        ConnectionState.Connecting => ("Recording is on, connecting", true),
        ConnectionState.Disconnected => ("Recording is on, not connected", false),
        ConnectionState.Rejected => ("This computer must be linked again", false),
        _ => ("Recording is off", status.Problem is null),
    };

    public static string BreakAction(AgentStatus status) =>
        status.Activity == ActivityState.OnBreak ? "End the break" : "Start a break";

    private static Icon WithDot(Icon icon)
    {
        using var picture = icon.ToBitmap();
        using (var graphics = Graphics.FromImage(picture))
        {
            graphics.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
            var size = picture.Width * 0.6f;
            var place = new RectangleF(picture.Width - size, picture.Height - size, size - 1, size - 1);
            graphics.FillEllipse(Brushes.White, place);
            place.Inflate(-size / 8, -size / 8);
            graphics.FillEllipse(Brushes.Red, place);
        }
        // Lives as long as the program, so its handle is never destroyed.
        return Icon.FromHandle(picture.GetHicon());
    }

    /// <summary>Text that wraps at the given width and grows downwards.</summary>
    public static Label Text(string text = "", Font? font = null, Color? color = null, int width = 400) => new()
    {
        Text = text,
        Font = font ?? Body,
        ForeColor = color ?? SystemColors.ControlText,
        AutoSize = true,
        MaximumSize = new Size(width, 0),
        Margin = new Padding(0, 0, 0, 8),
        UseMnemonic = false,
    };

    public static Button Button(string text, bool primary = false)
    {
        var button = new Button
        {
            Text = text,
            AutoSize = true,
            AutoSizeMode = AutoSizeMode.GrowAndShrink,
            Padding = new Padding(10, 4, 10, 4),
            Margin = new Padding(0, 8, 8, 0),
            Font = Body,
        };
        if (primary)
        {
            button.FlatStyle = FlatStyle.Flat;
            button.FlatAppearance.BorderSize = 0;
            button.BackColor = Brand;
            button.ForeColor = Color.White;
        }
        return button;
    }

    public static string Bullets(IEnumerable<string> lines) =>
        string.Join(Environment.NewLine, lines.Select(line => "•  " + line));

    /// <summary>A window with one column of content, sized by that content.</summary>
    public static FlowLayoutPanel Prepare(Form form, string title)
    {
        form.Text = title;
        form.Icon = AppIcon;
        form.Font = Body;
        form.BackColor = SystemColors.Window;
        form.FormBorderStyle = FormBorderStyle.FixedDialog;
        form.MaximizeBox = false;
        form.MinimizeBox = false;
        form.StartPosition = FormStartPosition.CenterScreen;
        form.AutoScaleMode = AutoScaleMode.Dpi;
        form.AutoSize = true;
        form.AutoSizeMode = AutoSizeMode.GrowAndShrink;
        var column = new FlowLayoutPanel
        {
            FlowDirection = FlowDirection.TopDown,
            WrapContents = false,
            AutoSize = true,
            AutoSizeMode = AutoSizeMode.GrowAndShrink,
            Padding = new Padding(24, 20, 24, 20),
        };
        form.Controls.Add(column);
        // A window grows downwards when its text changes, and its buttons must stay on the screen.
        form.SizeChanged += (_, _) =>
        {
            var area = Screen.FromControl(form).WorkingArea;
            form.Location = new Point(
                Math.Clamp(form.Left, area.Left, Math.Max(area.Left, area.Right - form.Width)),
                Math.Clamp(form.Top, area.Top, Math.Max(area.Top, area.Bottom - form.Height)));
        };
        return column;
    }
}
