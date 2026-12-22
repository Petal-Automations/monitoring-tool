using System.Net;
using System.Text;
using System.Text.Json;

namespace WorkPulse.Agent.Core.Tests;

public sealed class ApiClientTests
{
    private static readonly Uri Server = new("https://workpulse.test");
    private static readonly ComputerInfo Computer = new("DESK-7", "Windows 11", "0.7.0");

    [Fact]
    public async Task Sends_events_in_the_form_the_server_expects()
    {
        var handler = new Handler(HttpStatusCode.OK, """{"stored": 1, "duplicates": 0}""");
        using var api = new ApiClient(Server, "0.7.0", TimeProvider.System, handler);
        var device = Guid.NewGuid();
        var item = new AgentEvent(Guid.NewGuid(), EventKind.ComputerStarted, DateTimeOffset.UnixEpoch);
        await api.SendEventsAsync(device, "secret", [item], default);

        Assert.Equal($"https://workpulse.test/api/v1/devices/{device}/events", handler.Url);
        Assert.Equal("Bearer secret", handler.Authorization);
        var sent = JsonElement.Parse(handler.Body!).GetProperty("events")[0];
        Assert.Equal("computer_started", sent.GetProperty("kind").GetString());
        Assert.Equal("1970-01-01T00:00:00+00:00", sent.GetProperty("occurred_at").GetString());
        Assert.Equal(3, sent.EnumerateObject().Count());
    }

    [Fact]
    public async Task Sends_spans_in_the_form_the_server_expects()
    {
        var handler = new Handler(HttpStatusCode.OK, """{"stored": 2, "ignored": 0}""");
        using var api = new ApiClient(Server, "0.7.0", TimeProvider.System, handler);
        var (start, end) = (DateTimeOffset.UnixEpoch, DateTimeOffset.UnixEpoch.AddMinutes(5));
        await api.SendActivityAsync(
            Guid.NewGuid(),
            "secret",
            [new ActivitySpan(Guid.NewGuid(), ActivityKind.Break, start, end)],
            [new UsageSpan(Guid.NewGuid(), UsageKind.Website, "example.com", start, end)],
            default);

        var body = JsonElement.Parse(handler.Body!);
        string[] Names(string list) => [.. body.GetProperty(list)[0].EnumerateObject().Select(p => p.Name).Order()];
        Assert.Equal(["ended_at", "id", "kind", "started_at"], Names("activity"));
        Assert.Equal(["ended_at", "id", "kind", "name", "started_at"], Names("usage"));
        Assert.Equal("break", body.GetProperty("activity")[0].GetProperty("kind").GetString());
    }

    [Fact]
    public async Task Reads_the_policy()
    {
        var handler = new Handler(HttpStatusCode.OK, """
            {"notice_version": "abc", "data_collected": ["A"], "accepted": true, "record_activity": true,
             "record_applications": false, "record_websites": true, "idle_after_seconds": 300,
             "excluded_applications": [], "excluded_websites": ["bank.example"],
             "windows": [{"start": "2026-12-22T03:30:00Z", "end": "2026-12-22T12:30:00Z"}]}
            """);
        using var api = new ApiClient(Server, "0.7.0", TimeProvider.System, handler);
        var policy = await api.PolicyAsync(Guid.NewGuid(), "secret", default);
        Assert.Null(handler.Body);
        Assert.Equal(["bank.example"], policy.ExcludedWebsites);
        Assert.NotNull(policy.WindowAt(new DateTimeOffset(2026, 12, 22, 3, 30, 0, TimeSpan.Zero)));
        Assert.Null(policy.WindowAt(new DateTimeOffset(2026, 12, 22, 12, 30, 0, TimeSpan.Zero)));
    }

    [Fact]
    public async Task Describes_a_picture_and_reads_where_to_send_it()
    {
        var handler = new Handler(HttpStatusCode.OK, """
            {"status": "upload", "url": "https://files.test/a.jpg?signature=x", "headers":
             {"Content-Type": "image/jpeg", "x-amz-checksum-sha256": "abc"}}
            """);
        using var api = new ApiClient(Server, "0.7.0", TimeProvider.System, handler);
        var picture = new PictureInfo(Guid.NewGuid(), DateTimeOffset.UnixEpoch, null, 1920, 1080);
        var answer = await api.AuthorizePictureAsync(Guid.NewGuid(), "secret", picture, "abc"u8.ToArray(), default);
        var body = JsonElement.Parse(handler.Body!);
        Assert.Equal(
            ["height", "id", "program", "sent_at", "sha256", "size_bytes", "taken_at", "width"],
            body.EnumerateObject().Select(p => p.Name).Order());
        Assert.StartsWith("ba7816bf8f01cfea", body.GetProperty("sha256").GetString(), StringComparison.Ordinal);

        await api.UploadPictureAsync(answer, "abc"u8.ToArray(), default);
        Assert.Equal(("https://files.test/a.jpg?signature=x", "abc"), (handler.Url, handler.Body));
        Assert.Equal(("image/jpeg", "abc"), (handler.ContentType, handler.Checksum));
        // The credential of the device is only for the WorkPulse server.
        Assert.Null(handler.Authorization);
    }

