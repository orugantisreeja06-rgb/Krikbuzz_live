"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { apiFetch, apiPaths } from "@/lib/api";
import type { Ball, ChatMessage, Match, MatchSocketEvent } from "@/lib/types";
import { useWebSocket } from "@/hooks/useWebSocket";
import { scoreFromBalls } from "@/lib/score";

function appendUniqueBall(balls: Ball[], incoming: Ball): Ball[] {
  const existingIndex = balls.findIndex(
    (ball) => ball.sequence === incoming.sequence,
  );
  if (existingIndex >= 0) {
    const updated = [...balls];
    updated[existingIndex] = {
      ...updated[existingIndex],
      ...incoming,
      commentary: incoming.commentary ?? updated[existingIndex].commentary,
    };
    return updated;
  }
  return [...balls, incoming].sort((left, right) => left.sequence - right.sequence);
}

export function useMatch(matchId: string) {
  const [sourceMatch, setSourceMatch] = useState<Match | null>(null);
  const [balls, setBalls] = useState<Ball[]>([]);
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const pendingCommentary = useRef(new Map<number, string>());

  const handleEvent = useCallback((event: MatchSocketEvent) => {
    if (event.type === "ball") {
      setBalls((current) => {
        const ball = pendingCommentary.current.has(event.data.sequence)
          ? {
              ...event.data,
              commentary: pendingCommentary.current.get(event.data.sequence) ?? null,
            }
          : event.data;
        pendingCommentary.current.delete(event.data.sequence);
        return appendUniqueBall(current, ball);
      });
    } else if (event.type === "commentary") {
      setBalls((current) => {
        if (current.some((ball) => ball.sequence === event.data.sequence)) {
          return current.map((ball) =>
            ball.sequence === event.data.sequence
              ? { ...ball, commentary: event.data.commentary }
              : ball,
          );
        }
        pendingCommentary.current.set(
          event.data.sequence,
          event.data.commentary,
        );
        return current;
      });
    } else {
      setChatMessages((current) => {
        if (current.some((message) => message.id === event.data.id)) {
          return current;
        }
        return [...current.slice(-99), event.data];
      });
    }
  }, []);

  const connection = useWebSocket({ matchId, onEvent: handleEvent });

  useEffect(() => {
    let active = true;
    pendingCommentary.current.clear();

    async function load() {
      try {
        const [matches, storedBalls] = await Promise.all([
          apiFetch<Match[]>(apiPaths.matches),
          apiFetch<Ball[]>(apiPaths.balls(matchId)),
        ]);
        if (!active) {
          return;
        }
        const match = matches.find((item) => item.id === matchId);
        if (!match) {
          throw new Error("Match not found.");
        }
        setSourceMatch(match);
        setBalls((current) => {
          const merged = storedBalls.reduce(appendUniqueBall, current);
          return merged;
        });
      } catch (loadError) {
        if (active) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : "The match could not be loaded.",
          );
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }

    void load();
    return () => {
      active = false;
    };
  }, [matchId]);

  const match = useMemo(
    () =>
      sourceMatch
        ? { ...sourceMatch, score: scoreFromBalls(balls, sourceMatch.score) }
        : null,
    [balls, sourceMatch],
  );

  return { match, balls, chatMessages, loading, error, connection };
}
