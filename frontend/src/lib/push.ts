// Notifications of this browser. The server keeps its address and what it announces (services/push.py).

import { get, post, put } from "../api/client";

export interface PushChoices {
  messages: boolean;
  interviews: boolean;
  offers: boolean;
  week: boolean;
}

const ALL: PushChoices = { messages: true, interviews: true, offers: true, week: true };

export const pushSupported = () =>
  "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

/** Without waiting for a worker: there is none until notifications are turned on. */
async function currentSubscription(): Promise<PushSubscription | null> {
  if (!pushSupported()) return null;
  const registration = await navigator.serviceWorker.getRegistration("/");
  return (await registration?.pushManager.getSubscription()) ?? null;
}

/** What this browser announces to the person signed in, or null. Turns off a browser the server does not know. */
export async function checkPush(): Promise<PushChoices | null> {
  const subscription = await currentSubscription();
  if (!subscription) return null;
  const { choices } = await post<{ choices: PushChoices | null }>("/me/push/check", { endpoint: subscription.endpoint });
  if (!choices) await subscription.unsubscribe();
  return choices;
}

function save(subscription: PushSubscription, choices: PushChoices): Promise<{ choices: PushChoices }> {
  const { p256dh, auth } = subscription.toJSON().keys ?? {};
  return put("/me/push", { endpoint: subscription.endpoint, p256dh, auth, choices });
}

/** Called from a click: Safari refuses the question otherwise. Null when the person said no. */
export async function turnOnPush(key: string): Promise<PushChoices | null> {
  if ((await Notification.requestPermission()) !== "granted") return null;
  await navigator.serviceWorker.register("/sw.js");
  const { pushManager } = await navigator.serviceWorker.ready;
  // One made with a former key of the site would be refused.
  await (await pushManager.getSubscription())?.unsubscribe();
  const subscription = await pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
  try {
    return (await save(subscription, ALL)).choices;
  } catch (error) {
    await subscription.unsubscribe();
    throw error;
  }
}

export async function choosePush(choices: PushChoices): Promise<PushChoices | null> {
  const subscription = await currentSubscription();
  return subscription ? (await save(subscription, choices)).choices : null;
}

export async function testPush(): Promise<boolean> {
  const subscription = await currentSubscription();
  if (!subscription) return false;
  return (await post<{ sent: boolean }>("/me/push/test", { endpoint: subscription.endpoint })).sent;
}

/** The server erases the address at once, or at the next notification if it cannot be reached. */
export async function turnOffPush(): Promise<null> {
  const subscription = await currentSubscription();
  if (subscription) {
    await subscription.unsubscribe();
    await post("/me/push/remove", { endpoint: subscription.endpoint }).catch(() => undefined);
  }
  return null;
}

/** When signing out: this browser goes silent. The server hears it from the service of the browser. */
export async function silencePush(): Promise<void> {
  await (await currentSubscription())?.unsubscribe();
}

export const pushKey = () => get<{ key: string | null }>("/me/push");
