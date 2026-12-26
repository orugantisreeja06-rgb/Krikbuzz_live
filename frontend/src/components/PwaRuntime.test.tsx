import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { PwaRuntime } from "@/components/PwaRuntime";

describe("PwaRuntime network state", () => {
  let onlineDescriptor: PropertyDescriptor | undefined;

  afterEach(() => {
    cleanup();
    if (onlineDescriptor) {
      Object.defineProperty(navigator, "onLine", onlineDescriptor);
    }
  });

  it("shows that live interactions are unavailable offline and clears on reconnect", () => {
    onlineDescriptor = Object.getOwnPropertyDescriptor(navigator, "onLine");
    Object.defineProperty(navigator, "onLine", {
      configurable: true,
      value: true,
    });
    render(<PwaRuntime />);

    Object.defineProperty(navigator, "onLine", {
      configurable: true,
      value: false,
    });
    fireEvent(window, new Event("offline"));
    expect(screen.getByRole("status").textContent).toContain(
      "Live updates, chat, and predictions require a connection.",
    );

    Object.defineProperty(navigator, "onLine", {
      configurable: true,
      value: true,
    });
    fireEvent(window, new Event("online"));
    expect(screen.queryByRole("status")).toBeNull();
  });
});
