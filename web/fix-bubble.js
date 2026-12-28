// The small box at a marked word: what Khatt suggests or has changed there, with buttons.
//
// It opens together with the word (a click, or the cursor inside it) and stands beside the text, not in it, so
// nothing moves. The keyboard stays in the text; the Tab key goes to the buttons.
import { make } from "./dialogs.js";
import { t } from "./strings.js";
import { placesOf, tokenAt } from "./tokens.js";

const SPACE = 6; // px between a word and its box

export class FixBubble {
  constructor(fixes, sheet) {
    this.fixes = fixes;
    this.paper = fixes.paper;
    this.sheet = sheet;
    this.shown = [];
    this.element = make("div", { id: "fix-bubble", hidden: true });
    this.element.setAttribute("role", "group");
    this.element.dataset.tLabel = "correction";
    this.element.setAttribute("aria-label", t("correction"));
    sheet.append(this.element);
    this.element.addEventListener("mousedown", (event) => event.preventDefault());
    this.element.addEventListener("keydown", (event) => event.key === "Escape" && this.paper.editor.focus());
    this.element.addEventListener("focusout", ({ relatedTarget }) => {
      this.paper.editor.leftFor = relatedTarget;
      this.look();
    });
    addEventListener("resize", () => this.look());
  }

  // After the cursor or the text has changed.
  look() {
    const { editor } = this.paper;
    if (!this.element.hidden && this.element.contains(editor.leftFor)) return; // the keyboard is on its buttons
    const word = this.wordInUse();
    const fixes = word ? this.fixes.of(word) : [];
    this.element.hidden = !fixes.length;
    editor.field.toggleAttribute("aria-describedby", false);
    if (!fixes.length) return;
    this.element.dir = document.documentElement.dir;
    this.element.replaceChildren(...fixes.map((fix) => this.row(fix)));
    editor.field.setAttribute("aria-describedby", this.element.id);
    this.place(word.element.getBoundingClientRect());
  }

  // The word in the box, or the one that has the cursor between its letters.
  wordInUse() {
    const { editor, tokens } = this.paper;
    const { start, end } = editor.selection;
    if (!editor.isActive || (!editor.box && start !== end)) return null;
    const places = placesOf(tokens);
    const at = tokenAt(tokens, places, editor.box?.start ?? start);
    const isInside = editor.box || (places.starts[at] < start && start < places.ends[at]);
    return isInside && tokens[at].text ? tokens[at] : null;
  }

  row(fix) {
    const isMade = this.fixes.isMade(fix);
    const isRemoval = !fix.now.length;
    const kind = isMade ? (isRemoval ? "wasRemoved" : "wasChanged") : (isRemoval ? "mayRemove" : "mayChange");
    const text = make("span", {}, t(kind, { heard: fix.heardText, text: fix.text }));
    if (isMade) return make("div", {}, text, this.button("changeBack", () => this.fixes.refuse(fix)));
    return make("div", {}, text,
      this.button("yes", () => this.fixes.make(fix), "primary"), this.button("no", () => this.fixes.refuse(fix)));
  }

  button(name, act, className = "") {
    const button = make("button", { type: "button", className }, t(name));
    button.addEventListener("click", () => {
      this.paper.editor.focus(); // before the button is gone
      this.paper.editor.isBusy = false; // the view may follow the voice again
      this.element.hidden = true;
      act();
      this.look();
    });
    return button;
  }

  // Below the word, or above it where the page ends. All of it is always in view.
  place(word) {
    const sheet = this.sheet.getBoundingClientRect();
    const { width, height } = this.element.getBoundingClientRect();
    const space = parseFloat(getComputedStyle(this.sheet).getPropertyValue("--medium")) * 0.1 + SPACE;
    const fits = word.bottom - space + height < sheet.bottom - 4;
    const top = fits ? word.bottom - space : Math.max(sheet.top + 4, word.top - height + space);
    const middle = (word.left + word.right - width) / 2;
    const left = Math.min(Math.max(middle, sheet.left + 6), sheet.right - width - 18);
    Object.assign(this.element.style, {
      left: `${left - sheet.left - this.sheet.clientLeft}px`,
      top: `${top - sheet.top - this.sheet.clientTop + this.sheet.scrollTop}px`,
    });
  }
}
