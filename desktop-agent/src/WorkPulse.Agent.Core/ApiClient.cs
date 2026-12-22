using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Security.Cryptography;
using System.Text.Json;

namespace WorkPulse.Agent.Core;

/// <summary>The server answered and refused. <c>Code</c> is stable, <c>Message</c> is for people.</summary>
public sealed class ApiRefusedException(int status, string code, string message) : Exception(message)
{
    public int Status { get; } = status;

    public string Code { get; } = code;
}

/// <summary>No usable answer: no network, a timeout, or a server that is failing.</summary>
public sealed class ApiUnreachableException(string message, Exception? inner = null)
    : Exception(message, inner);

public interface IAgentApi : IDisposable
{
    Task<EnrollmentPreview> PreviewAsync(string token, CancellationToken cancel);

    Task<Enrollment> EnrollAsync(
        string token, string acceptedNoticeVersion, ComputerInfo computer, CancellationToken cancel);

    Task<HeartbeatReply> HeartbeatAsync(
        Guid deviceId,
        string credential,
        ComputerInfo computer,
        AgentHealth health,
        CurrentState? now,
        CancellationToken cancel);

    Task SendEventsAsync(
        Guid deviceId, string credential, IReadOnlyList<AgentEvent> events, CancellationToken cancel);

    Task SendActivityAsync(
        Guid deviceId,
        string credential,
        IReadOnlyList<ActivitySpan> activity,
        IReadOnlyList<UsageSpan> usage,
        CancellationToken cancel);

    Task<DevicePolicy> PolicyAsync(Guid deviceId, string credential, CancellationToken cancel);

    Task<DevicePolicy> AcceptNoticeAsync(
        Guid deviceId, string credential, string noticeVersion, CancellationToken cancel);

    Task<string> RotateCredentialAsync(Guid deviceId, string credential, CancellationToken cancel);

    /// <summary>Ask whether the picture may be uploaded, and where to.</summary>
    Task<PictureAnswer> AuthorizePictureAsync(
        Guid deviceId, string credential, PictureInfo picture, byte[] jpeg, CancellationToken cancel);

    /// <summary>Send a picture to the storage. The device's credential never goes there.</summary>
    Task UploadPictureAsync(PictureAnswer target, byte[] jpeg, CancellationToken cancel);

    /// <summary>Let the server check what arrived in the storage.</summary>
    Task<PictureAnswer> ConfirmPictureAsync(
        Guid deviceId, string credential, Guid pictureId, CancellationToken cancel);
}

public sealed class ApiClient : IAgentApi
{
    private readonly HttpClient _http;
    private readonly HttpClient _storage;
    private readonly TimeProvider _clock;

    public ApiClient(Uri server, string agentVersion, TimeProvider clock, HttpMessageHandler? handler = null)
    {
        if (!EnrollmentLink.IsAllowed(server))
        {
            throw new ArgumentException("The server address must use https.", nameof(server));
        }
        _clock = clock;
        // A redirect could carry the credential or a picture to another server, so none is followed.
        handler ??= new SocketsHttpHandler
        {
            AllowAutoRedirect = false,
            ConnectTimeout = TimeSpan.FromSeconds(10),
            PooledConnectionLifetime = TimeSpan.FromMinutes(5),
        };
        _storage = new HttpClient(handler, disposeHandler: false) { Timeout = TimeSpan.FromMinutes(2) };
        _http = new HttpClient(handler)
        {
            BaseAddress = new Uri(server, "/api/v1/devices/"),
            Timeout = TimeSpan.FromSeconds(20),
        };
        _http.DefaultRequestHeaders.UserAgent.Add(new ProductInfoHeaderValue("WorkPulseAgent", agentVersion));
    }

    public Task<EnrollmentPreview> PreviewAsync(string token, CancellationToken cancel) =>
        PostAsync<EnrollmentPreview>("enroll/preview", null, new { token }, cancel);

    public Task<Enrollment> EnrollAsync(
        string token, string acceptedNoticeVersion, ComputerInfo computer, CancellationToken cancel) =>
        PostAsync<Enrollment>(
            "enroll",
            null,
            new { token, acceptedNoticeVersion, computer.Name, computer.OsVersion, computer.AgentVersion },
            cancel);

    public Task<HeartbeatReply> HeartbeatAsync(
        Guid deviceId,
        string credential,
        ComputerInfo computer,
        AgentHealth health,
        CurrentState? now,
        CancellationToken cancel) =>
        PostAsync<HeartbeatReply>(
            $"{deviceId}/heartbeat",
            credential,
            new
            {
                SentAt = _clock.GetUtcNow(),
                computer.OsVersion,
                computer.AgentVersion,
                health.PendingEvents,
                health.LostEvents,
                health.LastError,
                Now = now,
            },
            cancel);

    public Task SendEventsAsync(
        Guid deviceId, string credential, IReadOnlyList<AgentEvent> events, CancellationToken cancel) =>
        PostAsync<JsonElement>(
            $"{deviceId}/events", credential, new { SentAt = _clock.GetUtcNow(), events }, cancel);

    public Task SendActivityAsync(
        Guid deviceId,
        string credential,
        IReadOnlyList<ActivitySpan> activity,
        IReadOnlyList<UsageSpan> usage,
        CancellationToken cancel) =>
        PostAsync<JsonElement>(
            $"{deviceId}/activity", credential, new { SentAt = _clock.GetUtcNow(), activity, usage }, cancel);

