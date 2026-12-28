import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { get } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Alert, Button, Card, Loading, PageProblem } from "../components/ui";
import { t } from "../i18n";
import { formatMoment } from "../lib/format";
import { joinCall, type CallState } from "../lib/videoCall";

interface Room {
  title: string;
  company: string;
  candidate: string;
  starts_at: string;
  duration: number;
  opens_at: string;
  state: "early" | "open" | "over";
  ice_servers: RTCIceServer[];
}

function Picture({ stream, name, mine = false, note = "" }: { stream?: MediaStream; name: string; mine?: boolean; note?: string }) {
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    if (video.current && video.current.srcObject !== (stream ?? null)) video.current.srcObject = stream ?? null;
  }, [stream]);
  return (
    <figure className={`call-person ${mine ? "call-me" : ""}`}>
      <video ref={video} autoPlay playsInline muted={mine} aria-label={name} />
      <figcaption>
        {name}
        {note ? ` · ${note}` : ""}
      </figcaption>
    </figure>
  );
}

/** Camera and microphone, or what the device has. */
async function openDevices(): Promise<MediaStream> {
  const devices = navigator.mediaDevices;
  if (!devices) return new MediaStream();
  const tries: MediaStreamConstraints[] = [{ audio: true, video: { width: { ideal: 1280 }, height: { ideal: 720 } } }, { audio: true }, { video: true }];
  for (const wanted of tries) {
    try {
      return await devices.getUserMedia(wanted);
    } catch {
      // the next one asks for less
    }
  }
  return new MediaStream();
}

function Call({ id, room, onLeave }: { id: string; room: Room; onLeave: () => void }) {
  const { user } = useAuth();
  const [local, setLocal] = useState<MediaStream | null>(null);
  const [state, setState] = useState<CallState>({ people: [], streams: {}, failed: [] });
  const [sound, setSound] = useState(true);
  const [camera, setCamera] = useState(true);
  const [screen, setScreen] = useState<MediaStream | null>(null);
  const [problem, setProblem] = useState("");
  const call = useRef<ReturnType<typeof joinCall>>(undefined);
  const { ice_servers } = room;

  useEffect(() => {
    let left = false;
    let stream: MediaStream | null = null;
    void openDevices().then((opened) => {
      stream = opened;
      if (left) {
        opened.getTracks().forEach((track) => track.stop());
        return;
      }
      setLocal(opened);
      call.current = joinCall(
        `/interview-rooms/${id}`,
        ice_servers,
        opened,
        (next) => {
          setState(next);
          setProblem("");
        },
        (error) => setProblem(error instanceof Error ? error.message : t("Chargement impossible.")),
      );
    });
    return () => {
      left = true;
      void call.current?.leave();
      stream?.getTracks().forEach((track) => track.stop());
    };
  }, [id, ice_servers]);
  useEffect(() => () => screen?.getTracks().forEach((track) => track.stop()), [screen]);

  const has = (kind: string) => Boolean(local?.getTracks().some((track) => track.kind === kind));
  const turn = (kind: "audio" | "video", on: boolean) => local?.getTracks().filter((track) => track.kind === kind).forEach((track) => (track.enabled = on));
  const backToCamera = () => {
    setScreen(null);
    void call.current?.show(local?.getVideoTracks()[0] ?? null);
  };
  async function share() {
    if (screen) return backToCamera();
    try {
      const shown = await navigator.mediaDevices.getDisplayMedia({ video: true });
      shown.getVideoTracks()[0].onended = backToCamera; // stopped from the bar of the browser
      setScreen(shown);
      await call.current?.show(shown.getVideoTracks()[0]);
    } catch {
      // refused: nothing changes
    }
  }

  return (
    <div className="stack">
      <div className={`call call-${Math.min(3, Math.max(1, state.people.length))}`}>
        {state.people.map((person) => (
          <Picture key={person.peer} stream={state.streams[person.peer]} name={person.name} note={person.company ? room.company : ""} />
        ))}
        {state.people.length ? null : <p className="call-wait" role="status">{t("Vous êtes le premier. L'appel commence dès que l'autre personne arrive.")}</p>}
        <Picture mine stream={screen ?? local ?? undefined} name={user?.full_name ?? t("vous")} note={screen ? t("écran partagé") : ""} />
      </div>
      {local && !has("video") ? <Alert kind="info">{t("Aucune caméra n'est ouverte. Vous pouvez quand même parler et voir l'autre personne. Pour l'autoriser, ouvrez les réglages du site dans votre navigateur.")}</Alert> : null}
      {local && !has("audio") ? <Alert>{t("Aucun micro n'est ouvert : l'autre personne ne vous entend pas. Autorisez le micro dans les réglages du site, puis rechargez la page.")}</Alert> : null}
      {state.failed.length ? <Alert>{t("La connexion est difficile. Essayez un autre réseau, ou écrivez-vous dans les messages pour continuer par téléphone.")}</Alert> : null}
      <Alert>{problem}</Alert>
      <div className="row call-tools">
        <Button
          type="button"
          variant="secondary"
          disabled={!has("audio")}
          aria-pressed={!sound}
          onClick={() => {
            turn("audio", !sound);
            setSound(!sound);
          }}
        >
          {sound ? t("Couper le micro") : t("Rouvrir le micro")}
        </Button>
        <Button
          type="button"
          variant="secondary"
          disabled={!has("video")}
          aria-pressed={!camera}
          onClick={() => {
            turn("video", !camera);
            setCamera(!camera);
          }}
        >
          {camera ? t("Couper la caméra") : t("Rouvrir la caméra")}
        </Button>
        {"getDisplayMedia" in (navigator.mediaDevices ?? {}) ? (
          <Button type="button" variant="secondary" onClick={() => void share()}>
            {screen ? t("Arrêter le partage") : t("Partager mon écran")}
          </Button>
        ) : null}
        <Button type="button" variant="danger" onClick={onLeave}>
          {t("Quitter l'appel")}
        </Button>
      </div>
    </div>
  );
}

