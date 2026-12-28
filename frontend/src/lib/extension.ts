/** The browser extension, the bookmark that does the same, and what they send to « /enregistrer ». */

const FILES = import.meta.glob<string>("../../extension/**/*", { query: "?raw", import: "default", eager: true });

export interface ReadOffer {
  title: string;
  company: string;
  location: string;
  url: string;
  contract_type: string;
  published_at: string;
  description: string;
}

const LIMITS: Record<keyof ReadOffer, number> = { title: 200, company: 160, location: 160, url: 2000, contract_type: 40, published_at: 40, description: 12000 };

/** Files of the extension, with the address of this site in them. */
export function extensionFiles(site: string, icon: Uint8Array<ArrayBuffer>): Record<string, string | Uint8Array<ArrayBuffer>> {
  const files = Object.fromEntries(Object.entries(FILES).map(([path, text]) => [path.replace("../../extension/", ""), text]));
  return { ...files, "site.js": `globalThis.DOWSONBOST = ${JSON.stringify(site)};\n`, "icon.png": icon };
}

/** Bookmark that reads the offer of the page, as the extension does. */
export function bookmarkAddress(site: string): string {
  const read = FILES["../../extension/read.js"].trim().replace(/;$/, "");
  return `javascript:${encodeURIComponent(`void window.open(${JSON.stringify(`${site}/enregistrer#`)}+encodeURIComponent(JSON.stringify(${read})))`)}`;
}

const webAddress = (text: string) => (/^https?:\/\/\S+$/i.test(text) ? text : "");

/**
 * The offer in the address: after "#" from the extension, or in the parameters of the « Share » menu of a phone.
 * Anyone can write such an address: the person checks what is shown before anything is kept.
 */
export function offerInAddress(search: string, hash: string): ReadOffer {
  const offer = Object.fromEntries(Object.keys(LIMITS).map((name) => [name, ""])) as unknown as ReadOffer;
  try {
    const sent = JSON.parse(decodeURIComponent(hash.slice(1))) as Record<string, unknown>;
    for (const name of Object.keys(LIMITS) as Array<keyof ReadOffer>) {
      if (typeof sent[name] === "string") offer[name] = sent[name].trim().slice(0, LIMITS[name]);
    }
  } catch {
    const shared = new URLSearchParams(search);
    const text = shared.get("texte") ?? "";
    // Android puts the address in the text.
    offer.url = (shared.get("lien") || text.match(/https?:\/\/\S+/)?.[0] || "").slice(0, LIMITS.url);
    offer.title = (shared.get("titre") || text.replace(/https?:\/\/\S+/g, "").trim()).slice(0, LIMITS.title);
  }
  offer.url = webAddress(offer.url);
  return offer;
}
