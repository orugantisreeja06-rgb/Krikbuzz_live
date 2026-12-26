import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FanChat } from "@/components/FanChat";
import { Navbar } from "@/components/Navbar";
import { clearToken, setAuth } from "@/lib/auth";

describe("FanChat authentication", () => {
  beforeEach(() => {
    clearToken();
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("does not render a message form for a logged-out user", () => {
    render(<FanChat matchId="demo" messages={[]} />);

    expect(screen.queryByLabelText("Write a message")).toBeNull();
    expect(screen.getByRole("link", { name: "Log in" })).toBeTruthy();
  });

  it("sends a bearer token and clears stale moderation errors on logout", async () => {
    setAuth({
      access_token: "test-fan-token",
      token_type: "bearer",
      user: {
        id: 1,
        email: "fan@example.com",
        name: "Fan",
        role: "fan",
      },
    });
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({ detail: "Chat moderation is temporarily unavailable." }),
        {
          status: 503,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    render(
      <>
        <Navbar />
        <FanChat matchId="demo" messages={[]} />
      </>,
    );

    fireEvent.change(screen.getByLabelText("Write a message"), {
      target: { value: "A good shot!" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain(
      "Chat moderation is temporarily unavailable.",
    );
    const requestHeaders = fetchMock.mock.calls[0][1]?.headers as Headers;
    expect(requestHeaders.get("Authorization")).toBe("Bearer test-fan-token");

    fireEvent.click(screen.getByRole("button", { name: "Log out" }));

    await waitFor(() => {
      expect(screen.queryByRole("alert")).toBeNull();
      expect(screen.queryByLabelText("Write a message")).toBeNull();
    });
  });
});