/** Interview in DowsonBost, for the candidate and the recruiters of the offer. */
export function InterviewRoomPage() {
  const { id = "" } = useParams();
  const { user } = useAuth();
  const [inside, setInside] = useState(false);
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["interview-room", id],
    queryFn: () => get<Room>(`/interview-rooms/${id}`),
    retry: false,
    refetchInterval: (query) => (query.state.data?.state === "early" ? 20_000 : false),
    refetchOnWindowFocus: false,
  });
  if (isLoading) return <Loading />;
  if (!data) return <PageProblem title={t("Entretien vidéo")} error={error} />;
  const other = user?.account_type === "company" ? data.candidate : data.company;
  return (
    <div className="page">
      <Link to={user?.account_type === "company" ? "/" : "/candidatures"}>{t("Retour")}</Link>
      <h1>{t("Entretien avec {name}", { name: other })}</h1>
      <p className="muted">
        {data.title} · {formatMoment(data.starts_at)} · {t("{count} minutes", { count: data.duration })}
      </p>
      {inside ? (
        <Call id={id} room={data} onLeave={() => setInside(false)} />
      ) : (
        <Card>
          <div className="stack">
            {data.state === "early" ? <Alert kind="info">{t("La salle ouvre 15 minutes avant l'heure. Cette page s'ouvrira toute seule.")}</Alert> : null}
            {data.state === "over" ? <Alert kind="info">{t("Cet entretien est terminé.")}</Alert> : null}
            <ul className="plain-list">
              <li>{t("Choisissez un endroit calme, avec la lumière devant vous.")}</li>
              <li>{t("Votre navigateur va demander la caméra et le micro : répondez Autoriser.")}</li>
              <li>{t("Rien n'est enregistré. L'image et le son vont directement d'un appareil à l'autre, chiffrés.")}</li>
            </ul>
            {data.state === "open" ? (
              <div>
                <Button
                  type="button"
                  onClick={async () => {
                    await refetch(); // a fresh password for the relay
                    setInside(true);
                  }}
                >
                  {t("Rejoindre l'appel")}
                </Button>
              </div>
            ) : null}
          </div>
        </Card>
      )}
    </div>
  );
}
