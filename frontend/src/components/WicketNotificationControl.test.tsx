import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { WicketNotificationControl } from "@/components/WicketNotificationControl";
import type { Ball, Match } from "@/lib/types";

class MockNotification {
  static permission: NotificationPermission = "default";
  static requestPermission = vi.fn<
    () => Promise<NotificationPermission>
  >();
  static instances: Array<{ title: string; options?: NotificationOptions }> = [];

  constructor(title: string, options?: NotificationOptions) {
    MockNotification.instances.push({ title, options });
  }
}

const match: Match = {
  id: "demo",
  home_team: "Home XI",
  away_team: "Away XI",
  status: "live",
  score: {
    innings: 1,
    runs: 0,
    wickets: 0,
    legal_balls: 0,
    overs: "0.0",
    run_rate: 0,
  },
};

const ordinaryBall: Ball = {
  sequence: 1,
  innings: 1,
  over_number: 1,
  ball_number: 1,
  batter: "Batter",
  bowler: "Bowler",
  runs_off_bat: 0,
  extras: 0,
  total_runs: 0,
  wickets: 0,
  delivery_type: "normal",
  is_legal: true,
  commentary: null,
  created_at: "2026-12-26T10:00:00Z",
};

const wicket: Ball = {
  ...ordinaryBall,
  sequence: 2,
  ball_number: 2,
  wickets: 1,
};

const originalServiceWorkerDescriptor = Object.getOwnPropertyDescriptor(
  navigator,
  "serviceWorker",
);

function setPermissionRequest(permission: NotificationPermission) {
  MockNotification.requestPermission = vi.fn(async () => {
    MockNotification.permission = permission;
    return permission;
  });
}

function setServiceWorker(showNotification: ReturnType<typeof vi.fn>) {
  Object.defineProperty(navigator, "serviceWorker", {
    configurable: true,
    value: {
      ready: Promise.resolve({ showNotification }),
    },
  });
}

function renderControl(liveWickets: Ball[] = [], balls: Ball[] = []) {
  return render(
    <WicketNotificationControl
      match={match}
      balls={balls}
      liveWickets={liveWickets}
    />,
  );
}

describe("WicketNotificationControl", () => {
  beforeEach(() => {
    localStorage.clear();
    MockNotification.permission = "default";
    MockNotification.instances = [];
    setPermissionRequest("granted");
    vi.stubGlobal("Notification", MockNotification);
    Reflect.deleteProperty(navigator, "serviceWorker");
  });

  afterEach(() => {
    cleanup();
    localStorage.clear();
    vi.unstubAllGlobals();
    if (originalServiceWorkerDescriptor) {
      Object.defineProperty(
        navigator,
        "serviceWorker",
        originalServiceWorkerDescriptor,
      );
    } else {
      Reflect.deleteProperty(navigator, "serviceWorker");
    }
  });

  it("requests permission after a click and shows a new wicket via the PWA worker", async () => {
    const showNotification = vi.fn().mockResolvedValue(undefined);
    setServiceWorker(showNotification);
    const view = renderControl([], [ordinaryBall, wicket]);

    const enable = await screen.findByRole<HTMLButtonElement>("button", {
      name: "Enable notifications",
    });
    await waitFor(() => expect(enable.disabled).toBe(false));
    expect(MockNotification.requestPermission).not.toHaveBeenCalled();

    fireEvent.click(enable);
    await screen.findByRole("button", { name: "Disable notifications" });

    view.rerender(
      <WicketNotificationControl
        match={match}
        balls={[ordinaryBall, wicket]}
        liveWickets={[wicket]}
      />,
    );

    await waitFor(() => expect(showNotification).toHaveBeenCalledTimes(1));
    const [title, options] = showNotification.mock.calls[0] as [
      string,
      NotificationOptions,
    ];
    expect(title).toContain("Home XI vs Away XI");
    expect(options.body).toContain("0/1 after 0.2 overs");
    expect(options.tag).toBe("wicket-demo-2");
    expect(options.body).not.toContain("Home XI");
    expect(options.body).not.toContain("Away XI");
  });

  it("does not alert for ordinary balls and deduplicates replayed wicket sequences", async () => {
    const showNotification = vi.fn().mockResolvedValue(undefined);
    setServiceWorker(showNotification);
    const view = renderControl();
    fireEvent.click(
      await screen.findByRole("button", { name: "Enable notifications" }),
    );
    await screen.findByRole("button", { name: "Disable notifications" });

    view.rerender(
      <WicketNotificationControl
        match={match}
        balls={[ordinaryBall]}
        liveWickets={[]}
      />,
    );
    expect(showNotification).not.toHaveBeenCalled();

    view.rerender(
      <WicketNotificationControl
        match={match}
        balls={[ordinaryBall, wicket]}
        liveWickets={[wicket]}
      />,
    );
    view.rerender(
      <WicketNotificationControl
        match={match}
        balls={[ordinaryBall, wicket]}
        liveWickets={[wicket, wicket]}
      />,
    );
    await waitFor(() => expect(showNotification).toHaveBeenCalledTimes(1));
  });

  it("handles denied permission without sending notifications", async () => {
    setPermissionRequest("denied");
    const showNotification = vi.fn();
    setServiceWorker(showNotification);
    renderControl([wicket], [ordinaryBall, wicket]);

    fireEvent.click(
      await screen.findByRole("button", { name: "Enable notifications" }),
    );

    expect(
      await screen.findByText(/Notifications are blocked/),
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Enable notifications" }),
    ).toHaveProperty("disabled", true);
    expect(showNotification).not.toHaveBeenCalled();
  });

  it("stops notifications when disabled", async () => {
    const showNotification = vi.fn().mockResolvedValue(undefined);
    setServiceWorker(showNotification);
    const view = renderControl();
    fireEvent.click(
      await screen.findByRole("button", { name: "Enable notifications" }),
    );
    fireEvent.click(
      await screen.findByRole("button", { name: "Disable notifications" }),
    );

    await screen.findByRole("button", { name: "Enable notifications" });
    view.rerender(
      <WicketNotificationControl
        match={match}
        balls={[ordinaryBall, wicket]}
        liveWickets={[wicket]}
      />,
    );
    await screen.findByText("Wicket notifications are off.");
    expect(screen.getByText("Wicket notifications are off.")).toBeTruthy();
    expect(showNotification).not.toHaveBeenCalled();
  });

  it("explains when browser notifications are unsupported", async () => {
    vi.stubGlobal("Notification", undefined);
    renderControl();

    expect(
      await screen.findByText(
        "Browser notifications are not supported in this browser.",
      ),
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Enable notifications" }),
    ).toHaveProperty("disabled", true);
  });
});
