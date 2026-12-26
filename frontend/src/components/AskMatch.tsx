"use client";

import {
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type FormEvent,
} from "react";
import { ApiError, apiFetch, apiPaths, jsonRequest } from "@/lib/api";
import type { AskResponse } from "@/lib/types";

type SpeechRecognitionAlternativeLike = { transcript: string };
type SpeechRecognitionResultLike = ArrayLike<SpeechRecognitionAlternativeLike> & {
  isFinal: boolean;
};
type SpeechRecognitionEventLike = {
  resultIndex: number;
  results: ArrayLike<SpeechRecognitionResultLike>;
};
type SpeechRecognitionErrorEventLike = { error: string };

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onstart: (() => void) | null;
  onspeechend: (() => void) | null;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort?(): void;
}

type SpeechRecognitionConstructor = new () => SpeechRecognitionLike;
type SpeechRecognitionWindow = Window & {
  SpeechRecognition?: SpeechRecognitionConstructor;
  webkitSpeechRecognition?: SpeechRecognitionConstructor;
};

type VoiceState =
  | "idle"
  | "listening"
  | "processing"
  | "unsupported"
  | "permission-denied";

function getSpeechRecognitionConstructor(): SpeechRecognitionConstructor | null {
  if (typeof window === "undefined") {
    return null;
  }
  const speechWindow = window as SpeechRecognitionWindow;
  return speechWindow.SpeechRecognition ?? speechWindow.webkitSpeechRecognition ?? null;
}

function subscribeToSpeechSupport() {
  return () => {};
}

function getSpeechSupportSnapshot() {
  return getSpeechRecognitionConstructor() !== null;
}

