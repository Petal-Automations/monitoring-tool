import { beforeEach, expect, test, vi } from "vitest";

import { api, ApiError, refreshSession, setAccessToken } from "@/lib/api";

type Call = { url: string; token: string | null };

/** Fake server that accepts one access token and issues it on refresh. */
function serve(options: { refreshStatus?: number } = {}) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    const token = new Headers(init.headers).get("Authorization");
    calls.push({ url, token });
    if (url.endsWith("/auth/refresh")) {
      const status = options.refreshStatus ?? 200;
      return Response.json(status === 200 ? { access_token: "fresh" } : {}, { status });
    }
    return token === "Bearer fresh"
      ? Response.json({ ok: true })
      : Response.json({ error: { code: "unauthorized", message: "no" } }, { status: 401 });
  });
  const refreshes = () => calls.filter((c) => c.url.endsWith("/auth/refresh")).length;
  return { calls, refreshes };
}

beforeEach(() => setAccessToken("stale"));

test("parallel failures share one refresh and then succeed", async () => {
  const server = serve();
  const results = await Promise.all([1, 2, 3, 4].map((n) => api(`/things/${n}`)));
  expect(results).toHaveLength(4);
  // A second exchange would present a spent token, and the server would end the session.
  expect(server.refreshes()).toBe(1);
});

test("a failed refresh surfaces the original 401 without a loop", async () => {
  const server = serve({ refreshStatus: 401 });
  await expect(api("/things")).rejects.toMatchObject({ status: 401 });
  expect(server.refreshes()).toBe(1);
});

test("a server fault during refresh is not mistaken for a signed-out user", async () => {
  serve({ refreshStatus: 503 });
  await expect(refreshSession()).rejects.toMatchObject({ status: 503 });
});

test("a wrong password does not trigger a refresh", async () => {
  setAccessToken(null);
  const server = serve();
  await expect(api("/auth/login", { method: "POST", body: {} })).rejects.toThrow(ApiError);
  expect(server.refreshes()).toBe(0);
});

test("field errors and network failures become ApiError", async () => {
  vi.stubGlobal("fetch", async () =>
    Response.json(
      {
        error: {
          code: "validation_error",
          message: "Check",
          details: [{ field: "email", message: "bad" }],
        },
      },
      { status: 422 },
    ),
  );
  await expect(api("/x")).rejects.toMatchObject({ fields: { email: "bad" } });
  vi.stubGlobal("fetch", async () => {
    throw new TypeError("offline");
  });
  await expect(api("/x")).rejects.toMatchObject({ code: "network_error" });
});
