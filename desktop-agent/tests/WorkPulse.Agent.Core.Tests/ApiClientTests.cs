using System.Net;
using System.Text;
using System.Text.Json;

namespace WorkPulse.Agent.Core.Tests;

public sealed class ApiClientTests
{
    private static readonly Uri Server = new("https://workpulse.test");
    private static readonly ComputerInfo Computer = new("DESK-7", "Windows 11", "0.4.0");

    [Fact]
    public async Task Sends_events_in_the_form_the_server_expects()
    {
        var handler = new Handler(HttpStatusCode.OK, """{"stored": 1, "duplicates": 0}""");
        using var api = new ApiClient(Server, "0.4.0", TimeProvider.System, handler);
        var device = Guid.NewGuid();
        var item = new AgentEvent(Guid.NewGuid(), EventKind.ComputerStarted, DateTimeOffset.UnixEpoch);
        await api.SendEventsAsync(device, "secret", [item], default);

        Assert.Equal($"https://workpulse.test/api/v1/devices/{device}/events", handler.Url);
        Assert.Equal("Bearer secret", handler.Authorization);
        var sent = JsonDocument.Parse(handler.Body!).RootElement.GetProperty("events")[0];
        Assert.Equal("computer_started", sent.GetProperty("kind").GetString());
        Assert.Equal("1970-01-01T00:00:00+00:00", sent.GetProperty("occurred_at").GetString());
        Assert.Equal(3, sent.EnumerateObject().Count());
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

    [Fact]
    public async Task Stops_when_asked()
    {
        using var api = new ApiClient(Server, "0.4.0", TimeProvider.System, new Handler(HttpStatusCode.OK, "{}"));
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
        () => new ApiClient(new Uri("http://workpulse.test"), "0.4.0", TimeProvider.System));

    private static async Task Beat(HttpStatusCode status, string body)
    {
        using var api = new ApiClient(Server, "0.4.0", TimeProvider.System, new Handler(status, body));
        await api.HeartbeatAsync(Guid.NewGuid(), "secret", Computer, new AgentHealth(0, 0, null), default);
    }

    private sealed class Handler(HttpStatusCode status, string body) : HttpMessageHandler
    {
        public string? Url { get; private set; }

        public string? Authorization { get; private set; }

        public string? Body { get; private set; }

        protected override async Task<HttpResponseMessage> SendAsync(
            HttpRequestMessage request, CancellationToken cancellationToken)
        {
            cancellationToken.ThrowIfCancellationRequested();
            Url = request.RequestUri!.AbsoluteUri;
            Authorization = request.Headers.Authorization?.ToString();
            Body = await request.Content!.ReadAsStringAsync(cancellationToken);
            return new HttpResponseMessage(status) { Content = new StringContent(body, Encoding.UTF8) };
        }
    }
}
