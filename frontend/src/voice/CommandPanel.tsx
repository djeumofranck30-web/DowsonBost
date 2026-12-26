import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Icon } from "../components/Icon";
import { prefersStill } from "../lib/motion";
import { setTheme } from "../lib/theme";
import { t, type Language } from "../i18n";
import { EXAMPLES, understand, type Command } from "./commands";
import type { Side } from "./guides";
import { agree, canListen, hasAgreed, listen, staysOnDevice, type ListeningProblem } from "./listening";

interface CommandPanelProps {
  language: Language;
  side: Side;
  /** Starts the spoken explanation of the page; absent where there is none. */
  onRead?: () => void;
  onClose: () => void;
}

/**
 * Obeys a request said aloud or typed. The microphone opens on a click only, for one request, and
 * closes when the page or the tab changes. Nothing said here is sent to our server or kept.
 */
export function CommandPanel({ language, side, onRead, onClose }: CommandPanelProps) {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [listening, setListening] = useState(false);
  const [warning, setWarning] = useState(false);
  const [heard, setHeard] = useState("");
  const [answer, setAnswer] = useState("");
  const [typed, setTyped] = useState("");
  const stop = useRef<() => void>(undefined);
  const mic = useRef<HTMLButtonElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const able = canListen();

  function quiet() {
    stop.current?.();
    stop.current = undefined;
    setListening(false);
  }

  useEffect(() => (mic.current ?? field.current)?.focus({ preventScroll: true }), []);
  useEffect(() => quiet, [pathname, language]);

  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !event.defaultPrevented && !document.querySelector("dialog[open]")) close.current();
    };
    const hidden = () => document.hidden && quiet();
    document.addEventListener("keydown", key);
    document.addEventListener("visibilitychange", hidden);
    return () => {
      document.removeEventListener("keydown", key);
      document.removeEventListener("visibilitychange", hidden);
    };
  }, []);

  function obey(command: Command) {
    if (command.kind === "refused") return setAnswer(t("Par sécurité, je n'envoie, ne publie, ne modifie et ne supprime rien à la voix. Utilisez le bouton à l'écran."));
    if (command.kind === "unknown") return setAnswer(t("Je n'ai pas compris. Essayez une des phrases ci-dessous."));
    if (command.kind === "page") {
      setAnswer(command.to === pathname ? t("Vous êtes déjà sur cette page : {page}.", { page: t(command.label) }) : t("Page ouverte : {page}.", { page: t(command.label) }));
      return void navigate(command.to);
    }
    const scroll = (to: ScrollToOptions) => window.scrollTo({ ...to, behavior: prefersStill() ? "instant" : "smooth" });
    const step = window.innerHeight * 0.6;
    setAnswer(t("C'est fait."));
    switch (command.action) {
      case "read":
        return onRead ? onRead() : setAnswer(t("Il n'y a pas d'explication vocale pour cette page."));
      case "back":
        // The browser would leave the site from the first page opened.
        return window.history.state?.idx > 0 ? void navigate(-1) : setAnswer(t("Il n'y a pas de page précédente."));
      case "down":
        return scroll({ top: window.scrollY + step });
      case "up":
        return scroll({ top: Math.max(0, window.scrollY - step) });
      case "top":
        return scroll({ top: 0 });
      case "dark":
      case "light":
        return setTheme(command.action);
      case "help":
        return setAnswer(t("Dites le nom d'une page, « lis cette page », « descends », « retour » ou « mode sombre »."));
      case "close":
        return onClose();
    }
  }

  const problems: Record<ListeningProblem, string> = {
    blocked: t("Le micro est bloqué. Autorisez-le dans votre navigateur, ou écrivez votre demande."),
    silence: t("Je n'ai rien entendu. Appuyez sur le micro et parlez."),
    failed: t("L'écoute n'a pas fonctionné. Réessayez, ou écrivez votre demande."),
  };

  async function start() {
    const local = await staysOnDevice(language);
    if (!mic.current) return; // closed in the meantime
    if (!local && !hasAgreed()) return setWarning(true);
    stop.current?.();
    document.querySelectorAll("video").forEach((film) => film.pause());
    setWarning(false);
    setHeard("");
    setAnswer("");
    setListening(true);
    stop.current = listen(language, local, {
      onWords: setHeard,
      onDone: (versions) => {
        setListening(false);
        const commands = versions.map((version) => understand(version, side, language));
        // The most likely version that means something, a refusal included.
        const at = commands.findIndex(({ kind }) => kind !== "unknown");
        setHeard(versions[Math.max(0, at)]);
        obey(commands[Math.max(0, at)]);
      },
      onProblem: (problem) => {
        setListening(false);
        setAnswer(problems[problem]);
      },
    });
  }

  function ask(text: string) {
    quiet();
    setWarning(false);
    setHeard(text);
    obey(understand(text, side, language));
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!typed.trim()) return;
    ask(typed.trim());
    setTyped("");
  }

  const label = listening ? t("Arrêter l'écoute") : t("Parler");
  return (
    <section className="voice-panel command-panel" aria-label={t("Commandes vocales")}>
      {able ? (
        <button
          ref={mic}
          type="button"
          className={`voice-play ${listening ? "mic-on" : ""}`}
          aria-label={label}
          title={label}
          onClick={() => (listening ? quiet() : void start())}
        >
          <Icon name={listening ? "stop" : "mic"} size={26} />
        </button>
      ) : null}
      <div className="voice-main">
        {warning ? (
          <div className="mic-warning">
            <p>
              {t("Votre navigateur va transformer votre voix en texte. Il peut envoyer le son à son éditeur, par exemple Google, Apple ou Microsoft. DowsonBost ne reçoit pas le son et ne le garde pas.")}{" "}
              <Link to="/confidentialite">{t("En savoir plus")}</Link>
            </p>
            <div className="mic-choice">
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => {
                  agree();
                  void start();
                }}
              >
                {t("J'accepte et je parle")}
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  setWarning(false);
                  field.current?.focus();
                }}
              >
                {t("Je préfère écrire")}
              </button>
            </div>
          </div>
        ) : (
          <div role="status">
            {listening ? <p className="mic-live">{t("Micro ouvert, je vous écoute…")}</p> : null}
            {heard ? <p className="voice-text">« {heard} »</p> : null}
            {answer && !listening ? <p className={heard ? "muted" : "voice-text"}>{answer}</p> : null}
            {!listening && !heard && !answer ? (
              <p className="voice-text">
                {able ? t("Appuyez sur le micro et dites ce que vous voulez voir.") : t("Votre navigateur ne sait pas écouter. Écrivez ce que vous voulez voir.")}
              </p>
            ) : null}
          </div>
        )}
      </div>
      <button type="button" className="voice-tool" aria-label={t("Fermer les commandes vocales")} title={t("Fermer les commandes vocales")} onClick={onClose}>
        <Icon name="close" />
      </button>
      {warning ? null : (
        <div className="command-more">
          <div className="chips">
            {EXAMPLES[side].map((example) => (
              <button key={example} type="button" className="chip" onClick={() => ask(t(example))}>
                {t(example)}
              </button>
            ))}
          </div>
        </div>
      )}
      <form className="command-form" onSubmit={submit}>
        <input ref={field} className="input" aria-label={t("Votre demande")} placeholder={t("Ou écrivez votre demande")} value={typed} maxLength={120} onChange={(event) => setTyped(event.target.value)} />
        <button type="submit" className="btn btn-secondary">
          {t("Valider")}
        </button>
      </form>
    </section>
  );
}
