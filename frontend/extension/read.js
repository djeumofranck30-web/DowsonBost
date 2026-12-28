/* Reads the job offer of the page. The value of this expression is the answer: the popup and the bookmark both use
 * it. Runs only when the person asks, on the page they are looking at, and sends nothing. */
(() => {
  const clean = (text, max) => String(text ?? "").replace(/\s+/g, " ").trim().slice(0, max);
  const ENTITIES = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " ", eacute: "é", egrave: "è", agrave: "à", ccedil: "ç", rsquo: "’", bull: "•" };
  const decode = (text) =>
    text.replace(/&(#x?[\da-f]+|\w+);/gi, (whole, name) => {
      if (name[0] !== "#") return ENTITIES[name.toLowerCase()] ?? whole;
      const code = /^#x/i.test(name) ? parseInt(name.slice(2), 16) : Number(name.slice(1));
      return code > 0 && code < 0x110000 ? String.fromCodePoint(code) : "";
    });
  /** Text of a description written in HTML. Twice: many sites escape it. */
  const plain = (html) =>
    decode(decode(String(html ?? "")).replace(/<li[^>]*>/gi, "\n- ").replace(/<br[^>]*>|<\/(p|div|ul|ol|h\d)>/gi, "\n").replace(/<[^>]*>/g, ""))
      .replace(/[ \t\u00a0]+/g, " ")
      .replace(/ ?\n ?/g, "\n")
      .replace(/\n{3,}/g, "\n\n")
      .trim()
      .slice(0, 12000);
  const meta = (name) => document.querySelector(`meta[property="${name}"], meta[name="${name}"]`)?.content ?? "";

  /** What sites write for the search engines. */
  function findPosting() {
    const waiting = [];
    for (const script of document.querySelectorAll('script[type="application/ld+json"]')) {
      try {
        waiting.push(JSON.parse(script.textContent));
      } catch {
        /* written by hand, badly */
      }
    }
    for (let count = 0; waiting.length && count < 2000; count += 1) {
      const item = waiting.shift();
      if (Array.isArray(item)) waiting.push(...item);
      else if (item && typeof item === "object") {
        if ([item["@type"]].flat().includes("JobPosting")) return item;
        waiting.push(...Object.values(item).filter((value) => value && typeof value === "object"));
      }
    }
    return {};
  }

  const posting = findPosting();
  const place = [posting.jobLocation].flat()[0] ?? {};
  const address = place.address ?? {};
  const company = posting.hiringOrganization ?? "";
  const selected = String(window.getSelection() ?? "").trim();
  const text = posting.description ? plain(posting.description) : "";
  const link = new URL(window.location.href);
  for (const name of [...link.searchParams.keys()]) if (/^(utm_|gclid|fbclid)/.test(name)) link.searchParams.delete(name);
  link.hash = "";
  return {
    title: clean(decode(String(posting.title ?? "")) || document.querySelector("h1")?.textContent || meta("og:title") || document.title, 200),
    company: clean(decode(String(typeof company === "string" ? company : (company.name ?? ""))), 160),
    location: clean(decode(String((typeof address === "string" ? address : address.addressLocality) ?? "")), 160),
    url: link.href.slice(0, 2000),
    contract_type: [posting.employmentType].flat().includes("INTERN") ? "Stage" : "",
    published_at: /^\d{4}-\d\d-\d\d/.test(posting.datePosted ?? "") ? posting.datePosted.slice(0, 10) : "",
    description: text || (selected.length > 80 ? selected.slice(0, 12000) : ""),
  };
})();
