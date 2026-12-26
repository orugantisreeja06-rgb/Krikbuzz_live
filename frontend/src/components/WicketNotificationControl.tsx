"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { scoreFromBalls } from "@/lib/score";
import type { Ball, Match } from "@/lib/types";

type NotificationPermissionState =
  | NotificationPermission
  | "unsupported"
  | "unknown";

type NotificationSettings = {
  permission: NotificationPermissionState;
  enabled: boolean;
};

type WicketNotificationControlProps = {
  match: Match;
  balls: Ball[];
  liveWickets: Ball[];
};

function preferenceKey(matchId: string) {
  return `krikbuzz:wicket-notifications:enabled:${matchId}`;
}

function notifiedKey(matchId: string) {
  return `krikbuzz:wicket-notifications:sent:${matchId}`;
}

function settingsEvent(matchId: string) {
  return `krikbuzz:wicket-notifications:change:${matchId}`;
}

function subscribeToSettings(matchId: string, onChange: () => void) {
  const eventName = settingsEvent(matchId);
  window.addEventListener("storage", onChange);
  window.addEventListener(eventName, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(eventName, onChange);
  };
}

function getSettingsSnapshot(matchId: string) {
  if (typeof window === "undefined") {
    return "unknown|disabled";
  }
  if (typeof window.Notification === "undefined") {
    return "unsupported|disabled";
  }

  let enabled = false;
  try {
    enabled = localStorage.getItem(preferenceKey(matchId)) === "enabled";
  } catch {
    console.warn("Wicket notification preference could not be read.");
  }
  return `${window.Notification.permission}|${enabled ? "enabled" : "disabled"}`;
}

function parseSettingsSnapshot(snapshot: string): NotificationSettings {
  const [permissionValue, preferenceValue] = snapshot.split("|");
  const permission: NotificationPermissionState =
    permissionValue === "default" ||
    permissionValue === "granted" ||
    permissionValue === "denied" ||
    permissionValue === "unsupported"
      ? permissionValue
      : "unknown";
  return {
    permission,
    enabled: preferenceValue === "enabled" && permission === "granted",
  };
}

function savePreference(matchId: string, enabled: boolean) {
  try {
    localStorage.setItem(
      preferenceKey(matchId),
      enabled ? "enabled" : "disabled",
    );
  } catch {
    console.warn("Wicket notification preference could not be saved.");
  }
  window.dispatchEvent(new Event(settingsEvent(matchId)));
}

function savedWicketSequences(matchId: string): number[] {
  try {
    const value = localStorage.getItem(notifiedKey(matchId));
    if (!value) {
      return [];
    }
    const parsed: unknown = JSON.parse(value);
    return Array.isArray(parsed)
      ? parsed.filter(
          (sequence): sequence is number =>
            Number.isInteger(sequence) && sequence > 0,
        )
      : [];
  } catch {
    console.warn("Saved wicket notification history could not be read.");
    return [];
  }
}

function saveWicketSequence(matchId: string, sequences: Set<number>) {
  try {
    localStorage.setItem(
      notifiedKey(matchId),
      JSON.stringify([...sequences]),
    );
  } catch {
    console.warn("Wicket notification history could not be saved.");
  }
}

async function showWicketNotification(
  title: string,
  body: string,
  matchId: string,
  sequence: number,
) {
  const options: NotificationOptions = {
    body,
    tag: `wicket-${matchId}-${sequence}`,
    data: { matchId, sequence },
  };

  if ("serviceWorker" in navigator) {
    try {
      const registration = await navigator.serviceWorker.ready;
      if (typeof registration.showNotification === "function") {
        await registration.showNotification(title, options);
        return;
      }
    } catch {
      console.warn("Service-worker wicket notification failed.");
    }
  }

  try {
    new Notification(title, options);
  } catch {
    console.warn("Browser wicket notification could not be displayed.");
  }
}

