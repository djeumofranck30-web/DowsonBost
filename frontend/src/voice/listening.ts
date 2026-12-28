import type { Language } from "../i18n";

/** The part of the browser's speech recognition used here; TypeScript does not describe it for every browser. */
interface Recognition extends EventTarget {
  lang: string;
  interimResults: boolean;
  continuous?: boolean;
  maxAlternatives: number;
  processLocally?: boolean;
  start(): void;
  stop(): void;
  abort(): void;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
}

interface RecognitionClass {
  new (): Recognition;
  available?(options: { langs: string[]; processLocally: boolean }): Promise<string>;
}

const SPOKEN: Record<Language, string> = { fr: "fr-FR", en: "en-US", es: "es-ES", de: "de-DE", it: "it-IT", pt: "pt-BR" };

const CONSENT_KEY = "dowsonbost.voice.mic";
/** The microphone never stays open longer than this, even in a noisy room. */
const LONGEST = 12_000;
/** An answer to an interview question. */
const LONGEST_ANSWER = 180_000;

function recognitionClass(): RecognitionClass | undefined {
  const browser = window as unknown as { SpeechRecognition?: RecognitionClass; webkitSpeechRecognition?: RecognitionClass };
  return browser.SpeechRecognition ?? browser.webkitSpeechRecognition;
}

/** Firefox, among others, cannot turn speech into text: requests are typed there. */
export const canListen = () => recognitionClass() !== undefined;

/** The person has read that the browser may send the sound to its maker. */
export const hasAgreed = () => localStorage.getItem(CONSENT_KEY) === "ok";
export const agree = () => localStorage.setItem(CONSENT_KEY, "ok");

/** Whether this browser can recognise the language on the device itself, without sending the sound anywhere. */
export async function staysOnDevice(language: Language): Promise<boolean> {
  try {
    return (await recognitionClass()?.available?.({ langs: [SPOKEN[language]], processLocally: true })) === "available";
  } catch {
    return false;
  }
}

export type ListeningProblem = "blocked" | "silence" | "failed";

interface Listener {
  /** Words heard so far, while the person is still speaking. */
  onWords: (words: string) => void;
  /** What was said, the most likely version first. */
  onDone: (versions: string[]) => void;
  onProblem: (problem: ListeningProblem) => void;
}

/** Opens the microphone for one request, or for a long answer with pauses. Returns the function that closes it without an answer. */
export function listen(language: Language, local: boolean, { onWords, onDone, onProblem }: Listener, long = false): () => void {
  const recognition = new (recognitionClass()!)();
  recognition.lang = SPOKEN[language];
  recognition.interimResults = true;
  recognition.maxAlternatives = 3;
  if (long) recognition.continuous = true;
  if (local) recognition.processLocally = true;
  let versions: string[] = [];
  let problem: ListeningProblem = "silence";
  const limit = setTimeout(() => recognition.stop(), long ? LONGEST_ANSWER : LONGEST);
  const finish = () => {
    clearTimeout(limit);
    recognition.onresult = recognition.onerror = recognition.onend = null;
  };
  recognition.onresult = ({ results }) => {
    const parts = Array.from(results);
    const words = parts.map((part) => part[0].transcript).join(" ").trim();
    // Other versions only make sense for a request said in one go.
    versions = parts.length === 1 ? Array.from(parts[0], ({ transcript }) => transcript) : [words];
    onWords(words);
  };
  recognition.onerror = ({ error }) => {
    if (error === "not-allowed" || error === "audio-capture") problem = "blocked";
    else if (error !== "no-speech") problem = "failed";
  };
  // Some browsers close without ever marking a result as final: what was heard then counts.
  recognition.onend = () => {
    finish();
    if (versions.some((version) => version.trim())) onDone(versions);
    else onProblem(problem);
  };
  try {
    recognition.start();
  } catch {
    finish();
    onProblem("failed");
  }
  return () => {
    finish();
    recognition.abort();
  };
}
