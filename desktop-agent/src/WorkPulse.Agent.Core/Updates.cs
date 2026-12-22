using System.Net.Http.Headers;
using System.Reflection;
using System.Security.Cryptography;
using System.Text.Json;

namespace WorkPulse.Agent.Core;

/// <summary>What the maker says about the newest version. Believed only with the maker's signature.</summary>
public sealed record UpdateOffer(Version Version, Uri Address, string Sha256, long Size);

/// <summary>The update is not what the maker signed, or cannot be used.</summary>
public sealed class UpdateRefusedException(string message, Exception? inner = null) : Exception(message, inner);

/// <summary>
/// Finds and fetches a new version of the agent. The address and the public key are built into the
/// installer, so neither a server, nor a customer, nor somebody in the network can offer another program.
/// </summary>
public sealed class UpdateSource : IDisposable
{
    public const long LargestInstaller = 300_000_000;
    private const int LargestOffer = 10_000;

    private readonly Uri _offers;
    private readonly ECDsa _key = ECDsa.Create();
    private readonly HttpClient _http;

    /// <param name="offers">The folder that holds latest.json and latest.json.sig.</param>
    /// <param name="publicKey">The maker's public key, as Base64 of its SubjectPublicKeyInfo.</param>
    public UpdateSource(Uri offers, string publicKey, HttpMessageHandler? handler = null)
    {
        ArgumentNullException.ThrowIfNull(offers);
        CheckAddress(offers);
        _offers = offers.AbsoluteUri.EndsWith('/') ? offers : new Uri(offers.AbsoluteUri + "/");
        _key.ImportSubjectPublicKeyInfo(Convert.FromBase64String(publicKey), out _);
        _http = handler is null ? new HttpClient() : new HttpClient(handler);
        _http.Timeout = TimeSpan.FromMinutes(20);
        _http.DefaultRequestHeaders.UserAgent.Add(new ProductInfoHeaderValue("WorkPulseAgent", null));
    }

    /// <summary>The source that was built into this program, or null for a build without updates.</summary>
    public static UpdateSource? BuiltIn(Assembly program)
    {
        var values = program.GetCustomAttributes<AssemblyMetadataAttribute>()
            .ToDictionary(value => value.Key, value => value.Value);
        return values.GetValueOrDefault("UpdateAddress") is { Length: > 0 } address
            && values.GetValueOrDefault("UpdateKey") is { Length: > 0 } key
            ? new UpdateSource(new Uri(address), key)
            : null;
    }

    /// <summary>A newer version than this one, or null.</summary>
    /// <exception cref="UpdateRefusedException">The answer is not signed by the maker, or makes no sense.</exception>
    /// <exception cref="HttpRequestException">There is no usable answer.</exception>
    public async Task<UpdateOffer?> FindAsync(Version current, CancellationToken cancel)
    {
        var text = await ReadAsync("latest.json", cancel).ConfigureAwait(false);
        var signature = await ReadAsync("latest.json.sig", cancel).ConfigureAwait(false);
        // Nothing of the content is looked at before this.
        if (!_key.VerifyData(text, signature, HashAlgorithmName.SHA256, DSASignatureFormat.Rfc3279DerSequence))
        {
            throw new UpdateRefusedException("The offer is not signed by the maker of this program.");
        }
        UpdateOffer offer;
        try
        {
            offer = JsonSerializer.Deserialize<UpdateOffer>(text, Json.Options)
                ?? throw new UpdateRefusedException("The offer is empty.");
        }
        catch (JsonException exception)
        {
            throw new UpdateRefusedException("The offer cannot be read.", exception);
        }
        if (offer.Version is null || offer.Address is null || offer.Sha256 is null
            || offer.Size is <= 0 or > LargestInstaller)
        {
            throw new UpdateRefusedException("The offer is incomplete.");
        }
        // Also an old offer has a good signature, and could bring back a hole that was closed.
        return offer.Version > current ? offer : null;
    }

    /// <summary>Fetch the installer. The file exists afterwards only if it is exactly the signed one.</summary>
    public async Task DownloadAsync(UpdateOffer offer, string path, CancellationToken cancel)
    {
        ArgumentNullException.ThrowIfNull(offer);
        CheckAddress(offer.Address);
        try
        {
            using var answer = await _http.GetAsync(
                offer.Address, HttpCompletionOption.ResponseHeadersRead, cancel).ConfigureAwait(false);
            answer.EnsureSuccessStatusCode();
            using var hash = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
            var file = new FileStream(path, FileMode.Create, FileAccess.Write, FileShare.None);
            await using (file.ConfigureAwait(false))
            {
                var source = await answer.Content.ReadAsStreamAsync(cancel).ConfigureAwait(false);
                var buffer = new byte[81920];
                long size = 0;
                int count;
                while ((count = await source.ReadAsync(buffer, cancel).ConfigureAwait(false)) > 0)
                {
                    if ((size += count) > offer.Size)
                    {
                        throw new UpdateRefusedException("The installer is larger than the offer says.");
                    }
                    hash.AppendData(buffer, 0, count);
                    await file.WriteAsync(buffer.AsMemory(0, count), cancel).ConfigureAwait(false);
                }
            }
            if (!Convert.ToHexString(hash.GetHashAndReset()).Equals(offer.Sha256, StringComparison.OrdinalIgnoreCase))
            {
                throw new UpdateRefusedException("The installer is not the one that the offer describes.");
            }
        }
        catch
        {
            File.Delete(path);
            throw;
        }
    }

    public void Dispose()
    {
        _http.Dispose();
        _key.Dispose();
    }

    private static void CheckAddress(Uri address)
    {
        // As for the server: only on this computer without encryption, for tests.
        if (!address.IsAbsoluteUri || !EnrollmentLink.IsAllowed(address))
        {
            throw new UpdateRefusedException("Updates come only over https.");
        }
    }

    private async Task<byte[]> ReadAsync(string name, CancellationToken cancel)
    {
        using var answer = await _http.GetAsync(
            new Uri(_offers, name), HttpCompletionOption.ResponseHeadersRead, cancel).ConfigureAwait(false);
        answer.EnsureSuccessStatusCode();
        await answer.Content.LoadIntoBufferAsync(LargestOffer, cancel).ConfigureAwait(false);
        return await answer.Content.ReadAsByteArrayAsync(cancel).ConfigureAwait(false);
    }
}
