"use client";

import { useEffect, useRef, useState } from "react";

import { currentAccessToken, refreshSession } from "./api";

/** ``lost`` means that changes do not arrive by themselves at the moment. */
export type Connection = "connecting" | "live" | "lost";

// The server says something at least every 20 seconds.
const SILENCE = 45_000;
const LONGEST_WAIT = 30_000;

/** Calls `onChange` when somebody in the organization starts or stops working, and after each gap. */
export function useLiveChanges(orgId: string, onChange: () => void): Connection {
  const [connection, setConnection] = useState<Connection>("connecting");
  const changed = useRef(onChange);
  useEffect(() => {
    changed.current = onChange;
  });

  useEffect(() => {
    let socket: WebSocket | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let failures = 0;
    let stopped = false;

    const again = () => {
      clearTimeout(timer);
      // Spread out, so that all pages do not return in the same second after an outage.
      const wait = Math.min(LONGEST_WAIT, 1000 * 2 ** failures++) * (0.5 + Math.random() / 2);
      timer = setTimeout(open, wait);
    };
    const lose = () => {
      setConnection("lost");
      again();
    };
    const drop = () => {
      const old = socket;
      socket = undefined; // its late events count no more
      old?.close();
    };
    const listen = () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        drop();
        lose();
      }, SILENCE);
    };

    function open() {
      drop();
      const url = new URL("/api/v1/live/changes", window.location.href);
      url.protocol = url.protocol.replace("http", "ws");
      const own = new WebSocket(url);
      socket = own;
      listen();
      own.onopen = () =>
        own.send(JSON.stringify({ token: currentAccessToken() ?? "", organization_id: orgId }));
      own.onmessage = ({ data }) => {
        if (own !== socket) return;
        listen();
        if (data === "here") return;
        if (data === "ready") {
          failures = 0;
          setConnection("live");
        }
        changed.current();
      };
      own.onclose = async ({ code }) => {
        if (own !== socket) return;
        if (code !== 4401) return lose();
        // The access token has expired, which is normal on a page that stays open.
        let signedIn = true;
        try {
          signedIn = await refreshSession();
        } catch {
          setConnection("lost");
        }
        if (stopped || own !== socket) return;
        if (signedIn) return again();
        clearTimeout(timer);
        setConnection("lost");
      };
    }

    const wentOffline = () => {
      drop();
      lose();
    };
    const cameBack = () => {
      failures = 0;
      clearTimeout(timer);
      open();
    };
    window.addEventListener("offline", wentOffline);
    window.addEventListener("online", cameBack);
    open();
    return () => {
      stopped = true;
      clearTimeout(timer);
      drop();
      window.removeEventListener("offline", wentOffline);
      window.removeEventListener("online", cameBack);
    };
  }, [orgId]);

  return connection;
}
