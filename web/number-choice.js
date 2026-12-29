// A number that is chosen with − and +, or typed in. A button that is held down goes on.
import { localNumber, t } from "./strings.js";

const HOLD_AFTER = 400; // ms
const REPEAT_EVERY = 90; // ms

export class NumberChoice {
  // onChange(value) after each change by the user.
  constructor({ least, most }, value, { onChange }) {
    Object.assign(this, { least, most, onChange });
    this.element = document.createElement("fieldset");
    this.element.className = "number";
    const legend = document.createElement("legend");
    legend.textContent = t("page_size");
    this.field = document.createElement("input");
    Object.assign(this.field, { type: "text", inputMode: "numeric", maxLength: 2, autocomplete: "off", ariaLabel: t("page_size") });
    this.field.setAttribute("role", "spinbutton");
    this.field.setAttribute("aria-valuemin", least);
    this.field.setAttribute("aria-valuemax", most);
    this.less = this.button(-1, "size_smaller", "M6 12h12");
    this.more = this.button(1, "size_bigger", "M6 12h12M12 6v12");
    this.element.append(legend, this.less, this.field, this.more);
    this.show(value);
    this.field.addEventListener("focus", () => this.field.select());
    this.field.addEventListener("input", () => this.read(false));
    this.field.addEventListener("change", () => this.read(true));
    this.field.addEventListener("keydown", (event) => {
      const step = { ArrowUp: 1, ArrowDown: -1 }[event.key];
      if (!step) return;
      event.preventDefault();
      this.step(step);
    });
  }

  button(step, label, shape) {
    const button = document.createElement("button");
    button.type = "button";
    button.setAttribute("aria-label", t(label));
    button.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${shape}"/></svg>`;
    let timer = null;
    let wasHeld = false;
    const go = () => {
      wasHeld = true;
      this.step(step);
      timer = setTimeout(go, REPEAT_EVERY); // not an interval: a long page needs time to follow
    };
    button.addEventListener("pointerdown", ({ button: which }) => {
      clearTimeout(timer);
      wasHeld = false;
      if (which === 0) timer = setTimeout(go, HOLD_AFTER);
    });
    for (const end of ["pointerup", "pointerleave", "pointercancel", "blur"]) button.addEventListener(end, () => clearTimeout(timer));
    button.addEventListener("contextmenu", (event) => event.preventDefault()); // a phone opens it for a long press
    // The click that ends a long press is no step of its own. One from the keyboard always is.
    button.addEventListener("click", ({ detail }) => {
      if (!wasHeld || detail === 0) this.step(step);
      wasHeld = false;
    });
    return button;
  }

  step(step) {
    this.choose(this.value + step);
  }

  // While somebody types, only a number that can be used counts: "1" may become "16". At the end the nearest one does.
  read(isDone) {
    const typed = inLatinDigits(this.field.value).trim();
    const number = /^\d+$/.test(typed) ? Number(typed) : this.value;
    if (isDone) this.choose(number);
    else if (number >= this.least && number <= this.most) this.choose(number, false);
  }

  choose(number, isDone = true) {
    const value = Math.min(Math.max(number, this.least), this.most);
    const isNew = value !== this.value;
    if (isDone) this.show(value);
    else this.value = value;
    if (isNew) this.onChange(value);
  }

  show(value) {
    this.value = value;
    this.field.value = localNumber(value);
    this.field.setAttribute("aria-valuenow", value);
    // Not `disabled`: a button that is held down would lose the focus.
    this.less.setAttribute("aria-disabled", value === this.least);
    this.more.setAttribute("aria-disabled", value === this.most);
  }
}

// Arabic and Urdu keyboards may have digits of their own.
function inLatinDigits(text) {
  return text.replace(/[٠-٩۰-۹]/g, (digit) => digit.charCodeAt(0) & 0xf);
}
