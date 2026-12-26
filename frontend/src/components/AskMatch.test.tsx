import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AskMatch } from "@/components/AskMatch";

type MockSpeechResult = {
  isFinal: boolean;
  0: { transcript: string };
};

type MockSpeechEvent = {
  resultIndex: number;
  results: MockSpeechResult[];
};

class MockSpeechRecognition {
  static instance: MockSpeechRecognition | null = null;
  lang = "";
  interimResults = true;
  continuous = true;
  onstart: (() => void) | null = null;
  onspeechend: (() => void) | null = null;
  onresult: ((event: MockSpeechEvent) => void) | null = null;
  onerror: ((event: { error: string }) => void) | null = null;
  onend: (() => void) | null = null;
  start = vi.fn(() => this.onstart?.());
  stop = vi.fn(() => this.onend?.());

  constructor() {
    MockSpeechRecognition.instance = this;
  }
}

function installSpeechRecognition() {
  MockSpeechRecognition.instance = null;
  vi.stubGlobal("SpeechRecognition", MockSpeechRecognition);
}

describe("AskMatch voice input", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            answer: "The teams playing are Home XI and Away XI.",
            available: true,
          }),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          },
        ),
      ),
    );
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("shows unsupported-browser guidance when speech recognition is absent", async () => {
    render(<AskMatch matchId="demo" />);

    expect(
      await screen.findByText(/Unsupported browser: voice input is unavailable/i),
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Start voice recognition" }).hasAttribute(
        "disabled",
      ),
    ).toBe(true);
  });

  it("shows listening when microphone access is granted", async () => {
    installSpeechRecognition();
    render(<AskMatch matchId="demo" />);

    fireEvent.click(
      await screen.findByRole("button", { name: "Start voice recognition" }),
    );

    expect(await screen.findByText(/Listening\./)).toBeTruthy();
    expect(MockSpeechRecognition.instance?.start).toHaveBeenCalledTimes(1);

    act(() => MockSpeechRecognition.instance?.onspeechend?.());
    expect(await screen.findByText("Processing speech...")).toBeTruthy();

    act(() => MockSpeechRecognition.instance?.onend?.());
  });

  it("reports denied microphone permission", async () => {
    installSpeechRecognition();
    render(<AskMatch matchId="demo" />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Start voice recognition" }),
    );

    act(() => {
      MockSpeechRecognition.instance?.onerror?.({ error: "not-allowed" });
      MockSpeechRecognition.instance?.onend?.();
    });

    expect((await screen.findByRole("alert")).textContent).toContain(
      "Microphone permission denied.",
    );
  });

  it("does not submit or replace the question when speech is empty", async () => {
    installSpeechRecognition();
    render(<AskMatch matchId="demo" />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Start voice recognition" }),
    );

    act(() => MockSpeechRecognition.instance?.onend?.());

    expect(
      await screen.findByText(/No speech was recognized/),
    ).toBeTruthy();
    expect((screen.getByLabelText("Your question") as HTMLInputElement).value).toBe(
      "",
    );
    expect(screen.getByRole("button", { name: "Ask" }).hasAttribute("disabled")).toBe(
      true,
    );
    expect(fetch).not.toHaveBeenCalled();
  });

  it("ignores interim speech without submitting it", async () => {
    installSpeechRecognition();
    render(<AskMatch matchId="demo" />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Start voice recognition" }),
    );

    act(() => {
      MockSpeechRecognition.instance?.onresult?.({
        resultIndex: 0,
        results: [{ isFinal: false, 0: { transcript: "Which teams are playing?" } }],
      });
      MockSpeechRecognition.instance?.onend?.();
    });

    expect((screen.getByLabelText("Your question") as HTMLInputElement).value).toBe(
      "",
    );
    expect(fetch).not.toHaveBeenCalled();
  });

  it("puts final speech in the input and submits only when Ask is selected", async () => {
    installSpeechRecognition();
    render(<AskMatch matchId="demo" />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Start voice recognition" }),
    );

    act(() => {
      MockSpeechRecognition.instance?.onresult?.({
        resultIndex: 0,
        results: [{ isFinal: true, 0: { transcript: "Which teams are playing?" } }],
      });
      MockSpeechRecognition.instance?.onend?.();
    });

    const input = screen.getByLabelText("Your question") as HTMLInputElement;
    expect(input.value).toBe("Which teams are playing?");
    expect(fetch).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Ask" }));

    expect(
      await screen.findByText("The teams playing are Home XI and Away XI."),
    ).toBeTruthy();
    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining("/api/matches/demo/ask"),
      expect.objectContaining({
        body: JSON.stringify({ question: "Which teams are playing?" }),
      }),
    );
  });

  it("allows keyboard-accessible stopping of voice recognition", async () => {
    installSpeechRecognition();
    render(<AskMatch matchId="demo" />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Start voice recognition" }),
    );

    fireEvent.click(
      await screen.findByRole("button", { name: "Stop voice recognition" }),
    );

    expect(MockSpeechRecognition.instance?.stop).toHaveBeenCalledTimes(1);
  });
});
