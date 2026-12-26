"use client";

import Link from "next/link";
import { useState } from "react";
import { ApiError, apiFetch, apiPaths } from "@/lib/api";
import { useAuthUser } from "@/hooks/useAuthUser";

export default function AdminPage() {
  const user = useAuthUser();
  const [working, setWorking] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function startSimulation() {
    setWorking(true);
    setMessage(null);
    setError(null);
    try {
      const response = await apiFetch<{ match_id: string; status: string }>(
        apiPaths.simulate("demo"),
        { method: "POST" },
      );
      setMessage(`Simulation for ${response.match_id} is ${response.status}.`);
    } catch (startError) {
      setError(
        startError instanceof ApiError
          ? startError.message
          : "The simulation could not be started.",
      );
    } finally {
      setWorking(false);
    }
  }

  return (
    <main className="page-shell narrow-shell">
      <section className="panel admin-card">
        <p className="eyebrow">Operations</p>
        <h1>Admin controls</h1>
        <p className="muted-copy">
          The demo match simulator starts automatically. This control asks the
          backend to ensure it is running.
        </p>
        {user?.role === "admin" ? (
          <button
            className="button button-primary"
            disabled={working}
            onClick={() => void startSimulation()}
          >
            {working ? "Starting..." : "Ensure demo simulation is running"}
          </button>
        ) : user ? (
          <div className="notice-box">
            <p>Signed in as a fan. Admin access must be assigned by an operator.</p>
            <Link className="text-link" href="/match/demo">Return to the match</Link>
          </div>
        ) : (
          <div className="notice-box">
            <p>Sign in with an admin account to use simulation controls.</p>
            <Link className="text-link" href="/login">Log in</Link>
          </div>
        )}
        {message && <p className="success-text" role="status">{message}</p>}
        {error && <p className="error-text" role="alert">{error}</p>}
      </section>
    </main>
  );
}
