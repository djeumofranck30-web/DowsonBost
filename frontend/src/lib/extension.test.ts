import { afterEach, expect, it, vi } from "vitest";
import readSource from "../../extension/read.js?raw";
import { bookmarkAddress, offerInAddress, type ReadOffer } from "./extension";

/** What the extension runs in the page. */
const read = () => (0, eval)(readSource) as ReadOffer;

function page(head: string, body = "") {
  document.head.innerHTML = head;
  document.body.innerHTML = body;
}

afterEach(() => {
  page("");
  window.history.replaceState(null, "", "/");
  vi.restoreAllMocks();
});

const POSTING = {
  "@context": "https://schema.org",
  "@graph": [
    { "@type": "WebSite", name: "Un site d'offres" },
    {
      "@type": ["JobPosting"],
      title: "Vendeur &amp; conseiller H/F",
      hiringOrganization: { "@type": "Organization", name: "Atelier Nova" },
      jobLocation: [{ "@type": "Place", address: { addressLocality: "Lyon" } }],
      employmentType: ["FULL_TIME"],
      datePosted: "2026-12-20T08:00:00Z",
      description: "&lt;p&gt;Vos missions :&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Accueillir&lt;/li&gt;&lt;li&gt;Encaisser&lt;/li&gt;&lt;/ul&gt;",
    },
  ],
};

it("reads the offer that the site describes for the search engines", () => {
  page(`<script type="application/ld+json">{broken</script><script type="application/ld+json">${JSON.stringify(POSTING)}</script>`, "<h1>Autre titre</h1>");
  window.history.replaceState(null, "", "/offre/12?utm_source=mail&id=4#haut");
  expect(read()).toEqual({
    title: "Vendeur & conseiller H/F",
    company: "Atelier Nova",
    location: "Lyon",
    url: `${window.location.origin}/offre/12?id=4`,
    contract_type: "",
    published_at: "2026-12-20",
    description: "Vos missions :\n\n- Accueillir\n- Encaisser",
  });
});

it("takes the title and the selected text of any other page", () => {
  page("<title>Offres | Site</title>", "<h1>  Serveuse\n en salle </h1>");
  vi.spyOn(window, "getSelection").mockReturnValue({ toString: () => "Service du midi. ".repeat(10) } as Selection);
  expect(read()).toMatchObject({ title: "Serveuse en salle", company: "", description: "Service du midi. ".repeat(10).trim() });
});

it("sends the offer to the site with the bookmark", () => {
  page(`<script type="application/ld+json">${JSON.stringify(POSTING)}</script>`);
  const opened = vi.spyOn(window, "open").mockReturnValue(null);
  (0, eval)(decodeURIComponent(bookmarkAddress("https://jobs.example").slice("javascript:".length)));
  const address = new URL(String(opened.mock.calls[0][0]));
  expect(address.origin + address.pathname).toBe("https://jobs.example/enregistrer");
  expect(offerInAddress(address.search, address.hash)).toMatchObject({ title: "Vendeur & conseiller H/F", company: "Atelier Nova", published_at: "2026-12-20" });
});

it("reads what a phone shares, and never keeps an address that is not a web page", () => {
  expect(offerInAddress("?texte=Serveuse https://site.example/offre/3", "")).toMatchObject({ title: "Serveuse", url: "https://site.example/offre/3" });
  expect(offerInAddress("", `#${encodeURIComponent(JSON.stringify({ title: "a", url: "javascript:alert(1)", company: 4 }))}`)).toMatchObject({ title: "a", url: "", company: "" });
  expect(offerInAddress("", "")).toMatchObject({ title: "", url: "" });
});