    [Theory]
    [InlineData("https://files.test/a.jpg", HttpStatusCode.Forbidden)]
    [InlineData("https://files.test/a.jpg", HttpStatusCode.Redirect)]
    [InlineData("http://files.test/a.jpg", HttpStatusCode.OK)]
    public async Task A_picture_that_cannot_be_sent_safely_waits(string url, HttpStatusCode status)
    {
        using var api = new ApiClient(Server, "0.7.0", TimeProvider.System, new Handler(status, ""));
        var target = new PictureAnswer(PictureStatus.Upload, new Uri(url));
        await Assert.ThrowsAsync<ApiUnreachableException>(() => api.UploadPictureAsync(target, [1], default));
    }

    [Fact]
    public async Task Reads_a_refusal_from_the_server()
    {
        var refusal = await Assert.ThrowsAsync<ApiRefusedException>(() => Beat(
            HttpStatusCode.Unauthorized, """{"error": {"code": "device_revoked", "message": "Gone."}}"""));
        Assert.Equal((401, "device_revoked", "Gone."), (refusal.Status, refusal.Code, refusal.Message));
    }

    [Theory]
    // A hotel or office network that answers in the place of the server must never look like a refusal
    // by WorkPulse, because a refusal can unlink the computer.
    [InlineData(HttpStatusCode.OK, "<html>Welcome to the hotel</html>")]
    [InlineData(HttpStatusCode.Unauthorized, "<html>Sign in to the network</html>")]
    [InlineData(HttpStatusCode.Forbidden, """{"message": "blocked"}""")]
    [InlineData(HttpStatusCode.Redirect, "")]
    [InlineData(HttpStatusCode.TooManyRequests, """{"error": {"code": "rate_limited", "message": "Wait."}}""")]
    [InlineData(HttpStatusCode.BadGateway, "")]
    public async Task Treats_other_answers_as_unreachable(HttpStatusCode status, string body) =>
        await Assert.ThrowsAsync<ApiUnreachableException>(() => Beat(status, body));

    [Theory]
    [InlineData("example.com", "example.com")]
    [InlineData("https://Mail.Example.com:8443/inbox?q=secret#x", "mail.example.com")]
    [InlineData("example.co.in/search?q=a@b.com", "example.co.in")]
    [InlineData("xn--bcher-kva.example", "xn--bcher-kva.example")]
    [InlineData("password", null)]
    [InlineData("how to resign politely", null)]
    [InlineData("example.com how", null)]
    [InlineData("ravi@example.com", null)]
    [InlineData("https://ravi:secret@example.com/", null)]
    [InlineData("edge://settings", null)]
    [InlineData("file:///C:/salary.xlsx", null)]
    [InlineData("C:\\Users\\ravi.txt", null)]
    [InlineData("", null)]
    public void Keeps_only_the_domain_of_an_address(string shown, string? domain) =>
        Assert.Equal(domain, WebAddress.DomainOf(shown));

    [Fact]
    public async Task Stops_when_asked()
    {
        using var api = new ApiClient(Server, "0.7.0", TimeProvider.System, new Handler(HttpStatusCode.OK, "{}"));
        await Assert.ThrowsAnyAsync<OperationCanceledException>(
            () => api.PreviewAsync("token", new CancellationToken(canceled: true)));
    }

    [Theory]
    [InlineData("https://app.example.com/link-computer#token=", true)]
    [InlineData("  https://app.example.com/link-computer#token=", true)]
    [InlineData("http://localhost:8080/link-computer#token=", true)]
    [InlineData("http://app.example.com/link-computer#token=", false)]
    [InlineData("https://someone@app.example.com/link-computer#token=", false)]
    [InlineData("https://app.example.com/reset-password#token=", false)]
    [InlineData("https://app.example.com/link-computer?token=", false)]
    [InlineData("file:///link-computer#token=", false)]
    [InlineData("", false)]
    public void Accepts_only_secure_links_from_workpulse(string start, bool valid)
    {
        var token = new string('a', 80);
        Assert.Equal(valid, EnrollmentLink.TryParse(start + token, out var link, out var problem));
        Assert.Equal(valid, problem is null);
        if (valid)
        {
            Assert.Equal((token, "/"), (link!.Token, link.Server.PathAndQuery));
        }
    }

    [Fact]
    public void Refuses_a_server_without_https() => Assert.Throws<ArgumentException>(
        () => new ApiClient(new Uri("http://workpulse.test"), "0.7.0", TimeProvider.System));

    private static async Task Beat(HttpStatusCode status, string body)
    {
        using var api = new ApiClient(Server, "0.7.0", TimeProvider.System, new Handler(status, body));
        await api.HeartbeatAsync(Guid.NewGuid(), "secret", Computer, new AgentHealth(0, 0, null), null, default);
    }

    private sealed class Handler(HttpStatusCode status, string body) : HttpMessageHandler
    {
        public string? Url { get; private set; }

        public string? Authorization { get; private set; }

        public string? Body { get; private set; }

        public string? ContentType { get; private set; }

        public string? Checksum { get; private set; }

        protected override async Task<HttpResponseMessage> SendAsync(
            HttpRequestMessage request, CancellationToken cancellationToken)
        {
            cancellationToken.ThrowIfCancellationRequested();
            Url = request.RequestUri!.AbsoluteUri;
            Authorization = request.Headers.Authorization?.ToString();
            ContentType = request.Content?.Headers.ContentType?.ToString();
            Checksum = request.Headers.TryGetValues("x-amz-checksum-sha256", out var sums) ? sums.Single() : null;
            Body = request.Content is { } content ? await content.ReadAsStringAsync(cancellationToken) : null;
            return new HttpResponseMessage(status) { Content = new StringContent(body, Encoding.UTF8) };
        }
    }
}
