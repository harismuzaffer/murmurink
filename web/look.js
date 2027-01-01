// How the writing page looks: the "Paper" menu, and remembering what was chosen in it.
//
// A paper has the distance between its lines, a number has the size of the writing. Here they only become values on the
// sheet; style.css makes sizes and colours of them, and makes the lines wider where the writing would not fit.
import { read, write } from "./storage.js";
import { choiceGroup } from "./choices.js";
import { NumberChoice } from "./number-choice.js";
import { t } from "./strings.js";

const REMEMBER = "khatt-page";

// The papers with the distance between their lines in millimetres, as on real notebook pages. On the screen the
// millimetres only give the proportions. Plain paper has no lines, so there the size of the writing decides.
const PAPERS = { wide: 8.7, normal: 8, college: 7.1, narrow: 6.35, squared: 5, plain: 0 };
const SIZES = { least: 7, usual: 18, most: 28 }; // these numbers read like font sizes
const FULL = { size: SIZES.usual, lines: PAPERS.normal }; // writing of this size just fits these lines
const USUAL_ROOM = 0.82; // the same as --room in style.css

// The other settings: their choices, the usual one first. The texts have the same names in strings.js.
const COLOURS = {
  background: ["white", "cream", "grey", "dark"],
  ink: ["written", "blue", "black"],
};

export class Look {
  // onChange(isStored) after the user has changed something.
  constructor(sheet, menu, { onChange }) {
    this.sheet = sheet;
    this.menu = menu;
    this.onChange = onChange;
    this.chosen = remembered();
    this.apply();
    this.translate();
    menu.addEventListener("change", ({ target }) => {
      if (target.type !== "radio") return;
      if (target.name === "paper") this.choosePaper(target.value);
      else this.change({ [target.name]: target.value });
    });
    // What stands on the page may have changed since: its direction, or Nastaliq that needs more room.
    menu.addEventListener("beforetoggle", () => this.showFit());
  }

  change(chosen) {
    Object.assign(this.chosen, chosen);
    this.apply();
    this.showFit();
    this.onChange(write(REMEMBER, JSON.stringify(this.chosen)));
  }

  // The writing gets the size that fits the lines. Plain paper fits any.
  choosePaper(paper) {
    const lines = PAPERS[paper];
    if (lines) this.size.show(within(Math.floor(lines / this.linesFor(1) + 0.05)));
    this.change({ paper, lines, size: this.size.value });
  }

  apply() {
    const { size, lines, paper, background, ink } = this.chosen;
    Object.assign(this.sheet.dataset, { paper, background, ink });
    this.sheet.style.setProperty("--number", size);
    this.sheet.style.setProperty("--lines", lines);
    this.menu.dataset.background = background; // black ink is called white on a dark page
  }

  // The least distance between lines, in millimetres, for writing of this size.
  linesFor(size) {
    const room = parseFloat(getComputedStyle(this.sheet).getPropertyValue("--room")); // Nastaliq needs more
    return (size / FULL.size) * FULL.lines * (room / USUAL_ROOM);
  }

  showFit() {
    const { size, lines } = this.chosen;
    const isWider = lines > 0 && this.linesFor(size) > lines + 0.05; // less than that cannot be seen
    this.note.textContent = isWider ? t("size_too_big") : "";
    this.menu.dataset.starts = this.sheet.dataset.starts; // the margin of the small pictures, see style.css
  }

  translate() {
    const paper = this.group("paper", Object.keys(PAPERS));
    paper.querySelectorAll("i").forEach((picture, i) => (picture.dataset.paper = Object.keys(PAPERS)[i]));
    this.size = new NumberChoice(SIZES, this.chosen.size, { onChange: (size) => this.change({ size }) });
    this.note = document.createElement("p");
    this.note.setAttribute("role", "status");
    this.size.element.append(this.note);
    this.menu.replaceChildren(paper, this.size.element, ...Object.keys(COLOURS).map((name) => this.group(name, COLOURS[name])));
    nameBlackInk(this.menu.querySelector("[value=black]").parentElement);
    this.showFit();
  }

  group(name, values) {
    const group = choiceGroup(name, t(`page_${name}`), values.map((value) => [value, t(`${name}_${value}`)]), this.chosen[name]);
    group.querySelectorAll("span").forEach((label) => label.prepend(document.createElement("i"))); // a small picture, see style.css
    return group;
  }
}

// Black ink is shown, and called, white on a dark page.
function nameBlackInk(black) {
  const names = [["on-light", "ink_black"], ["on-dark", "ink_white"]].map(([className, text]) =>
    Object.assign(document.createElement("span"), { className, textContent: t(text) }));
  black.lastChild.replaceChildren(black.querySelector("i"), ...names);
}

const within = (size) => Math.min(Math.max(size, SIZES.least), SIZES.most);

// What was chosen last time. Anything missing or unknown becomes the usual choice.
function remembered() {
  let stored = null;
  try {
    stored = JSON.parse(read(REMEMBER));
  } catch (error) {
    console.warn("The remembered page settings are damaged", error);
  }
  const colours = Object.entries(COLOURS).map(([name, choices]) =>
    [name, choices.includes(stored?.[name]) ? stored[name] : choices[0]]);
  return { ...(Number.isInteger(stored?.size) ? page(stored) : pageBefore(stored)), ...Object.fromEntries(colours) };
}

function page({ size, paper, lines }) {
  const known = Object.hasOwn(PAPERS, paper) ? paper : "normal";
  // An earlier choice may have other lines than its paper, see below.
  return { size: within(size), paper: known, lines: lines >= 0 && lines < 20 ? lines : PAPERS[known] };
}

// Murmurink had three sizes and three spacings before. The page must look the same as then, so its lines may have a
// distance that no paper has, until another paper is chosen.
function pageBefore(stored) {
  const paper = stored?.paper === "plain" ? "plain" : "normal";
  const size = { small: 14, large: 23 }[stored?.size] ?? SIZES.usual;
  const full = (size / FULL.size) * FULL.lines;
  const tighter = 0.72 / USUAL_ROOM;
  if (stored?.spacing === "wide") return { size, paper, lines: full / USUAL_ROOM };
  // "Tight" let harakat run into the line above. Its lines stay, and the writing gets a little smaller.
  if (stored?.spacing === "tight") return { size: Math.round(size * tighter), paper, lines: Math.min(PAPERS[paper], full * tighter) };
  return { size, paper, lines: Math.min(PAPERS[paper], full) };
}
