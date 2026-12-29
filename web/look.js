// How the writing page looks: the "Paper" menu, and remembering what was chosen in it.
// style.css turns each choice into sizes and colours; here it only becomes a data attribute on the sheet.
import { read, write } from "./storage.js";
import { choiceGroup } from "./choices.js";
import { t } from "./strings.js";

const REMEMBER = "khatt-page";

// setting: its choices, the usual one first. The texts have the same names in strings.js.
const SETTINGS = {
  size: ["medium", "small", "large"],
  spacing: ["normal", "tight", "wide"],
  paper: ["lined", "plain"],
  background: ["white", "cream", "grey", "dark"],
  ink: ["written", "blue", "black"],
};
// In the menu sizes go from small to large.
const ORDER = { size: ["small", "medium", "large"], spacing: ["tight", "normal", "wide"] };

export class Look {
  // onChange(isStored) after the user has changed something.
  constructor(sheet, menu, { onChange }) {
    this.sheet = sheet;
    this.menu = menu;
    this.chosen = remembered();
    this.apply();
    this.translate();
    menu.addEventListener("change", ({ target }) => {
      this.chosen[target.name] = target.value;
      this.apply();
      onChange(write(REMEMBER, JSON.stringify(this.chosen)));
    });
  }

  apply() {
    Object.assign(this.sheet.dataset, this.chosen);
    this.menu.dataset.background = this.chosen.background; // black ink is called white on a dark page
  }

  translate() {
    this.menu.replaceChildren(...Object.keys(SETTINGS).map((name) => this.group(name)));
  }

  group(name) {
    const values = ORDER[name] ?? SETTINGS[name];
    const group = choiceGroup(name, t(`page_${name}`), values.map((value) => [value, t(`${name}_${value}`)]), this.chosen[name]);
    group.querySelectorAll("span").forEach((label) => label.prepend(document.createElement("i"))); // a small picture, see style.css
    if (name === "ink") {
      // Black ink is shown, and called, white on a dark page.
      const black = group.querySelector("[value=black]").parentElement;
      const name = document.createElement("span");
      name.className = "on-light";
      name.textContent = t("ink_black");
      const onDark = document.createElement("span");
      onDark.className = "on-dark";
      onDark.textContent = t("ink_white");
      black.lastChild.replaceChildren(black.querySelector("i"), name, onDark);
    }
    return group;
  }
}

// What was chosen last time. Anything missing or unknown becomes the usual choice.
function remembered() {
  let stored = null;
  try {
    stored = JSON.parse(read(REMEMBER));
  } catch (error) {
    console.warn("The remembered page settings are damaged", error);
  }
  return Object.fromEntries(Object.entries(SETTINGS).map(([name, choices]) =>
    [name, choices.includes(stored?.[name]) ? stored[name] : choices[0]]));
}
