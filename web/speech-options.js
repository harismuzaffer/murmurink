// How Murmurink listens: the spoken language with its menu at the speak button, the switches for harakat and corrections
// in the menu "Settings", and remembering the choices.
// Only what the server can do is offered; it says so in /api/abilities.
import { choiceGroup } from "./choices.js";
import { make } from "./dialogs.js";
import { read, write } from "./storage.js";
import { inMegabytes, t } from "./strings.js";

const REMEMBER = "khatt-speech";
// Each language is written in itself, so that its speakers find it in either interface.
export const LANGUAGES = { ar: "العربية", en: "English", ur: "اردو" };
const USUAL = { language: "ar", harakat: "on", fixes: "on", notice: "off" };
const VERSION = 2; // of what is stored. Version 1 had no number, and other usual choices for harakat and notice

export class SpeechOptions {
  // onChange(name, isStored) after the user has changed something, onOwnWords() for the list of own words, onAdd(language) to
  // download one more language.
  // `menu` has the languages, `switches` is the place for the rest.
  constructor(menu, switches, { onChange, onOwnWords, onAdd }) {
    this.menu = menu;
    this.switches = switches;
    this.abilities = { languages: ["ar"], hands: ["ar"], harakat: false, fixes: false, notice: false, downloads: {} };
    this.chosen = remembered();
    this.noticed = null;
    this.translate();
    // The language in use comes first, but the choices do not change places under the user's finger.
    menu.addEventListener("beforetoggle", ({ newState }) => {
      if (newState !== "open") return;
      this.order = null;
      this.translate();
    });
    menu.addEventListener("click", ({ target }) => {
      // A language that was tapped is chosen, and the page free again. With the arrow keys the menu stays open.
      const isTapped = target.localName !== "input" && target.closest("label")?.querySelector("[name=language]");
      if (isTapped) setTimeout(() => menu.hidePopover());
    });
    switches.addEventListener("click", ({ target }) => {
      if (target.closest("#own-words")) onOwnWords();
      const added = target.closest("[data-add]")?.dataset.add;
      if (added) onAdd(added);
    });
    for (const place of [menu, switches]) {
      place.addEventListener("change", ({ target }) => {
        this.set(target.name, target.value);
        onChange(target.name, write(REMEMBER, JSON.stringify({ version: VERSION, ...this.chosen })));
      });
    }
  }

  // `hands` are the languages whose handwriting can be learned.
  // `downloads`: only without a server, the bytes of each language that the browser does not have yet.
  allow({ languages, hands = ["ar"], harakat, fixes = false, notice = false, downloads = {} }) {
    this.abilities = { languages: languages.filter((one) => one in LANGUAGES), hands, harakat, fixes, notice, downloads };
    this.order = null;
    this.translate();
  }

  set(name, value) {
    this.chosen[name] = value;
    if (name === "language") this.noticed = null;
    const focused = document.activeElement;
    this.translate();
    // The choices were made again, so the keyboard needs its place back.
    if (focused?.name === name) document.querySelector(`[name=${name}]:checked`)?.focus();
  }

  // The server has noticed that somebody goes over to another language; null when the recording is over. The choice of
  // the user stays the one to start with, and what the menu shows is not stored.
  follow(language) {
    if (language === this.noticed) return;
    this.noticed = language;
    this.translate();
  }

  // The language that is shown.
  get inUse() {
    return this.noticed ?? this.language;
  }

  // The one that the user has chosen.
  get language() {
    return this.abilities.languages.includes(this.chosen.language) ? this.chosen.language : "ar";
  }

  // What the start message of a dictation says.
  get wishes() {
    return {
      language: this.language,
      harakat: this.mayBeArabic && this.abilities.harakat && this.chosen.harakat === "on",
      ...(this.abilities.notice && { notice: this.notices }),
      ...(this.abilities.fixes && { fixes: this.hasFixes }),
    };
  }

  // Whether to follow the speaker into another language.
  get notices() {
    return this.abilities.notice && this.chosen.notice === "on";
  }

  // Only Arabic has harakat. Without it there is nothing to switch.
  get mayBeArabic() {
    return this.language === "ar" || this.notices;
  }

  get hasFixes() {
    return this.abilities.fixes && this.chosen.fixes === "on";
  }

  translate() {
    const { languages, harakat, fixes, notice } = this.abilities;
    document.getElementById("spoken").textContent = LANGUAGES[this.inUse];
    document.getElementById("speech-settings").setAttribute("aria-label", `${t("iSpeak")}: ${LANGUAGES[this.inUse]}`);
    this.order ??= [this.inUse, ...languages.filter((one) => one !== this.inUse)];
    const choices = this.order.filter((one) => languages.includes(one)).map((one) => [one, LANGUAGES[one]]);
    this.menu.replaceChildren(choiceGroup("language", t("speech_language"), choices, this.inUse));

    const parts = [];
    if (harakat && this.mayBeArabic) parts.push(...this.switchFor("harakat"));
    if (notice) parts.push(...this.switchFor("notice"), ...this.languagesToAdd());
    if (fixes) {
      const ownWords = make("button", { id: "own-words" }, make("span", {}, t("ownWords"), make("small", {}, t("ownWordsHelp"))));
      parts.push(...this.switchFor("fixes"), ownWords);
    }
    this.switches.replaceChildren(...parts);
  }

  // The speaker can be followed only into languages that are there.
  languagesToAdd() {
    const { downloads } = this.abilities;
    const added = Object.keys(downloads).filter((one) => one in LANGUAGES);
    if (!this.notices || !added.length || this.language in downloads) return [];
    const button = (one) => make("button", { className: "add-language" }, t("addLanguage", { name: LANGUAGES[one], size: inMegabytes(downloads[one]) }));
    const buttons = added.map((one) => {
      const made = button(one);
      made.dataset.add = one;
      return made;
    });
    return [make("p", {}, t("noticeNeeds")), ...buttons];
  }

  switchFor(name) {
    const group = choiceGroup(name, t(`speech_${name}`), [["on", t("on")], ["off", t("off")]], this.chosen[name]);
    group.className = "switch";
    return [group, make("p", {}, t(`${name}Help`))];
  }

  // With one language there is nothing to choose.
  get hasOneLanguage() {
    return this.abilities.languages.length < 2;
  }
}

// What was chosen last time. Anything missing or unknown becomes the usual choice.
function remembered() {
  let stored = null;
  try {
    stored = JSON.parse(read(REMEMBER));
  } catch (error) {
    console.warn("The remembered speech settings are damaged", error);
  }
  // Version 1 stored every choice as soon as one was changed, so these two say nothing about what the user wants.
  if (stored && stored.version !== VERSION) stored = { ...stored, harakat: null, notice: null };
  const isSwitch = (value) => value === "on" || value === "off";
  const isKnown = { language: (value) => value in LANGUAGES, harakat: isSwitch, fixes: isSwitch, notice: isSwitch };
  return Object.fromEntries(Object.entries(USUAL).map(([name, usual]) =>
    [name, isKnown[name](stored?.[name]) ? stored[name] : usual]));
}
