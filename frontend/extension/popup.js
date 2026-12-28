/* Shows what was read on the page, then opens DowsonBost with it. The site asks the person to confirm: the extension
 * holds no password and no key. */
const say = (name) => chrome.i18n.getMessage(name);
const show = (id, text) => {
  const element = document.getElementById(id);
  element.textContent = text;
  element.hidden = false;
};

async function start() {
  document.documentElement.lang = chrome.i18n.getUILanguage();
  show("note", say("note"));
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const [{ result: offer }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["read.js"] });
    if (!offer?.title || !/^https?:/.test(offer.url)) throw new Error("nothing to read");
    document.getElementById("title").textContent = offer.title;
    document.getElementById("where").textContent = [offer.company, offer.location].filter(Boolean).join(" · ");
    document.getElementById("read").textContent = offer.description ? say("text_read") : "";
    const save = document.getElementById("save");
    save.textContent = say("save");
    save.addEventListener("click", async () => {
      await chrome.tabs.create({ url: `${globalThis.DOWSONBOST}/enregistrer#${encodeURIComponent(JSON.stringify(offer))}` });
      window.close();
    });
    document.getElementById("offer").hidden = false;
    save.focus();
  } catch {
    show("problem", say("problem")); // a page of the browser itself, or its shop
  }
}

void start();
