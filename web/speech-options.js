// How Khatt listens: the "Speech" menu, and remembering what was chosen in it.
// Only what the server can do is offered; it says so in /api/abilities.
import { choiceGroup } from "./choices.js";
import { read, write } from "./storage.js";
import { t } from "./strings.js";

const REMEMBER = "khatt-speech";
// Each language is written in itself, so that its speakers find it in either interface.
const LANGUAGES = { ar: "العربية", en: "English", ur: "اردو" };
const USUAL = { language: "ar", harakat: "off", fixes: "on" };

export class SpeechOptions {
  // onChange(name, isStored) after the user has changed something, onOwnWords() for the list of own words.
  constructor(menu, { onChange, onOwnWords }) {
    this.menu = menu;
    this.abilities = { languages: ["ar"], harakat: false, fixes: false };
    this.chosen = remembered();
    this.translate();
    menu.addEventListener("click", ({ target }) => target.id === "own-words" && onOwnWords());
    menu.addEventListener("change", ({ target }) => {
      this.set(target.name, target.value);
      onChange(target.name, write(REMEMBER, JSON.stringify(this.chosen)));
    });
  }

  allow({ languages, harakat, fixes = false }) {
    this.abilities = { languages: languages.filter((one) => one in LANGUAGES), harakat, fixes };
    this.translate();
  }

  set(name, value) {
    this.chosen[name] = value;
    const focused = document.activeElement;
    this.translate();
    // The menu was made again, so the keyboard needs its place back.
    if (focused?.name) this.menu.querySelector(`[name=${focused.name}]:checked`)?.focus();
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
    const parts = [];
    if (languages.length > 1) {
      const choices = languages.map((one) => [one, LANGUAGES[one]]);
      parts.push(choiceGroup("language", t("speech_language"), choices, this.language));
    }
    if (harakat) {
      parts.push(...this.switchFor("harakat"));
    }
    if (fixes) {
      const list = document.createElement("button");
      Object.assign(list, { id: "own-words", textContent: t("ownWords") });
      parts.push(...this.switchFor("fixes"), list);
    }
    this.menu.replaceChildren(...parts);
  }

  switchFor(name) {
    const help = document.createElement("p");
    help.textContent = t(`${name}Help`);
    return [choiceGroup(name, t(`speech_${name}`), [["on", t("on")], ["off", t("off")]], this.chosen[name]), help];
  }

  // Without a choice there is no menu.
  get isEmpty() {
    return !this.menu.firstChild;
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
