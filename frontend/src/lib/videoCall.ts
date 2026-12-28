/** Video call between the browsers of an interview (WebRTC). The server only carries their first messages. */
import { post } from "../api/client";

export interface Person {
  peer: string;
  name: string;
  company: boolean;
}

interface Exchange {
  people: Person[];
  signals: Array<{ from: string; body: Signal }>;
  last: number;
}

type Signal = { description: RTCSessionDescriptionInit } | { candidate: RTCIceCandidateInit };

export interface CallState {
  people: Person[];
  streams: Record<string, MediaStream>;
  /** A connection that could not be made, or was lost. */
  failed: string[];
}

const FAST = 1000;
const SLOW = 4000;

/** Joins the call. `onChange` tells who is there, and their picture. Returns how to leave and how to change the camera. */
export function joinCall(path: string, iceServers: RTCIceServer[], local: MediaStream, onChange: (state: CallState) => void, onError: (error: unknown) => void) {
  const me = crypto.randomUUID();
  const links = new Map<string, RTCPeerConnection>();
  const early = new Map<string, RTCIceCandidateInit[]>();
  const state: CallState = { people: [], streams: {}, failed: [] };
  let outbox: Array<{ to: string; body: string }> = [];
  let after = 0;
  let timer = 0;
  let over = false;
  let quick = Date.now() + 30_000;

  const tell = () => onChange({ people: [...state.people], streams: { ...state.streams }, failed: [...state.failed] });
  const send = (to: string, signal: Signal) => {
    outbox.push({ to, body: JSON.stringify(signal) });
    quick = Date.now() + 20_000;
  };

  function close(peer: string) {
    links.get(peer)?.close();
    links.delete(peer);
    early.delete(peer);
    delete state.streams[peer];
    state.failed = state.failed.filter((one) => one !== peer);
  }

  function link(peer: string): RTCPeerConnection {
    const known = links.get(peer);
    if (known) return known;
    const connection = new RTCPeerConnection({ iceServers });
    links.set(peer, connection);
    for (const track of local.getTracks()) connection.addTrack(track, local);
    // Without a camera nor a microphone, the others are still seen and heard.
    for (const kind of ["audio", "video"] as const) {
      if (!local.getTracks().some((track) => track.kind === kind)) connection.addTransceiver(kind, { direction: "recvonly" });
    }
    connection.onicecandidate = ({ candidate }) => candidate && send(peer, { candidate: candidate.toJSON() });
    connection.ontrack = ({ track, streams }) => {
      const stream = streams[0] ?? state.streams[peer] ?? new MediaStream();
      if (!stream.getTracks().includes(track)) stream.addTrack(track);
      state.streams[peer] = stream;
      tell();
    };
    connection.onconnectionstatechange = () => {
      const broken = connection.connectionState === "failed";
      state.failed = state.failed.filter((one) => one !== peer);
      if (broken) {
        state.failed.push(peer);
        if (me < peer) void offer(peer, true).catch(onError); // once more, by another way
      }
      tell();
    };
    return connection;
  }

  async function offer(peer: string, restart = false) {
    const connection = link(peer);
    await connection.setLocalDescription(await connection.createOffer({ iceRestart: restart }));
    send(peer, { description: connection.localDescription!.toJSON() });
  }

  async function receive(from: string, signal: Signal) {
    const connection = link(from);
    if ("candidate" in signal) {
      if (connection.remoteDescription) await connection.addIceCandidate(signal.candidate).catch(() => undefined);
      else early.set(from, [...(early.get(from) ?? []), signal.candidate]);
      return;
    }
    await connection.setRemoteDescription(signal.description);
    for (const candidate of early.get(from) ?? []) await connection.addIceCandidate(candidate).catch(() => undefined);
    early.delete(from);
    if (signal.description.type === "offer") {
      await connection.setLocalDescription(await connection.createAnswer());
      send(from, { description: connection.localDescription!.toJSON() });
    }
  }

  async function turn() {
    const signals = outbox.slice(0, 60);
    try {
      const answer = await post<Exchange>(path, { peer: me, after, signals });
      if (over) return;
      outbox = outbox.slice(signals.length);
      after = answer.last;
      const present = new Set(answer.people.map((person) => person.peer));
      for (const peer of [...links.keys()]) if (!present.has(peer)) close(peer);
      const newcomers = answer.people.filter((person) => !links.has(person.peer));
      state.people = answer.people;
      // One of the two calls, always the same: the smaller number.
      for (const { peer } of newcomers) {
        quick = Date.now() + 20_000;
        if (me < peer) await offer(peer);
      }
      for (const { from, body } of answer.signals) if (present.has(from)) await receive(from, body);
      tell();
    } catch (error) {
      if (!over) onError(error);
    }
    if (!over) timer = window.setTimeout(turn, outbox.length || Date.now() < quick || !state.people.length ? FAST : SLOW);
  }
  void turn();

  return {
    leave() {
      over = true;
      window.clearTimeout(timer);
      for (const peer of [...links.keys()]) close(peer);
      return post(path, { peer: me, leaving: true }).catch(() => undefined);
    },
    /** Another picture for everyone, for instance the screen. */
    async show(track: MediaStreamTrack | null) {
      for (const connection of links.values()) {
        const sender = connection.getTransceivers().find((one) => one.receiver.track.kind === "video")?.sender;
        await sender?.replaceTrack(track);
      }
    },
  };
}
