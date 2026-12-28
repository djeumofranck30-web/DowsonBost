import { Fragment, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { Icon } from "../components/Icon";
import { REPLAY } from "../components/Tour";
import { t, useLanguage, type Language } from "../i18n";
import { CommandPanel } from "./CommandPanel";
import { openBook, soundUrl, wordAt, wordsOf, type Book } from "./book";
import { guideFor, type Step } from "./guides";
import { isOnStage, reveal, targetOf } from "./stage";

const RATE_KEY = "dowsonbost.voice.rate";
const RATES = [0.8, 1, 1.25, 1.5];

/** A moment of silence: played during the click itself, it lets iPhones play the voice a little later. */
const SILENCE = "data:audio/wav;base64,UklGRiwAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQgAAACAgICAgICAgA==";

function savedRate(): number {
  const saved = Number(localStorage.getItem(RATE_KEY));
  return RATES.includes(saved) ? saved : 1;
}

/** True while the page goes down: what floats over it steps aside, and comes back on the way up. */
function useGoingDown(): boolean {
  const [down, setDown] = useState(false);
  useEffect(() => {
    let last = window.scrollY;
    const look = () => {
      const now = window.scrollY;
      if (Math.abs(now - last) < 8) return;
      const end = now + window.innerHeight >= document.documentElement.scrollHeight - 8;
      setDown(now > last && now > 80 && !end);
      last = now;
    };
    window.addEventListener("scroll", look, { passive: true });
    return () => window.removeEventListener("scroll", look);
  }, []);
  return down;
}

/**
 * Reads an explanation of the page aloud, only for those who ask for it: nothing is loaded
 * or played before a click. Changing page or language stops the voice at once.
 */
export function VoiceAssistant() {
  const language = useLanguage();
  const { user } = useAuth();
  const { pathname } = useLocation();
  const [open, setOpen] = useState<"guide" | "commands" | null>(null);
  // The same player all along: phones only let a sound start by itself in one already used after a tap.
  const sound = useRef<HTMLAudioElement>(null);
  // Page on which the button was clicked: the voice starts there, and waits for a click on the others.
  const asked = useRef("");
  const launcher = useRef<HTMLButtonElement>(null);
  const speaker = useRef<HTMLButtonElement>(null);
  const last = useRef(open);
  const goingDown = useGoingDown();

  useEffect(() => {
    if (!open && last.current) (last.current === "guide" ? launcher : speaker).current?.focus();
    last.current = open;
  }, [open]);

  // The guided tour covers the page, the buttons of the voice included.
  useEffect(() => {
    const close = () => setOpen(null);
    window.addEventListener(REPLAY, close);
    return () => window.removeEventListener(REPLAY, close);
  }, []);

  const side = user ? (user.account_type === "company" ? "company" : "candidate") : "visitor";
  const steps = guideFor(side, pathname);
  const page = `${language} ${side} ${pathname}`;

  function explain() {
    asked.current = page;
    setOpen("guide");
  }

  function unlock() {
    if (!sound.current) return;
    sound.current.src = SILENCE;
    sound.current.play()?.catch(() => undefined);
  }

  return (
    <>
      <audio ref={sound} preload="auto" />
      {open === "commands" ? (
        <CommandPanel language={language} side={side} onRead={steps.length ? explain : undefined} onClose={() => setOpen(null)} />
      ) : steps.length === 0 ? null : open ? (
        <Player
          key={page}
          language={language}
          steps={steps}
          sound={sound}
          start={asked.current === page}
          onClose={() => setOpen(null)}
        />
      ) : (
        <div className={`voice-launchers ${goingDown ? "voice-away" : ""}`}>
          <button
            ref={speaker}
            type="button"
            className="voice-mic"
            aria-label={t("Commandes vocales")}
            title={t("Commandes vocales")}
            onClick={() => {
              unlock(); // « Lis cette page » will need the sound
              setOpen("commands");
            }}
          >
            <Icon name="mic" />
          </button>
          <button
            ref={launcher}
            type="button"
            className="voice-launcher"
            onClick={() => {
              unlock();
              explain();
            }}
          >
            <Icon name="headphones" />
            <span>{t("Assistance vocale")}</span>
          </button>
        </div>
      )}
    </>
  );
}

/** While the page is still loading, none of its elements is there yet. */
const firstOf = (steps: Step[]) => steps.find(isOnStage) ?? steps[0];

interface PlayerProps {
  language: Language;
  steps: Step[];
  sound: React.RefObject<HTMLAudioElement | null>;
  start: boolean;
  onClose: () => void;
}

function Player({ language, steps, sound, start, onClose }: PlayerProps) {
  const [book, setBook] = useState<Book>();
  const [failed, setFailed] = useState(false);
  const [playing, setPlaying] = useState(start);
  const [step, setStep] = useState<Step | undefined>(() => (start ? firstOf(steps) : undefined));
  const [done, setDone] = useState(false);
  const [word, setWord] = useState(-1);
  const [rate, setRate] = useState(savedRate);
  const panel = useRef<HTMLElement>(null);
  const playButton = useRef<HTMLButtonElement>(null);
  const bar = useRef<HTMLSpanElement>(null);
  const loaded = useRef("");
  const line = step && book?.[step.text];
  const said = steps.filter((one) => one === step || isOnStage(one));
  const rank = step ? said.indexOf(step) : -1;
  const following = said[rank + 1];

  useEffect(() => {
    let current = true;
    openBook(language).then(
      (found) => current && setBook(found),
      () => current && setFailed(true),
    );
    return () => {
      current = false;
    };
  }, [language]);

  useEffect(() => playButton.current?.focus({ preventScroll: true }), []);

  function go(next: Step | undefined) {
    loaded.current = ""; // the same sentence starts again from its beginning
    setWord(-1);
    setStep(next);
  }

  // The words, the bar and the end of a sentence all follow the clock of the sound itself.
  useEffect(() => {
    const audio = sound.current;
    if (!audio || !playing || !step || !line) return;
    let current = true;
    let begun = false;
    let frame = 0;
    const follow = () => {
      setWord(wordAt(line, audio.currentTime));
      bar.current?.style.setProperty("--done", String(Math.min(1, audio.currentTime / line.end)));
      frame = requestAnimationFrame(follow);
    };
    const fail = () => {
      if (!current) return;
      setFailed(true);
      setPlaying(false);
    };
    audio.onerror = fail;
    audio.onpause = () => {
      if (begun && audio.paused && !audio.ended) setPlaying(false); // headset button, phone call…
    };
    audio.onended = () => {
      const next = steps.slice(steps.indexOf(step) + 1).find(isOnStage);
      if (next) return go(next);
      setWord(line.at.length);
      setDone(true);
      setPlaying(false);
    };
    if (loaded.current !== line.file) {
      loaded.current = line.file;
      audio.src = soundUrl(language, line);
    }
    document.querySelectorAll("video").forEach((film) => film.pause());
    const target = targetOf(step);
    void (target ? reveal(target, panel.current) : Promise.resolve())
      .then(() => {
        if (!current) return;
        audio.defaultPlaybackRate = audio.playbackRate = savedRate();
        return audio.play();
      })
      .then(
        () => {
          if (!current) return;
          begun = true;
          setFailed(false);
          frame = requestAnimationFrame(follow);
        },
        (error: unknown) => {
          if (!current) return;
          // The browser wants another click before any sound: the button shows « Lire » again.
          if (error instanceof DOMException && error.name === "NotAllowedError") setPlaying(false);
          else fail();
        },
      );
    return () => {
      current = false;
      cancelAnimationFrame(frame);
      audio.onerror = audio.onpause = audio.onended = null;
      audio.pause();
    };
  }, [sound, steps, language, playing, step, line]);

  // The next sentence is fetched ahead, so that it follows without a wait.
  const coming = playing && following ? book?.[following.text] : undefined;
  useEffect(() => {
    if (coming) fetch(soundUrl(language, coming)).catch(() => undefined);
  }, [coming, language]);

  // One sound at a time: a film started on the page silences the voice.
  useEffect(() => {
    const listen = (event: Event) => {
      if (event.target instanceof HTMLVideoElement) setPlaying(false);
    };
    document.addEventListener("play", listen, true);
    return () => document.removeEventListener("play", listen, true);
  }, []);

  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const listen = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !event.defaultPrevented && !document.querySelector("dialog[open]")) close.current();
    };
    document.addEventListener("keydown", listen);
    return () => document.removeEventListener("keydown", listen);
  }, []);

  function toggle() {
    if (playing) return setPlaying(false);
    if (!step || done) go(firstOf(steps));
    setDone(false);
    setPlaying(true);
  }

  function jump(to: Step) {
    setDone(false);
    go(to);
    setPlaying(true);
  }

  const label = playing ? t("Mettre en pause") : done ? t("Réécouter") : t("Lire");
  return (
    <>
      {step ? <Spotlight step={step} /> : null}
      <section ref={panel} className="voice-panel" aria-label={t("Assistance vocale")}>
        <div className="voice-bars" aria-hidden="true">
          {said.map((one, index) => (
            <span key={one.text} ref={one === step ? bar : undefined} className={index < rank ? "voice-bar-full" : one === step ? "voice-bar-now" : ""} />
          ))}
        </div>
        <button ref={playButton} type="button" className="voice-play" aria-label={label} title={label} onClick={toggle}>
          <Icon name={playing ? "pause" : done ? "replay" : "play"} size={26} />
        </button>
        <div className="voice-main">
          <p className="voice-text" lang={language}>
            {step ? <Karaoke text={t(step.text)} word={line ? word : Infinity} /> : t("Appuyez sur lecture pour écouter l'explication de cette page.")}
          </p>
          {failed ? <p className="voice-problem small" role="alert">{t("La voix n'a pas pu être chargée. Vous pouvez lire le texte ici.")}</p> : null}
        </div>
        <div className="voice-tools">
          <button type="button" className="voice-tool" aria-label={t("Phrase précédente")} title={t("Phrase précédente")} disabled={rank < 1} onClick={() => jump(said[rank - 1])}>
            <Icon name="previous" />
          </button>
          {step ? (
            <span className="voice-count small">
              <span className="sr-only">{t("Phrase {step} sur {total}", { step: rank + 1, total: said.length })}</span>
              <span aria-hidden="true">{`${rank + 1}/${said.length}`}</span>
            </span>
          ) : null}
          <button type="button" className="voice-tool" aria-label={t("Phrase suivante")} title={t("Phrase suivante")} disabled={!step || !following} onClick={() => following && jump(following)}>
            <Icon name="next" />
          </button>
          <select
            className="voice-rate small"
            aria-label={t("Vitesse de la voix")}
            title={t("Vitesse de la voix")}
            value={rate}
            onChange={(event) => {
              const chosen = Number(event.target.value);
              localStorage.setItem(RATE_KEY, String(chosen));
              setRate(chosen);
              if (sound.current) sound.current.playbackRate = chosen;
            }}
          >
            {RATES.map((value) => (
              <option key={value} value={value}>
                {value.toLocaleString(language)} ×
              </option>
            ))}
          </select>
          <button type="button" className="voice-tool" aria-label={t("Fermer l'assistance vocale")} title={t("Fermer l'assistance vocale")} onClick={onClose}>
            <Icon name="close" />
          </button>
        </div>
      </section>
    </>
  );
}

