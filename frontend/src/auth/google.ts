import { post } from "../api/client";
import type { User } from "../api/types";

/** What `/auth/google/return` answers. */
export type GoogleAnswer =
  | { status: "signed_in"; access_token: string; user: User }
  /** The account also asks for the code of the phone. */
  | { status: "code"; ticket: string }
  | ({ status: "password" | "sign_up" } & GoogleIdentity);

/** Someone Google knows and DowsonBost does not yet; `ticket` proves it to the server for an hour. */
export interface GoogleIdentity {
  ticket: string;
  email: string;
  full_name: string;
}

// Stays in this tab: a return link made by someone else has no trip here, and is refused.
const TRIP_KEY = "dowsonbost.google-trip";

export async function leaveForGoogle(): Promise<void> {
  const { url, trip } = await post<{ url: string; trip: string }>("/auth/google/start");
  sessionStorage.setItem(TRIP_KEY, trip);
  window.location.assign(url);
}

/** Exchange the code Google put in the address. It works only once. */
export function finishGoogleTrip(code: string, state: string): Promise<GoogleAnswer> {
  const trip = sessionStorage.getItem(TRIP_KEY) ?? "";
  sessionStorage.removeItem(TRIP_KEY);
  return post<GoogleAnswer>("/auth/google/return", { code, state, trip });
}
