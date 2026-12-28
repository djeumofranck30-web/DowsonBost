import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Icon } from "../components/Icon";
import { Alert, Button, Card } from "../components/ui";
import { t } from "../i18n";
import { downloadBlob } from "../lib/download";
import { bookmarkAddress, extensionFiles } from "../lib/extension";
import { isInstalled, useInstall } from "../lib/install";
import { zip } from "../lib/zip";

/** An offer seen on another site flies to DowsonBost, in a loop. */
function Demo() {
  return (
    <div className="clip-demo" aria-hidden="true">
      <div className="clip-window">
        <div className="clip-bar">
          <i />
          <i />
          <i />
          <span className="clip-button">+</span>
        </div>
        <div className="clip-page">
          <b />
          <span />
          <span />
          <span />
        </div>
        <svg className="clip-cursor" viewBox="0 0 24 24" width="26" height="26">
          <path d="M5 3l14 9-6 1.500L9.500 20z" />
        </svg>
      </div>
      <div className="clip-card">
        <Icon name="bookmark" size={22} />
      </div>
      <div className="clip-home">
        <Icon name="briefcase" size={30} />
        <span>DowsonBost</span>
        <Icon name="check" size={20} />
      </div>
    </div>
  );
}

function Bookmark() {
  const [clicked, setClicked] = useState(false);
  return (
    <Card title={t("Le bouton à glisser")} voice="bookmark">
      <div className="stack">
        <p className="muted">{t("Le plus rapide : rien à installer. Marche avec Chrome, Edge, Firefox et Safari.")}</p>
        <div>
          {/* React refuses such an address in `href`: it is set on the element. */}
          <a
            className="btn btn-primary clip-drag"
            draggable
            ref={(link) => link?.setAttribute("href", bookmarkAddress(window.location.origin))}
            onClick={(event) => {
              event.preventDefault();
              setClicked(true);
            }}
          >
            {"+ DowsonBost"}
          </a>
        </div>
        {clicked ? <Alert kind="info">{t("Ce bouton ne sert pas ici : faites-le glisser dans la barre de favoris, puis cliquez dessus sur la page d'une offre.")}</Alert> : null}
        <ol className="linkedin-steps">
          <li>{t("Affichez la barre de favoris : Ctrl + Maj + B, ou Cmd + Maj + B sur Mac.")}</li>
          <li>{t("Faites glisser le bouton bleu dans cette barre.")}</li>
          <li>{t("Sur la page d'une offre, cliquez dessus : l'offre arrive ici, déjà remplie.")}</li>
        </ol>
      </div>
    </Card>
  );
}

function Extension() {
  const download = useMutation({
    mutationFn: async () => {
      const answer = await fetch("/icons/icon-192.png");
      if (!answer.ok) throw new Error(t("Téléchargement impossible. Réessayez."));
      downloadBlob("dowsonbost-extension.zip", zip(extensionFiles(window.location.origin, new Uint8Array(await answer.arrayBuffer()))));
    },
  });
  return (
    <Card title={t("L'extension")} voice="extension">
      <div className="stack">
        <p className="muted">{t("Une icône toujours visible, qui montre l'offre lue avant de l'envoyer. Pour Chrome, Edge, Brave et Opera.")}</p>
        <div>
          <Button type="button" variant="secondary" busy={download.isPending} onClick={() => download.mutate()}>
            {t("Télécharger l'extension")}
          </Button>
        </div>
        <Alert>{download.error instanceof Error ? download.error.message : ""}</Alert>
        <ol className="linkedin-steps">
          <li>{t("Ouvrez le fichier téléchargé et sortez-en le dossier (« Extraire tout »).")}</li>
          <li>
            {t("Tapez cette adresse dans le navigateur, puis activez le « Mode développeur » :")} <code>{"chrome://extensions"}</code>
          </li>
          <li>{t("Cliquez sur « Charger l'extension non empaquetée » et choisissez le dossier.")}</li>
        </ol>
        <p className="muted small">{t("Elle n'est pas encore dans la boutique de Chrome : c'est pourquoi il y a ces trois étapes.")}</p>
      </div>
    </Card>
  );
}

function Phone() {
  const install = useInstall();
  return (
    <>
      <Card title={t("Android : le menu « Partager »")} voice="share">
        <div className="stack">
          <ol className="linkedin-steps">
            <li>{t("Installez DowsonBost sur votre écran d'accueil.")}</li>
            <li>{t("Sur la page d'une offre, touchez « Partager ».")}</li>
            <li>{t("Choisissez DowsonBost : le lien arrive ici, prêt à garder.")}</li>
          </ol>
          {install ? (
            <div>
              <Button type="button" onClick={() => void install()}>
                {t("Installer DowsonBost")}
              </Button>
            </div>
          ) : isInstalled() ? (
            <Alert kind="success">{t("DowsonBost est installé : le menu « Partager » est prêt.")}</Alert>
          ) : (
            <p className="muted small">{t("Dans le menu du navigateur, choisissez « Installer l'application » ou « Ajouter à l'écran d'accueil ».")}</p>
          )}
        </div>
      </Card>
      <Card title={t("iPhone : copier le lien")} voice="paste">
        <div className="stack">
          <p>{t("Sur la page de l'offre, copiez son adresse, puis collez-la ici.")}</p>
          <div>
            <Link className="btn btn-secondary" to="/enregistrer">
              {t("Coller un lien")}
            </Link>
          </div>
        </div>
      </Card>
    </>
  );
}

/** How to keep an offer seen on another site, in one click. */
export function ExtensionPage() {
  const [phone, setPhone] = useState(() => Boolean(window.matchMedia?.("(pointer: coarse)").matches));
  return (
    <div className="page">
      <h1>{t("Enregistrer une offre vue ailleurs")}</h1>
      <p className="muted">{t("Une offre vous plaît sur un autre site ? Un clic, et elle rejoint vos candidatures : suivi, relance, lettre et entretien au même endroit.")}</p>
      <Demo />
      <div className="switch" role="group" aria-label={t("Votre appareil")}>
        <button type="button" aria-pressed={!phone} onClick={() => setPhone(false)}>
          {t("Ordinateur")}
        </button>
        <button type="button" aria-pressed={phone} onClick={() => setPhone(true)}>
          {t("Téléphone")}
        </button>
      </div>
      {phone ? (
        <Phone />
      ) : (
        <>
          <Bookmark />
          <Extension />
        </>
      )}
      <Card title={t("Ce qui est lu")}>
        <ul className="plain-list">
          <li>{t("Seulement la page ouverte, et seulement au moment où vous cliquez.")}</li>
          <li>{t("Le titre, l'entreprise, la ville, le lien et le texte de l'offre. Rien d'autre.")}</li>
          <li>{t("Rien n'est gardé avant que vous ayez vérifié et confirmé sur DowsonBost.")}</li>
        </ul>
      </Card>
    </div>
  );
}
