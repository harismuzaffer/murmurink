// How Khatt listens: the spoken language with its menu at the speak button, the switches for harakat and corrections
// in the menu "Settings", and remembering the choices.
// Only what the server can do is offered; it says so in /api/abilities.
import { choiceGroup } from "./choices.js";
import { make } from "./dialogs.js";
import { read, write } from "./storage.js";
import { t } from "./strings.js";

const REMEMBER = "khatt-speech";
// Each language is written in itself, so that its speakers find it in either interface.
const LANGUAGES = { ar: "العربية", en: "English", ur: "اردو" };
const USUAL = { language: "ar", harakat: "off", fixes: "on" };

export class SpeechOptions {
  // onChange(name, isStored) after the user has changed something, onOwnWords() for the list of own words.
  // `menu` has the languages, `switches` is the place for the rest.
  constructor(menu, switches, { onChange, onOwnWords }) {
    this.menu = menu;
    this.switches = switches;
    this.abilities = { languages: ["ar"], harakat: false, fixes: false };
    this.chosen = remembered();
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
    switches.addEventListener("click", ({ target }) => target.closest("#own-words") && onOwnWords());
    for (const place of [menu, switches]) {
      place.addEventListener("change", ({ target }) => {
        this.set(target.name, target.value);
        onChange(target.name, write(REMEMBER, JSON.stringify(this.chosen)));
      });
    }
  }

  allow({ languages, harakat, fixes = false }) {
    this.abilities = { languages: languages.filter((one) => one in LANGUAGES), harakat, fixes };
    this.order = null;
    this.translate();
  }

  set(name, value) {
    this.chosen[name] = value;
    const focused = document.activeElement;
    this.translate();
    // The choices were made again, so the keyboard needs its place back.
    if (focused?.name === name) document.querySelector(`[name=${name}]:checked`)?.focus();
  }

  get language() {
    return this.abilities.languages.includes(this.chosen.language) ? this.chosen.language : "ar";
  }

  // What the start message of a dictation says.
  get wishes() {
    return {
      language: this.language,
      harakat: this.language === "ar" && this.abilities.harakat && this.chosen.harakat === "on",
      ...(this.abilities.fixes && { fixes: this.hasFixes }),
    };
  }

  get hasFixes() {
    return this.abilities.fixes && this.chosen.fixes === "on";
  }

  translate() {
    const { languages, harakat, fixes } = this.abilities;
    document.getElementById("spoken").textContent = LANGUAGES[this.language];
    document.getElementById("speech-settings").setAttribute("aria-label", `${t("iSpeak")}: ${LANGUAGES[this.language]}`);
    this.order ??= [this.language, ...languages.filter((one) => one !== this.language)];
    const choices = this.order.filter((one) => languages.includes(one)).map((one) => [one, LANGUAGES[one]]);
    this.menu.replaceChildren(choiceGroup("language", t("speech_language"), choices, this.language));

    const parts = [];
    if (harakat) parts.push(...this.switchFor("harakat"));
    if (fixes) {
      const ownWords = make("button", { id: "own-words" }, make("span", {}, t("ownWords"), make("small", {}, t("ownWordsHelp"))));
      parts.push(...this.switchFor("fixes"), ownWords);
    }
    this.switches.replaceChildren(...parts);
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
  const isSwitch = (value) => value === "on" || value === "off";
  const isKnown = { language: (value) => value in LANGUAGES, harakat: isSwitch, fixes: isSwitch };
  return Object.fromEntries(Object.entries(USUAL).map(([name, usual]) =>
    [name, isKnown[name](stored?.[name]) ? stored[name] : usual]));
}