    public Task<DevicePolicy> PolicyAsync(Guid deviceId, string credential, CancellationToken cancel) =>
        SendAsync<DevicePolicy>(HttpMethod.Get, $"{deviceId}/policy", credential, null, cancel);

    public Task<DevicePolicy> AcceptNoticeAsync(
        Guid deviceId, string credential, string noticeVersion, CancellationToken cancel) =>
        PostAsync<DevicePolicy>($"{deviceId}/notice", credential, new { noticeVersion }, cancel);

    public async Task<string> RotateCredentialAsync(Guid deviceId, string credential, CancellationToken cancel) =>
        (await PostAsync<NewCredential>($"{deviceId}/credentials", credential, new { }, cancel)
            .ConfigureAwait(false)).Credential;

    public Task<PictureAnswer> AuthorizePictureAsync(
        Guid deviceId, string credential, PictureInfo picture, byte[] jpeg, CancellationToken cancel) =>
        PostAsync<PictureAnswer>(
            $"{deviceId}/screenshots",
            credential,
            new
            {
                picture.Id,
                SentAt = _clock.GetUtcNow(),
                picture.TakenAt,
                picture.Program,
                Sha256 = Convert.ToHexStringLower(SHA256.HashData(jpeg)),
                SizeBytes = jpeg.Length,
                picture.Width,
                picture.Height,
            },
            cancel);

    public async Task UploadPictureAsync(PictureAnswer target, byte[] jpeg, CancellationToken cancel)
    {
        if (target.Url is null || !EnrollmentLink.IsAllowed(target.Url))
        {
            throw new ApiUnreachableException("The address of the image storage is not secure.");
        }
        using var request = new HttpRequestMessage(HttpMethod.Put, target.Url) { Content = new ByteArrayContent(jpeg) };
        foreach (var (name, value) in target.Headers ?? new Dictionary<string, string>())
        {
            if (!request.Headers.TryAddWithoutValidation(name, value))
            {
                request.Content.Headers.TryAddWithoutValidation(name, value);
            }
        }
        try
        {
            using var response = await _storage.SendAsync(request, cancel).ConfigureAwait(false);
            if (!response.IsSuccessStatusCode)
            {
                throw new ApiUnreachableException(
                    $"The image storage is not available (status {(int)response.StatusCode}).");
            }
        }
        catch (OperationCanceledException exception) when (!cancel.IsCancellationRequested)
        {
            throw new ApiUnreachableException("The image storage did not answer in time.", exception);
        }
        catch (Exception exception) when (exception is HttpRequestException or IOException)
        {
            throw new ApiUnreachableException("The image storage cannot be reached.", exception);
        }
    }

    public Task<PictureAnswer> ConfirmPictureAsync(
        Guid deviceId, string credential, Guid pictureId, CancellationToken cancel) =>
        PostAsync<PictureAnswer>($"{deviceId}/screenshots/{pictureId}/stored", credential, new { }, cancel);

    public void Dispose()
    {
        _storage.Dispose();
        _http.Dispose();
    }

    private Task<T> PostAsync<T>(string path, string? credential, object body, CancellationToken cancel) =>
        SendAsync<T>(HttpMethod.Post, path, credential, body, cancel);

    private async Task<T> SendAsync<T>(
        HttpMethod method, string path, string? credential, object? body, CancellationToken cancel)
    {
        using var request = new HttpRequestMessage(method, path)
        {
            Content = body is null ? null : JsonContent.Create(body, options: Json.Options),
        };
        if (credential is not null)
        {
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", credential);
        }
        try
        {
            using var response = await _http.SendAsync(request, cancel).ConfigureAwait(false);
            if (response.IsSuccessStatusCode)
            {
                return await response.Content.ReadFromJsonAsync<T>(Json.Options, cancel).ConfigureAwait(false)
                    ?? throw new JsonException("The answer is empty.");
            }
            throw await RefusalAsync(response, cancel).ConfigureAwait(false);
        }
        catch (OperationCanceledException exception) when (!cancel.IsCancellationRequested)
        {
            throw new ApiUnreachableException("The server did not answer in time.", exception);
        }
        catch (Exception exception) when (exception is HttpRequestException or JsonException or IOException)
        {
            throw new ApiUnreachableException("The server cannot be reached.", exception);
        }
    }

    private static async Task<Exception> RefusalAsync(HttpResponseMessage response, CancellationToken cancel)
    {
        var status = (int)response.StatusCode;
        // These answers are about the moment and not about this device, so the agent retries later.
        if (status is < 400 or 429 or >= 500)
        {
            return new ApiUnreachableException($"The server is not available (status {status}).");
        }
        try
        {
            var body = await response.Content.ReadFromJsonAsync<ErrorBody>(Json.Options, cancel)
                .ConfigureAwait(false);
            if (body?.Error is { Code: not null, Message: not null } error)
            {
                return new ApiRefusedException(status, error.Code, error.Message);
            }
        }
        catch (JsonException)
        {
            // Not from our API. A proxy or a sign-in page of the network answered.
        }
        return new ApiUnreachableException($"Something other than WorkPulse answered (status {status}).");
    }

    private sealed record NewCredential(string Credential);

    private sealed record ErrorBody(ErrorDetail? Error);

    private sealed record ErrorDetail(string? Code, string? Message);
}
