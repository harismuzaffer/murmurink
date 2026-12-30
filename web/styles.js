// The handwriting on the page: the "Handwriting" menu, with learned handwritings and ready-made styles.
//
// A learned handwriting has the letters of one language only, so it can be chosen while that is the spoken language. Each
// language has its own ready-made styles and remembers its own choice. A style is a web font of our own server; the
// browser loads it when a word needs it, and until then the words are shown in the normal font. style.css has the
// fonts, and makes sure that a font which arrives late does not move a line.
import { api } from "./backend.js";
import { find, make } from "./dialogs.js";
import { isUrdu } from "./paper.js";
import { read, write } from "./storage.js";
import { t } from "./strings.js";
import { drawSample } from "./word.js";

const REMEMBER = "khatt-styles";
// For each language the usual style first.
// Chromium 133 hangs for ever on any text in the Nastaliq font. 125 to 132, 134, 151 and 158 draw it.
const HANGS = navigator.userAgent.includes("Chrome/133.");
const STYLES = { ar: ["naskh", "ruqaa"], en: ["quick", "joined", "print"], ur: HANGS ? ["naskh"] : ["nastaliq", "naskh"] };
const SAMPLE = { ar: "رسالة إلى جدتي", en: "Dear grandmother", ur: "دادی کے نام خط" };
const TALL = "nastaliq"; // its words climb, so its lines need more room

export class Styles {
  // onHandwriting(language, id or null) after another handwriting was chosen, onStyle(isStored) after another style.
  constructor(paper, { onHandwriting, onStyle }) {
    this.paper = paper;
    this.menu = find("#hand-menu");
    this.chosen = remembered();
    this.saved = [];
    this.hands = {}; // language: id of the learned handwriting in use
    this.learnable = ["ar"];
    this.language = "ar";
    this.samples = new Map(); // of learned handwritings: id -> element
    this.menu.addEventListener("change", ({ target }) => {
      const [kind, value] = target.value.split(":");
      if (kind === "style") this.chosen[this.language] = value;
      const isStored = write(REMEMBER, JSON.stringify(this.chosen));
      onHandwriting(this.language, kind === "hand" ? value : null);
      onStyle(isStored);
    });
    this.menu.addEventListener("toggle", ({ newState }) => newState === "open" && this.drawSamples());
  }

  // What can be chosen, and what is chosen, has changed.
  // `learnable` are the languages whose handwriting can be learned.
  show(saved, hands, language, learnable) {
    Object.assign(this, { saved, hands, language, learnable });
    const hand = this.savedHere.find((one) => one.id === hands[language]);
    this.apply();
    find("#hand-name").textContent = hand?.name ?? t(`style_${this.chosen[language]}`);
    const focused = document.activeElement?.closest("#hand-menu")?.querySelector(":focus")?.value;
    find("#own-hands .choices").replaceChildren(...this.savedHere.map((one) =>
      this.choice(`hand:${one.id}`, one.name, this.sampleOf(one.id), one === hand)));
    find("#ready-styles .choices").replaceChildren(...STYLES[language].map((style) => {
      const sample = make("span", { className: "sample", lang: language, dir: language === "en" ? "ltr" : "rtl" }, SAMPLE[language]);
      sample.dataset.style = style;
      return this.choice(`style:${style}`, t(`style_${style}`), sample, !hand && style === this.chosen[language]);
    }));
    const hasOwn = learnable.includes(language) || this.savedHere.length > 0;
    find("#not-learned").hidden = hasOwn;
    find("#manage").hidden = !saved.length;
    const [own, ready] = [find("#own-hands"), find("#ready-styles")];
    if (hasOwn) own.after(ready);
    else ready.after(own);
    if (focused) this.menu.querySelector(`[value="${CSS.escape(focused)}"]`)?.focus(); // the choices were made again
  }

  // The saved handwritings for the language in use.
  get savedHere() {
    return this.saved.filter((one) => languageOf(one) === this.language);
  }

  choice(value, name, sample, isChosen) {
    const input = make("input", { type: "radio", name: "handwriting", value, checked: isChosen, className: "unseen" });
    sample.setAttribute("aria-hidden", "true");
    return make("label", {}, input, make("span", { className: "row" }, make("bdi", {}, name), sample));
  }

  // The sheet shows each language in its style. In a learned hand words are without ink for a moment only.
  apply() {
    const { dataset } = this.paper.sheet;
    for (const [language, style] of Object.entries(this.chosen)) dataset[language] = this.hands[language] ? "" : style;
    this.fitLines();
  }

  // Nastaliq needs higher lines. That is decided here, never by a word that arrives while somebody speaks.
  fitLines() {
    const { sheet } = this.paper;
    const isTall = this.chosen.ur === TALL && !this.hands.ur && (this.language === "ur" || this.paper.wordsByLine().some((line) => line.length && isUrdu(line)));
    if (sheet.hasAttribute("data-tall") === isTall) return;
    sheet.toggleAttribute("data-tall", isTall);
    this.paper.alignRules();
  }

  // --- Samples of learned handwritings

  sampleOf(id) {
    if (!this.samples.has(id)) this.samples.set(id, make("span", { className: "sample ink-sample" }));
    return this.samples.get(id);
  }

  // Only when the menu is opened: the server has to read each handwriting for it.
  async drawSamples() {
    const { language } = this;
    for (const { id } of this.savedHere) {
      const place = this.sampleOf(id);
      if (place.firstChild) continue;
      try {
        await drawSample(place, (words) => api.draw(id, words), language, SAMPLE[language]);
      } catch (problem) {
        place.replaceChildren(); // the name is enough; another try when the menu opens again
        console.warn("The sample of a handwriting could not be drawn", problem);
      }
    }
  }
}

// The language of a saved handwriting. All were Arabic before they said it.
export const languageOf = (handwriting) => handwriting.language ?? "ar";

// What was chosen last time. Anything missing or unknown becomes the usual choice.
function remembered() {
  let stored = null;
  try {
    stored = JSON.parse(read(REMEMBER));
  } catch (error) {
    console.warn("The remembered styles are damaged", error);
  }
  return Object.fromEntries(Object.entries(STYLES).map(([language, styles]) =>
    [language, styles.includes(stored?.[language]) ? stored[language] : styles[0]]));
}
