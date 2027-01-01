// A short offer under the page, in the place of the message there: what Murmurink has just done or could do, with
// buttons. It goes away by itself and never takes the keyboard.
import { make } from "./dialogs.js";

const STAYS = 9000; // ms

export class Offer {
  // onLeft() when the keyboard was on one of its buttons, which are gone now.
  constructor(place, { onLeft }) {
    this.place = place;
    this.onLeft = onLeft;
    this.current = null;
    place.addEventListener("mousedown", (event) => event.preventDefault()); // the cursor stays in the text
    // Nobody has to hurry who is about to press a button.
    for (const kind of ["pointerenter", "focusin"]) place.addEventListener(kind, () => clearTimeout(this.timer));
    for (const kind of ["pointerleave", "focusout"]) place.addEventListener(kind, () => this.wait());
  }

  // `text` returns the text in the language of the interface; `buttons` are pairs of such a function and an action.
  // `about` is anything by which the owner knows its offer.
  show({ text, buttons, about }) {
    this.current = { text, buttons, about };
    this.translate();
    this.wait();
  }

  translate() {
    if (!this.current) return;
    const { text, buttons } = this.current;
    const words = make("span", { className: "offer-text", title: text() }, text());
    this.place.replaceChildren(words, ...buttons.map(([label, act]) => {
      const button = make("button", { type: "button" }, label());
      button.addEventListener("click", () => {
        this.hide();
        act();
      });
      return button;
    }));
    this.place.parentElement.classList.add("offering");
  }

  wait() {
    clearTimeout(this.timer);
    if (this.current) this.timer = setTimeout(() => this.hide(), STAYS);
  }

  hide() {
    if (!this.current) return;
    clearTimeout(this.timer);
    this.current = null;
    const hadKeyboard = this.place.contains(document.activeElement);
    this.place.parentElement.classList.remove("offering");
    this.place.replaceChildren();
    if (hadKeyboard) this.onLeft();
  }

  get about() {
    return this.current?.about;
  }
}
