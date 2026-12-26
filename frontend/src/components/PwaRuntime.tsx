"use client";

import { useEffect, useSyncExternalStore } from "react";
import { registerPwaServiceWorker } from "@/lib/pwa";

function subscribeToConnectivity(onChange: () => void) {
  window.addEventListener("online", onChange);
  window.addEventListener("offline", onChange);
  return () => {
    window.removeEventListener("online", onChange);
    window.removeEventListener("offline", onChange);
  };
}

function getOnlineStatus() {
  return navigator.onLine;
}

export function PwaRuntime() {
  const online = useSyncExternalStore(
    subscribeToConnectivity,
    getOnlineStatus,
    () => true,
  );

  useEffect(() => {
    if (process.env.NODE_ENV === "production") {
      void registerPwaServiceWorker().catch(() => {
        console.warn("Krikbuzz offline support could not be initialized.");
      });
    }
  }, []);

  if (online) {
    return null;
  }

  return (
    <div className="offline-banner" role="status" aria-live="polite">
      Offline. Live updates, chat, and predictions require a connection.
      Previously cached demo scorecards are read-only and may be stale.
    </div>
  );
}
