import { useEffect, useRef, useState } from "react";

// The browser's built-in speech recognition (Chrome, Edge, Safari). No library, no key.
// TypeScript has no types for it, so only the few members we use are described here.
type Recognition = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  start(): void;
  stop(): void;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
};
type RecognitionCtor = new () => Recognition;

const Ctor: RecognitionCtor | undefined =
  typeof window === "undefined"
    ? undefined
    : (window as unknown as Record<string, RecognitionCtor>).SpeechRecognition ??
      (window as unknown as Record<string, RecognitionCtor>).webkitSpeechRecognition;

const ERRORS: Record<string, string> = {
  "not-allowed": "Microphone permission was denied. Allow it with the lock icon in the address bar.",
  "service-not-allowed": "Microphone permission was denied. Allow it with the lock icon in the address bar.",
  "no-speech": "I did not hear anything. Tap the microphone and try again.",
  "audio-capture": "No microphone was found.",
  network: "Voice input needs an internet connection (the browser sends the audio to its speech service).",
};

type Props = {
  disabled: boolean;
  onStart: () => void;
  onTranscript: (text: string) => void;
  onError: (message: string) => void;
};

export default function MicButton({ disabled, onStart, onTranscript, onError }: Props) {
  const [lang, setLang] = useState("bn-BD");
  const [listening, setListening] = useState(false);
  const rec = useRef<Recognition | null>(null);

  useEffect(() => () => rec.current?.stop(), []);
  useEffect(() => {
    if (disabled) rec.current?.stop();
  }, [disabled]);

  if (!Ctor) {
    return <span className="hint">Voice input needs Chrome, Edge or Safari.</span>;
  }

  const toggle = () => {
    if (listening) {
      rec.current?.stop();
      return;
    }
    const r = new Ctor();
    r.lang = lang;
    r.interimResults = true;   // show words while the farmer is still speaking
    r.continuous = false;      // one sentence or two, then it stops by itself
    r.onresult = (e) => {
      let text = "";
      for (let i = 0; i < e.results.length; i++) text += e.results[i][0].transcript;
      onTranscript(text);
    };
    r.onerror = (e) => onError(ERRORS[e.error] ?? `Voice input error: ${e.error}`);
    r.onend = () => setListening(false);
    rec.current = r;
    onStart();
    setListening(true);
    r.start();
  };

  return (
    <>
      <select
        className="lang"
        value={lang}
        onChange={(e) => setLang(e.target.value)}
        disabled={listening || disabled}
        aria-label="Voice language"
      >
        <option value="bn-BD">বাংলা</option>
        <option value="en-US">English</option>
      </select>
      <button
        type="button"
        className={`mic${listening ? " listening" : ""}`}
        onClick={toggle}
        disabled={disabled}
        aria-label={listening ? "Stop listening" : "Speak your question"}
        title={listening ? "Stop" : "Speak"}
      >
        {listening ? "■" : "🎤"}
      </button>
    </>
  );
}
