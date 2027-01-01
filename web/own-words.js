// The user's own words and names, which Murmurink writes the way the user does: the list of them, and the offer to
// remember a word that was corrected by hand.
import { api } from "./backend.js";
import { difference, lettersOf } from "./breaks.js";
import { attempt, find, make, setUpDialog } from "./dialogs.js";
import { plainText } from "./paper.js";
import { read, write } from "./storage.js";
import { t } from "./strings.js";
import { isLine } from "./tokens.js";

const DECLINED = "khatt-declined-words";
const MOST_DECLINED = 300;
const ANOTHER_WORD = 0.5; // from this share of different letters on it is a change of mind, not of spelling
const MOST_HEARD = 10; // the same number as in murmurink/server/own_words.py
const LONGEST = 60;

// Add one to the list. The list is read first: another tab may have changed it.
export async function remember(text, heard = null) {
  const words = await api.ownWords();
  let own = words.find((one) => one.text === text);
  if (!own) words.push((own = { text, heard: [] }));
  if (heard && !own.heard.includes(heard)) own.heard = [...own.heard, heard].slice(-MOST_HEARD);
  return api.keepOwnWords(words);
}

// --- The offer

export class Corrections {
  // offer(text, heard) when the user has written one dictated word in another way.
  constructor(editor, offer) {
    this.editor = editor;
    this.offer = offer;
    this.seen = null; // the newest step of the history that was looked at
    this.made = null; // {heard, words}: a correction at which the user may still be working
    this.declined = remembered();
  }

  // After every change and move of the cursor.
  look() {
    const { last } = this.editor.history;
    if (last !== this.seen || this.editor.isInStep) {
      this.seen = last;
      this.made = this.newest() ?? this.made;
    }
    if (!this.made || this.isAtWork()) return;
    const { heard, words } = this.made;
    this.made = null;
    if (!words.every((word) => this.editor.paper.tokens.includes(word))) return; // undone
    const text = words.map(plainText).join(" ");
    if (isRespelling(plainText(heard), text) && !this.declined.includes(text)) this.offer(text, plainText(heard));
  }

  // The word that the last steps have changed, as it was heard and as it is now.
  newest() {
    const { done } = this.editor.history;
    let made = null;
    for (let i = done.length - 1; i >= 0; i--) {
      const step = oneWord(done[i]);
      if (!step || (made && !step.words.includes(made.heard))) break;
      made = { heard: step.heard, words: made?.words ?? step.words };
    }
    return made?.heard.onPage ? made : null; // only a dictated word was heard
  }

  isAtWork() {
    const { editor } = this;
    if (editor.box) return true;
    return editor.isActive && editor.isBusy && this.made.words.includes(editor.wordAtCursor());
  }

  decline(text) {
    this.declined = [...this.declined, text].slice(-MOST_DECLINED);
    write(DECLINED, JSON.stringify(this.declined)); // without storage it holds until the page is closed
  }
}

// What a step has changed, if it has only written one word in another way (which may make up to three of it).
function oneWord({ before, after }) {
  if (!after) return null;
  let start = 0;
  while (start < Math.min(before.length, after.length) && before[start] === after[start]) start++;
  let end = 0;
  while (end < Math.min(before.length, after.length) - start && before.at(-1 - end) === after.at(-1 - end)) end++;
  const old = before.slice(start, before.length - end);
  const words = after.slice(start, after.length - end);
  const isText = (token) => !isLine(token) && token.text;
  if (old.length !== 1 || words.length < 1 || words.length > 3 || ![...old, ...words].every(isText)) return null;
  return { heard: old[0], words };
}

function isRespelling(heard, text) {
  const [old, now] = [heard, text].map(lettersOf);
  if (old === now || Math.min(old.length, now.length) < 3 || Math.max(heard.length, text.length) > LONGEST) return false;
  return difference(old.toLowerCase(), now.toLowerCase()) < ANOTHER_WORD;
}

function remembered() {
  try {
    const words = JSON.parse(read(DECLINED));
    return Array.isArray(words) ? words : [];
  } catch (error) {
    console.warn("The remembered answers are damaged", error);
    return [];
  }
}

// --- The list

export class OwnWordsDialog {
  constructor() {
    this.dialog = find("#words-dialog");
    this.input = find("#new-word");
    setUpDialog(this.dialog, () => {});
    find("#add-word").addEventListener("submit", (event) => {
      event.preventDefault();
      attempt(this.dialog, () => this.add());
    });
  }

  async open() {
    this.input.value = "";
    find("#own-list").replaceChildren();
    find("#no-words").hidden = true; // until the list is there
    this.dialog.showModal();
    await attempt(this.dialog, async () => this.show(await api.ownWords()));
  }

  async add() {
    const text = this.input.value.trim().replace(/\s+/g, " ");
    if (text) this.show(await remember(text));
    this.input.value = "";
    this.input.focus();
  }

  // The newest first: that is the one just added.
  show(words) {
    const rows = words.map((one) => {
      const row = make("li");
      this.showWord(row, one);
      return row;
    });
    find("#own-list").replaceChildren(...rows.reverse());
    find("#no-words").hidden = words.length > 0;
  }

  showWord(row, one) {
    const name = make("span", { className: "name" }, make("bdi", {}, one.text));
    if (one.heard.length) name.append(make("small", {}, t("heardAs", { words: one.heard.map((word) => `\u2068${word}\u2069`).join(t("comma")) })));
    const remove = this.button(t("remove"), () => this.remove(row, one), "quiet");
    remove.setAttribute("aria-label", `${t("remove")}: ${one.text}`);
    row.replaceChildren(name, remove);
  }

  // The row stays until the list is opened again, with a way back.
  async remove(row, one) {
    await api.keepOwnWords((await api.ownWords()).filter(({ text }) => text !== one.text));
    const back = this.button(t("undo"), async () => {
      await api.keepOwnWords([...(await api.ownWords()), one]);
      this.showWord(row, one);
      find("button", row).focus();
    });
    row.replaceChildren(make("span", { className: "name" }, t("wordRemoved", { text: one.text })), back);
    back.focus();
  }

  button(text, action, className = "") {
    const button = make("button", { type: "button", className }, text);
    button.addEventListener("click", () => attempt(this.dialog, action));
    return button;
  }
}
