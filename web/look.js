// How the writing page looks: the "Page" menu, and remembering what was chosen in it.
// style.css turns each choice into sizes and colours; here it only becomes a data attribute on the sheet.
import { read, write } from "./storage.js";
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
    const group = document.createElement("fieldset");
    const title = document.createElement("legend");
    title.textContent = t(`page_${name}`);
    const choices = (ORDER[name] ?? SETTINGS[name]).map((value) => this.choice(name, value));
    group.append(title, ...choices);
    return group;
  }

  choice(name, value) {
    const input = document.createElement("input");
    Object.assign(input, { type: "radio", name, value, checked: this.chosen[name] === value, className: "unseen" });
    const text = document.createElement("span");
    text.textContent = t(`${name}_${value}`);
    const label = document.createElement("label");
    label.append(input, text);
    if (name === "ink" && value === "black") {
      text.className = "on-light";
      const onDark = document.createElement("span");
      onDark.className = "on-dark";
      onDark.textContent = t("ink_white");
      label.append(onDark);
    }
    return label;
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
