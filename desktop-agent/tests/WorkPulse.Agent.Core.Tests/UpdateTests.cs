using System.Net;
using System.Security.Cryptography;
using System.Text;

namespace WorkPulse.Agent.Core.Tests;

public sealed class UpdateTests : IDisposable
{
    private static readonly Uri Offers = new("https://updates.test/agent");
    private static readonly byte[] Installer = Encoding.UTF8.GetBytes("a new version");
    private readonly ECDsa _maker = ECDsa.Create(ECCurve.NamedCurves.nistP256);
    private readonly string _file = Path.GetTempFileName();

    [Fact]
    public async Task Offers_and_fetches_a_newer_version()
    {
        using var source = Source(Offer("0.8.0"));
        var offer = await source.FindAsync(new Version(0, 7, 0, 0), default);
        Assert.Equal(new Version(0, 8, 0), offer!.Version);
        await source.DownloadAsync(offer, _file, default);
        Assert.Equal(Installer, await File.ReadAllBytesAsync(_file));
    }

    [Theory]
    [InlineData("0.7.0")]
    [InlineData("0.6.9")]
    public async Task Never_goes_back_to_an_older_version(string version)
    {
        using var source = Source(Offer(version));
        Assert.Null(await source.FindAsync(new Version(0, 7, 0, 0), default));
    }

    [Fact]
    public async Task Refuses_an_offer_that_somebody_else_signed()
    {
        using var stranger = ECDsa.Create(ECCurve.NamedCurves.nistP256);
        using var source = Source(Offer("0.8.0"), signer: stranger);
        await Assert.ThrowsAsync<UpdateRefusedException>(() => source.FindAsync(new Version(0, 7), default));
    }

    [Fact]
    public async Task Refuses_an_offer_that_was_changed_after_signing()
    {
        var offer = Offer("0.8.0");
        using var source = Source(offer, served: offer.Replace("0.8.0", "0.9.0", StringComparison.Ordinal));
        await Assert.ThrowsAsync<UpdateRefusedException>(() => source.FindAsync(new Version(0, 7), default));
    }

    [Theory]
    [InlineData("""{"version": "0.8.0"}""")]
    [InlineData("""{"version": "new", "address": "https://updates.test/a.exe", "sha256": "00", "size": 5}""")]
    [InlineData("null")]
    public async Task Refuses_an_offer_without_sense(string offer)
    {
        using var source = Source(offer);
        await Assert.ThrowsAsync<UpdateRefusedException>(() => source.FindAsync(new Version(0, 7), default));
    }

    [Theory]
    [InlineData("another program")]
    [InlineData("a new versioN")]
    public async Task Deletes_an_installer_that_is_not_the_signed_one(string content)
    {
        using var source = Source(Offer("0.8.0"), installer: Encoding.UTF8.GetBytes(content));
        var offer = await source.FindAsync(new Version(0, 7), default);
        await Assert.ThrowsAsync<UpdateRefusedException>(() => source.DownloadAsync(offer!, _file, default));
        Assert.False(File.Exists(_file));
    }

    [Fact]
    public async Task Refuses_an_address_without_encryption()
    {
        Assert.Throws<UpdateRefusedException>(() => new UpdateSource(new Uri("http://updates.test"), PublicKey));
        using var source = Source(Offer("0.8.0", "http://updates.test/a.exe"));
        var offer = await source.FindAsync(new Version(0, 7), default);
        await Assert.ThrowsAsync<UpdateRefusedException>(() => source.DownloadAsync(offer!, _file, default));
    }

    [Fact]
    public void An_ordinary_build_has_no_updates() =>
        Assert.Null(UpdateSource.BuiltIn(typeof(UpdateSource).Assembly));

    public void Dispose()
    {
        _maker.Dispose();
        File.Delete(_file);
    }

    private string PublicKey => Convert.ToBase64String(_maker.ExportSubjectPublicKeyInfo());

    private static string Offer(string version, string address = "https://updates.test/files/setup.exe") =>
        $$"""
        {"version": "{{version}}", "address": "{{address}}",
         "sha256": "{{Convert.ToHexStringLower(SHA256.HashData(Installer))}}", "size": {{Installer.Length}}}
        """;

    private UpdateSource Source(string offer, ECDsa? signer = null, string? served = null, byte[]? installer = null)
    {
        var signature = (signer ?? _maker).SignData(
            Encoding.UTF8.GetBytes(offer), HashAlgorithmName.SHA256, DSASignatureFormat.Rfc3279DerSequence);
        return new UpdateSource(Offers, PublicKey, new Files(new Dictionary<string, byte[]>
        {
            ["/agent/latest.json"] = Encoding.UTF8.GetBytes(served ?? offer),
            ["/agent/latest.json.sig"] = signature,
            ["/files/setup.exe"] = installer ?? Installer,
        }));
    }

    private sealed class Files(Dictionary<string, byte[]> files) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancel) =>
            Task.FromResult(files.TryGetValue(request.RequestUri!.AbsolutePath, out var content)
                ? new HttpResponseMessage(HttpStatusCode.OK) { Content = new ByteArrayContent(content) }
                : new HttpResponseMessage(HttpStatusCode.NotFound));
    }
}