export function AskMatch({ matchId }: { matchId: string }) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<AskResponse | null>(null);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [isRecognizing, setIsRecognizing] = useState(false);
  const [voiceMessage, setVoiceMessage] = useState<string | null>(null);
  const speechRecognitionSupported = useSyncExternalStore(
    subscribeToSpeechSupport,
    getSpeechSupportSnapshot,
    () => false,
  );
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const recognizedPartsRef = useRef<string[]>([]);
  const receivedFinalSpeechRef = useRef(false);
  const recognitionErrorRef = useRef(false);

  useEffect(() => {
    return () => {
      const recognition = recognitionRef.current;
      recognitionRef.current = null;
      if (recognition) {
        recognition.onend = null;
        recognition.abort?.();
      }
    };
  }, []);

  function toggleVoiceRecognition() {
    const currentRecognition = recognitionRef.current;
    if (currentRecognition) {
      setVoiceMessage(null);
      setVoiceState("processing");
      currentRecognition.stop();
      return;
    }

    const SpeechRecognition = getSpeechRecognitionConstructor();
    if (!SpeechRecognition) {
      setVoiceState("unsupported");
      setVoiceMessage(
        "Unsupported browser: voice input is unavailable. Type your question instead.",
      );
      return;
    }

    const recognition = new SpeechRecognition();
    recognitionRef.current = recognition;
    setIsRecognizing(true);
    recognizedPartsRef.current = [];
    receivedFinalSpeechRef.current = false;
    recognitionErrorRef.current = false;
    setVoiceMessage(null);
    setVoiceState("processing");

    recognition.lang = "en-US";
    recognition.interimResults = false;
    recognition.continuous = false;
    recognition.onstart = () => setVoiceState("listening");
    recognition.onspeechend = () => setVoiceState("processing");
    recognition.onresult = (event) => {
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const result = event.results[index];
        if (result.isFinal) {
          recognizedPartsRef.current[index] = result[0]?.transcript ?? "";
        }
      }
      const transcript = recognizedPartsRef.current
        .filter(Boolean)
        .join(" ")
        .trim()
        .slice(0, 500)
        .trim();
      if (transcript) {
        receivedFinalSpeechRef.current = true;
        setQuestion(transcript);
        setVoiceState("processing");
        setVoiceMessage("Speech added to the question. Review it, then select Ask.");
      }
    };
    recognition.onerror = (event) => {
      recognitionErrorRef.current = true;
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        setVoiceState("permission-denied");
        setVoiceMessage(
          "Microphone permission denied. Allow microphone access and try again.",
        );
      } else if (event.error === "no-speech") {
        setVoiceState("idle");
        setVoiceMessage(
          "No speech was recognized. Type a question or try the microphone again.",
        );
      } else if (event.error !== "aborted") {
        setVoiceState("idle");
        setVoiceMessage(
          "Voice input could not be completed. Type your question and try again.",
        );
      }
    };
    recognition.onend = () => {
      if (recognitionRef.current === recognition) {
        recognitionRef.current = null;
      }
      setIsRecognizing(false);
      setVoiceState((current) =>
        current === "permission-denied" || current === "unsupported"
          ? current
          : "idle",
      );
      if (!receivedFinalSpeechRef.current && !recognitionErrorRef.current) {
        setVoiceMessage(
          "No speech was recognized. Type a question or try the microphone again.",
        );
      }
    };

    try {
      recognition.start();
    } catch (startError) {
      recognitionRef.current = null;
      setIsRecognizing(false);
      if (
        startError instanceof DOMException &&
        (startError.name === "NotAllowedError" || startError.name === "SecurityError")
      ) {
        setVoiceState("permission-denied");
        setVoiceMessage(
          "Microphone permission denied. Allow microphone access and try again.",
        );
      } else {
        setVoiceState("idle");
        setVoiceMessage(
          "Voice input could not be started. Type your question and try again.",
        );
      }
    }
  }

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = question.trim();
    if (!trimmed) {
      return;
    }
    setAsking(true);
    setError(null);
    setAnswer(null);
    try {
      const response = await apiFetch<AskResponse>(
        apiPaths.ask(matchId),
        jsonRequest({ question: trimmed }),
      );
      setAnswer(response);
    } catch (askError) {
      setError(
        askError instanceof ApiError
          ? askError.message
          : "The match could not answer right now.",
      );
    } finally {
      setAsking(false);
    }
  }

  return (
    <section className="panel section-card" aria-labelledby="ask-heading">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Facts from the scorecard</p>
          <h2 id="ask-heading">Ask the Match</h2>
        </div>
        <span className="ai-mark" aria-hidden="true">AI</span>
      </div>
      <p className="muted-copy">
        Ask about the teams, current innings, score, overs, run rate, or latest delivery.
      </p>
      <div className="ask-controls">
        <form className="ask-form" onSubmit={ask}>
          <label className="sr-only" htmlFor="match-question">Your question</label>
          <input
            id="match-question"
            maxLength={500}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="How many runs so far?"
          />
          <button
            className="button button-primary"
            disabled={
              asking || !question.trim() || isRecognizing
            }
          >
            {asking ? "Checking..." : "Ask"}
          </button>
        </form>
        <button
          className="button button-secondary ask-voice-button"
          type="button"
          aria-label={
            isRecognizing
              ? "Stop voice recognition"
              : "Start voice recognition"
          }
          disabled={asking || !speechRecognitionSupported}
          onClick={toggleVoiceRecognition}
        >
          {isRecognizing
            ? "Stop listening"
            : "Use microphone"}
        </button>
      </div>
      {voiceState === "listening" && (
        <p className="voice-status" role="status" aria-live="polite">
          Listening. Speak your question, then stop when finished.
        </p>
      )}
      {voiceState === "processing" && !asking && (
        <p className="voice-status" role="status" aria-live="polite">
          Processing speech...
        </p>
      )}
      {(!speechRecognitionSupported || voiceState === "unsupported") && (
        <p className="voice-status" role="status" aria-live="polite">
          {voiceMessage ??
            "Unsupported browser: voice input is unavailable. Type your question instead."}
        </p>
      )}
      {voiceState === "permission-denied" && (
        <p className="error-text" role="alert">
          {voiceMessage ?? "Microphone permission denied."}
        </p>
      )}
      {voiceState === "idle" && voiceMessage && (
        <p className="voice-status" role="status" aria-live="polite">
          {voiceMessage}
        </p>
      )}
      {asking && (
        <p className="voice-status" role="status" aria-live="polite">
          Processing your question...
        </p>
      )}
      {answer && (
        <p
          className={`answer-box ${answer.available ? "" : "answer-unavailable"}`}
          role="status"
        >
          {answer.answer}
        </p>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
      <p className="fine-print">Answers are limited to information in stored match data.</p>
    </section>
  );
}
