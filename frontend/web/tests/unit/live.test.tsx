import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { setAccessToken } from "@/lib/api";
import { useLiveChanges } from "@/lib/use-live";

class FakeSocket {
  static all: FakeSocket[] = [];
  static get last() {
    return FakeSocket.all.at(-1)!;
  }
  sent: string[] = [];
  closed = false;
  onopen?: () => void;
  onmessage?: (event: { data: string }) => void;
  onclose?: (event: { code: number }) => void;
  constructor(readonly url: URL) {
    FakeSocket.all.push(this);
  }
  send(text: string) {
    this.sent.push(text);
  }
  close() {
    this.closed = true;
  }
}

const say = (data: string) => act(() => FakeSocket.last.onmessage?.({ data }));
const close = (code: number) => act(async () => FakeSocket.last.onclose?.({ code }));
const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

beforeEach(() => {
  vi.useFakeTimers();
  FakeSocket.all = [];
  vi.stubGlobal("WebSocket", FakeSocket);
  setAccessToken("token-1");
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function start() {
  const onChange = vi.fn();
  return { onChange, ...renderHook(() => useLiveChanges("org", onChange)) };
}

test("reports changes, and connects again after a loss", async () => {
  const { result, onChange, unmount } = start();
  FakeSocket.last.onopen?.();
  expect(JSON.parse(FakeSocket.last.sent[0])).toEqual({ token: "token-1", organization_id: "org" });
  // The token travels in a message, because addresses end up in logs.
  expect(String(FakeSocket.last.url)).toMatch(/^ws:.*\/api\/v1\/live\/changes$/);
  expect(result.current).toBe("connecting");
  say("ready");
  say("changed");
  say("here");
  expect([result.current, onChange.mock.calls.length]).toEqual(["live", 2]);

  await close(1006);
  expect(result.current).toBe("lost");
  await wait(1000);
  expect(FakeSocket.all.length).toBe(2);
  say("ready");
  // Something can have changed in between.
  expect([result.current, onChange.mock.calls.length]).toEqual(["live", 3]);
  unmount();
  expect(FakeSocket.last.closed).toBe(true);
  await wait(120_000);
  expect(FakeSocket.all.length).toBe(2);
});

test("notices a connection that died without a word", async () => {
  const { result } = start();
  say("ready");
  await wait(40_000);
  say("here");
  await wait(40_000);
  expect(result.current).toBe("live");
  await wait(5_000);
  expect(result.current).toBe("lost");
});

test("renews an expired token without an alarm", async () => {
  vi.stubGlobal("fetch", async () => Response.json({ access_token: "token-2" }));
  const { result } = start();
  say("ready");
  await close(4401);
  expect(result.current).toBe("live");
  await wait(1000);
  FakeSocket.last.onopen?.();
  expect(FakeSocket.last.sent[0]).toContain("token-2");
});

test("stops when the person is signed out", async () => {
  vi.stubGlobal("fetch", async () => new Response(null, { status: 401 }));
  const { result } = start();
  await close(4401);
  expect(result.current).toBe("lost");
  await wait(120_000);
  expect(FakeSocket.all.length).toBe(1);
});
