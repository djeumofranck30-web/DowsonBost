const KEY = "dowsonbost.waiting-offer";

/** An offer that asks for a CV first: the candidate comes back to it once the CV is analysed. In this tab only. */
export interface WaitingOffer {
  /** Only for the account that chose it: the browser may be shared. */
  user: number;
  path: string;
  title: string;
  /** Analysis started for this offer. An older one does not lead back to it. */
  job?: number;
}

export const keepWaitingOffer = (offer: WaitingOffer) => sessionStorage.setItem(KEY, JSON.stringify(offer));
export const forgetWaitingOffer = () => sessionStorage.removeItem(KEY);

export function waitingOfferOf(user: number | undefined): WaitingOffer | null {
  try {
    const offer = JSON.parse(sessionStorage.getItem(KEY) ?? "null") as WaitingOffer | null;
    return offer && offer.user === user ? offer : null;
  } catch {
    return null;
  }
}
