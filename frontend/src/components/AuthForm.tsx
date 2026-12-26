"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { ApiError, apiFetch, jsonRequest } from "@/lib/api";
import { setAuth } from "@/lib/auth";
import type { AuthResponse } from "@/lib/types";

export function AuthForm({ mode }: { mode: "login" | "signup" }) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isSignup = mode === "signup";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const response = await apiFetch<AuthResponse>(
        isSignup ? "/api/auth/signup" : "/api/auth/login",
        jsonRequest(
          isSignup ? { email, name, password } : { email, password },
        ),
      );
      setAuth(response);
      router.push("/match/demo");
      router.refresh();
    } catch (submitError) {
      setError(
        submitError instanceof ApiError
          ? submitError.message
          : "Your account request could not be completed.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-card panel">
        <p className="eyebrow">{isSignup ? "Join the match" : "Welcome back"}</p>
        <h1>{isSignup ? "Create your fan account" : "Log in to Krikbuzz"}</h1>
        <p className="muted-copy">
          {isSignup
            ? "Make predictions, join the chat, and climb the leaderboard."
            : "Get back to your predictions and match chat."}
        </p>
        <form className="auth-form" onSubmit={submit}>
          {isSignup && (
            <div className="form-field">
              <label htmlFor="auth-name">Display name</label>
              <input
                id="auth-name"
                name="name"
                autoComplete="name"
                maxLength={100}
                required
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            </div>
          )}
          <div className="form-field">
            <label htmlFor="auth-email">Email</label>
            <input
              id="auth-email"
              name="email"
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </div>
          <div className="form-field">
            <label htmlFor="auth-password">Password</label>
            <input
              id="auth-password"
              name="password"
              type="password"
              autoComplete={isSignup ? "new-password" : "current-password"}
              minLength={isSignup ? 8 : 1}
              maxLength={72}
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
            {isSignup && <small>Use at least 8 characters.</small>}
          </div>
          <button
            className="button button-primary button-full"
            disabled={submitting}
          >
            {submitting
              ? "Please wait..."
              : isSignup
                ? "Create account"
                : "Log in"}
          </button>
          {error && <p className="error-text" role="alert">{error}</p>}
        </form>
        <p className="auth-switch">
          {isSignup ? "Already a fan?" : "New to Krikbuzz?"}{" "}
          <Link className="text-link" href={isSignup ? "/login" : "/signup"}>
            {isSignup ? "Log in" : "Create an account"}
          </Link>
        </p>
        <p className="fine-print">
          New accounts receive the fan role. Admin access is assigned separately.
        </p>
      </section>
    </main>
  );
}