/** The sentence, with the word being said lit up. */
function Karaoke({ text, word }: { text: string; word: number }) {
  return wordsOf(text).map((part, index) => (
    <Fragment key={index}>
      {index ? " " : null}
      <span className={index === word ? "voice-word voice-word-now" : index < word ? "voice-word" : "voice-word voice-word-next"}>{part}</span>
    </Fragment>
  ));
}

const MARGIN = 8;

/** Frame around the element the voice speaks about. It is laid on the page itself, so it scrolls with it. */
function Spotlight({ step }: { step: Step }) {
  const frame = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    let drawn = "";
    let request = 0;
    const draw = () => {
      const element = frame.current;
      const target = targetOf(step);
      if (element) {
        const box = target?.getBoundingClientRect();
        const width = document.documentElement.clientWidth;
        const left = box ? Math.max(4, box.left - MARGIN) : 0;
        const right = box ? Math.min(width - 4, box.right + MARGIN) : 0;
        const next = box
          ? [left + window.scrollX, box.top - MARGIN + window.scrollY, right - left, box.height + 2 * MARGIN].map((side) => `${Math.round(side)}px`).join(" ")
          : "";
        if (next !== drawn) {
          drawn = next;
          element.hidden = !next;
          if (next) [element.style.left, element.style.top, element.style.width, element.style.height] = next.split(" ");
        }
      }
      request = requestAnimationFrame(draw);
    };
    draw();
    return () => cancelAnimationFrame(request);
  }, [step]);
  return createPortal(<div ref={frame} className="voice-spot" aria-hidden="true" hidden />, document.body);
}
