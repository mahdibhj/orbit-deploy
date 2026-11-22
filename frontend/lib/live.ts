"use client";

import { useEffect, useRef, useState } from "react";

/**
 * A live channel from the backend (`/ws/...`), same origin as the page so the session cookie authenticates it.
 * Under `next dev` (no proxy) the socket never opens: `connected` stays false and the callers keep polling.
 */
export function useLive<T = unknown>(path: string | null, onMessage: (message: T) => void) {
  const [connected, setConnected] = useState(false);
  const handler = useRef(onMessage);
  handler.current = onMessage;

  useEffect(() => {
    if (!path || typeof window === "undefined") return;
    let socket: WebSocket | null = null;
    let closed = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let attempts = 0;

    const open = () => {
      const scheme = window.location.protocol === "https:" ? "wss" : "ws";
      try {
        socket = new WebSocket(`${scheme}://${window.location.host}${path}`);
      } catch {
        return;
      }
      socket.onopen = () => {
        attempts = 0;
        setConnected(true);
      };
      socket.onmessage = (event) => {
        try {
          handler.current(JSON.parse(event.data) as T);
        } catch {
          /* not JSON: ignore */
        }
      };
      socket.onclose = () => {
        setConnected(false);
        if (!closed && attempts < 6) {
          attempts += 1;
          retry = setTimeout(open, Math.min(1000 * 2 ** attempts, 15000));
        }
      };
    };
    open();
    return () => {
      closed = true;
      if (retry) clearTimeout(retry);
      socket?.close();
    };
  }, [path]);

  return connected;
}