export function WicketNotificationControl({
  match,
  balls,
  liveWickets,
}: WicketNotificationControlProps) {
  const settingsSnapshot = useSyncExternalStore(
    (onChange) => subscribeToSettings(match.id, onChange),
    () => getSettingsSnapshot(match.id),
    () => "unknown|disabled",
  );
  const { permission, enabled } = parseSettingsSnapshot(settingsSnapshot);
  const preferenceReady = permission !== "unknown";
  const [requesting, setRequesting] = useState(false);
  const [permissionError, setPermissionError] = useState(false);
  const processedSequences = useRef(new Set<number>());

  useEffect(() => {
    processedSequences.current = new Set(savedWicketSequences(match.id));
  }, [match.id]);

  useEffect(() => {
    if (!preferenceReady) {
      return;
    }

    for (const wicket of liveWickets) {
      if (processedSequences.current.has(wicket.sequence)) {
        continue;
      }
      processedSequences.current.add(wicket.sequence);
      saveWicketSequence(match.id, processedSequences.current);

      if (!enabled || permission !== "granted") {
        continue;
      }

      const title =
        match.home_team && match.away_team
          ? `Wicket · ${match.home_team} vs ${match.away_team}`
          : "Wicket recorded";
      const throughWicket = balls.filter(
        (ball) => ball.sequence <= wicket.sequence,
      );
      const score = throughWicket.length
        ? scoreFromBalls(throughWicket, match.score)
        : null;
      const details = [`Innings ${wicket.innings}`];
      if (score) {
        details.push(
          `${score.runs}/${score.wickets} after ${score.overs} overs`,
        );
      }

      void showWicketNotification(
        title,
        details.join(" · "),
        match.id,
        wicket.sequence,
      );
    }
  }, [balls, enabled, liveWickets, match, permission, preferenceReady]);

  async function toggleNotifications() {
    if (enabled) {
      setPermissionError(false);
      savePreference(match.id, false);
      return;
    }

    if (
      typeof window === "undefined" ||
      typeof window.Notification === "undefined"
    ) {
      return;
    }

    setRequesting(true);
    setPermissionError(false);
    try {
      const nextPermission = await window.Notification.requestPermission();
      savePreference(match.id, nextPermission === "granted");
    } catch {
      setPermissionError(true);
      console.warn("Browser notification permission could not be requested.");
    } finally {
      setRequesting(false);
    }
  }

  const status =
    permission === "unsupported"
      ? "Browser notifications are not supported in this browser."
      : permission === "denied"
        ? "Notifications are blocked. Change this site’s permission in your browser settings."
        : permissionError
          ? "Notification permission could not be requested. Try again."
        : enabled
          ? "Wicket notifications are enabled."
          : preferenceReady
            ? "Wicket notifications are off."
            : "Checking notification support...";

  return (
    <section
      className="panel section-card wicket-notification-card"
      aria-labelledby="wicket-notifications-heading"
    >
      <div className="section-heading">
        <div>
          <p className="eyebrow">Match alerts</p>
          <h2 id="wicket-notifications-heading">Wicket notifications</h2>
        </div>
      </div>
      <p className="muted-copy" id="wicket-notifications-description">
        Get a browser notification when a new wicket is recorded.
      </p>
      <div className="wicket-notification-actions">
        <button
          className="button button-secondary"
          type="button"
          aria-describedby="wicket-notifications-description wicket-notifications-status"
          disabled={
            !preferenceReady ||
            requesting ||
            permission === "unsupported" ||
            permission === "denied"
          }
          onClick={() => void toggleNotifications()}
        >
          {requesting
            ? "Requesting permission..."
            : enabled
              ? "Disable notifications"
              : "Enable notifications"}
        </button>
        <p
          className="fine-print"
          id="wicket-notifications-status"
          role="status"
          aria-live="polite"
        >
          {status}
        </p>
      </div>
    </section>
  );
}
