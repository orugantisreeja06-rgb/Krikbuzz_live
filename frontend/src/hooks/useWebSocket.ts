"use client";

import { useEffect, useRef, useState } from "react";
import { apiPaths } from "@/lib/api";
import type { Ball, ChatMessage, CommentaryEvent, MatchSocketEvent } from "@/lib/types";

export type UseWebSocketArgs = {
  matchId: string;
  since?: number;
  enabled?: boolean;
  onEvent: (event: MatchSocketEvent) => void;
};

export type ConnectionStatus =
  | "connecting"
  | "connected"
  | "reconnecting"
  | "disconnected";

function decodeEvent(value: unknown): MatchSocketEvent | null {
  if (value === null || typeof value !== "object" || !("type" in value) || !("data" in value)) {
    return null;
  }
  const data = value.data;
  if (value.type === "ball" && isBall(data)) {
    return { type: "ball", data };
  }
  if (value.type === "chat" && isChatMessage(data)) {
    return { type: "chat", data };
  }
  if (value.type === "commentary" && isCommentary(data)) {
    return { type: "commentary", data };
  }
  return null;
}

function isBall(value: unknown): value is Ball {
  return (
    value !== null &&
    typeof value === "object" &&
    "sequence" in value &&
    typeof value.sequence === "number" &&
    "total_runs" in value &&
    typeof value.total_runs === "number" &&
    "is_legal" in value &&
    typeof value.is_legal === "boolean"
  );
}

function isChatMessage(value: unknown): value is ChatMessage {
  return (
    value !== null &&
    typeof value === "object" &&
    "id" in value &&
    typeof value.id === "number" &&
    "message" in value &&
    typeof value.message === "string" &&
    "name" in value &&
    typeof value.name === "string"
  );
}

function isCommentary(value: unknown): value is CommentaryEvent {
  return (
    value !== null &&
    typeof value === "object" &&
    "sequence" in value &&
    typeof value.sequence === "number" &&
    "commentary" in value &&
    typeof value.commentary === "string"
  );
}

export function useWebSocket({
  matchId,
  since = 0,
  enabled = true,
  onEvent,
}: UseWebSocketArgs): ConnectionStatus {
  const [status, setStatus] = useState<ConnectionStatus>("connecting");
  const onEventRef = useRef(onEvent);
  const latestSequence = useRef(since);

  useEffect(() => {
    onEventRef.current = onEvent;
  }, [onEvent]);

  useEffect(() => {
    latestSequence.current = Math.max(latestSequence.current, since);
  }, [since]);

  useEffect(() => {
    if (!enabled) {
      return;
    }
    let disposed = false;
    let socket: WebSocket | null = null;
    let reconnectTimer: number | undefined;
    let reconnectDelay = 500;

    const connect = () => {
      if (disposed) {
        return;
      }
      setStatus(reconnectDelay === 500 ? "connecting" : "reconnecting");
      const currentSocket = new WebSocket(
        apiPaths.websocket(matchId, latestSequence.current),
      );
      socket = currentSocket;

      currentSocket.onopen = () => {
        reconnectDelay = 500;
        setStatus("connected");
      };
      currentSocket.onmessage = (message) => {
        let payload: unknown;
        try {
          payload = JSON.parse(message.data);
        } catch {
          return;
        }
        const event = decodeEvent(payload);
        if (!event) {
          return;
        }
        if (event.type === "ball") {
          latestSequence.current = Math.max(
            latestSequence.current,
            event.data.sequence,
          );
        }
        onEventRef.current(event);
      };
      currentSocket.onerror = () => currentSocket.close();
      currentSocket.onclose = (event) => {
        if (disposed) {
          return;
        }
        if (event.code === 1008) {
          setStatus("disconnected");
          return;
        }
        setStatus("reconnecting");
        reconnectTimer = window.setTimeout(connect, reconnectDelay);
        reconnectDelay = Math.min(reconnectDelay * 2, 5000);
      };
    };

    const connectTimer = window.setTimeout(connect, 0);
    return () => {
      disposed = true;
      if (connectTimer !== undefined) {
        window.clearTimeout(connectTimer);
      }
      if (reconnectTimer !== undefined) {
        window.clearTimeout(reconnectTimer);
      }
      socket?.close();
    };
  }, [enabled, matchId]);

  return status;
}
