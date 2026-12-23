using System.Text;

namespace WorkPulse.Agent.Core.Tests;

public sealed class SetupFileTests : IDisposable
{
    private const string Link =
        "https://app.workpulse.example/link-computer#token=0b0c3f0e-0000-4000-8000-000000000001.abcdefghijklmnopqrstuvwxyz";

    private readonly string _folder = Directory.CreateTempSubdirectory("workpulse-setup-").FullName;

    public void Dispose() => Directory.Delete(_folder, recursive: true);

    [Fact]
    public void Finds_the_link_behind_the_installer() =>
        Assert.Equal(Link, SetupFile.ReadLink(Setup(new string('x', 5000) + "\nWORKPULSE-LINK:" + Link)));

    [Theory]
    [InlineData("")]
    [InlineData("MZ")]
    [InlineData("MZ\nWORKPULSE-LINK:")]
    [InlineData("MZ\nWORKPULSE-LINK:https://app.workpulse.example/other#token=0123456789012345678901234567890123456789")]
    [InlineData("MZ\nWORKPULSE-LINK:http://app.workpulse.example/link-computer#token=0123456789012345678901234567890123456789")]
    public void An_installer_without_a_good_link_is_an_ordinary_one(string content) =>
        Assert.Null(SetupFile.ReadLink(Setup(content)));

    [Fact]
    public void A_missing_file_is_no_problem() => Assert.Null(SetupFile.ReadLink(Path.Combine(_folder, "gone.exe")));

    [Fact]
    public void A_waiting_link_is_kept_encrypted_until_it_is_used()
    {
        var protector = new MemoryProtector();
        var waiting = new WaitingLink(_folder, protector);
        Assert.Null(waiting.Load());
        waiting.Delete();

        waiting.Save(Link);
        Assert.Equal(Link, new WaitingLink(_folder, protector).Load());
        var stored = Encoding.UTF8.GetString(File.ReadAllBytes(Directory.GetFiles(_folder).Single()));
        Assert.DoesNotContain("token", stored, StringComparison.Ordinal);
        // Another Windows user, or a damaged file.
        Assert.Null(new WaitingLink(_folder, new MemoryProtector()).Load());

        waiting.Delete();
        Assert.Null(waiting.Load());
    }

    private string Setup(string content)
    {
        var path = Path.Combine(_folder, "setup.exe");
        File.WriteAllText(path, content);
        return path;
    }
}
