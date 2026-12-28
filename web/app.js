// Connects the controls, the writing area and the server.
import { api } from "./api.js";
import { Dictation } from "./dictation.js";
import { AddDialog, ManageDialog } from "./handwritings.js";
import { KeptText } from "./kept-text.js";
import { Look } from "./look.js";
import { Paper } from "./paper.js";
import { Problem } from "./problem.js";
import { read, write } from "./storage.js";
import { explain, localNumber, switchLanguage, t, translatePage } from "./strings.js";

const REMEMBER = "khatt-handwriting";
const KEEP_EVERY = 500; // ms
const QUIET_LEVEL = 0.002; // below this a microphone is muted or not the one being spoken into
const QUIET_SECONDS = 5;
const LOUD_LEVEL = 0.15; // fills the ring around the button

const find = (id) => document.getElementById(id);
const speak = find("speak");
const choice = find("handwriting");

let state = "idle"; // then "starting", "listening", "finishing"
let dictation = null;
let saved = []; // handwritings on this computer
let current = null; // id of the chosen one, or null for the standard font
let message = null; // {key or problem, values}, kept so that it can be translated
let undoClear = null;
const keptText = new KeptText();
let keeping = null; // timer of the next save of the text

const paper = new Paper(find("sheet"), find("writing"), { drawInk, onChange: onTextChanged });
const look = new Look(find("sheet"), find("page-menu"), { onChange: showLook });
const addDialog = new AddDialog({ onSaved: useNew, onImproved: showImproved });
const manageDialog = new ManageDialog({
  getList: refreshList,
  onAddPages: (one) => addDialog.open(one),
  onRenamed: showRenamed,
  onRemoved: dropRemoved,
});

// --- Messages

function say(key, values) {
  message = key ? { key, values } : null;
  showMessage();
}

function complain(problem) {
  if (!(problem instanceof Problem)) console.error(problem);
  message = { problem };
  showMessage();
}

function showMessage() {
  const place = find("message");
  const isProblem = Boolean(message?.problem) || ["tooQuiet", "noSpeech"].includes(message?.key);
  place.classList.toggle("problem-text", isProblem);
  place.textContent = !message ? "" : message.problem ? explain(message.problem) : t(message.key, message.values);
  find("undo").hidden = message?.key !== "cleared";
}

// --- Keeping the text

function onTextChanged() {
  showTools();
  keeping ??= setTimeout(keepText, KEEP_EVERY);
}

function keepText() {
  clearTimeout(keeping);
  keeping = null;
  if (!keptText.save(paper.text)) say("notKept");
}

addEventListener("pagehide", () => keeping && keepText());

// --- Speaking

function setState(next) {
  state = next;
  speak.dataset.state = state;
  speak.setAttribute("aria-disabled", state === "starting" || state === "finishing");
  if (state !== "listening") speak.style.setProperty("--level", 0);
  showTools();
}

function showTools() {
  find("speak-label").textContent = t({ idle: "start", listening: "stop" }[state] ?? state);
  const idle = state === "idle";
  for (const id of ["handwriting", "add", "manage", "page-settings"]) find(id).disabled = !idle;
  for (const id of ["copy", "save-picture", "clear"]) find(id).disabled = !idle || paper.isEmpty;
  find("manage").hidden = !saved.length;
  find("hint").hidden = !idle || !paper.isEmpty;
}

async function startSpeaking() {
  find("page-menu").hidePopover(); // settled words must not move while somebody speaks
  setState("starting");
  say(null);
  await loaded; // the button may be pressed before the page knows the chosen handwriting
  paper.setLive(true);
  dictation = newDictation();
  try {
    await dictation.start();
  } catch (problem) {
    dictation.end(problem);
    return;
  }
  if (dictation.stopping || dictation.ended) return;
  setState("listening");
  say("listening");
  silence.start();
}

function newDictation() {
  const recording = []; // the words of this recording; earlier ones stay above it
  const handwriting = current;
  const dictation = new Dictation({
    handwriting,
    onText({ settled_from: from, words }) {
      // Late ink, after the user has chosen another handwriting. Before the end nothing may be dropped.
      if (dictation.ended && handwriting !== current) return;
      paper.update(recording, from, words);
      onTextChanged();
      if (message?.key === "tooQuiet") say("listening");
    },
    onLevel(level) {
      speak.style.setProperty("--level", Math.min(1, level / LOUD_LEVEL).toFixed(2));
      if (level > QUIET_LEVEL) silence.heard();
    },
    onStopping() {
      silence.stop();
      setState("finishing");
    },
    onWaiting: () => say("stillWorking"),
    onEnd: (problem) => finishSpeaking(recording, problem),
  });
  return dictation;
}

function finishSpeaking(recording, problem) {
  silence.stop();
  // Without a final text from the server, what is on the page is all there will be.
  recording.forEach((word) => word.update({ settled: true }));
  paper.setLive(false);
  setState("idle");
  if (problem) complain(problem);
  else say(recording.length ? "stopped" : "noSpeech");
}

// Tells the user when nothing is heard. A timer, because a muted microphone may send no audio at all.
const silence = {
  start() {
    this.heard();
    this.timer = setInterval(() => {
      const isQuiet = performance.now() - this.since > QUIET_SECONDS * 1000;
      if (isQuiet && message?.key === "listening") say("tooQuiet");
    }, 500);
  },
  heard() {
    this.since = performance.now();
  },
  stop() {
    clearInterval(this.timer);
  },
};

speak.addEventListener("click", () => {
  if (state === "idle") startSpeaking();
  else if (state === "listening") dictation.stop();
});

// --- Handwriting

// Returns null when the answer is out of date, because another handwriting was chosen meanwhile.
async function drawInk(words) {
  const handwriting = current;
  if (!handwriting) return words.map(() => null);
  try {
    const inks = await api.draw(handwriting, words);
    return handwriting === current ? inks : null;
  } catch (problem) {
    if (handwriting !== current) return null;
    complain(problem);
    return words.map(() => null); // the words stay readable in the standard font
  }
}

function showChoices() {
  if (!saved.some((one) => one.id === current)) current = null;
  choice.replaceChildren(new Option(t("standardFont"), ""), ...saved.map((one) => new Option(one.name, one.id)));
  choice.value = current ?? "";
}

function choose(id) {
  current = id || null;
  if (!write(REMEMBER, current)) say("choiceNotKept");
  showChoices();
  showTools();
  return paper.redraw();
}

function useNew(handwriting) {
  saved.push(handwriting);
  choose(handwriting.id);
  say("saved", { name: handwriting.name });
}

function showRenamed(handwriting) {
  saved = saved.map((one) => (one.id === handwriting.id ? handwriting : one));
  showChoices();
}

function showImproved(handwriting) {
  showRenamed(handwriting);
  if (current === handwriting.id) paper.redraw(); // the new version has new ink addresses
  say("improved", { name: handwriting.name, count: localNumber(handwriting.pages) });
}

// The saved handwritings as they are now: another tab may have changed them.
async function refreshList() {
  const before = saved.find((one) => one.id === current);
  saved = await api.handwritings();
  const after = saved.find((one) => one.id === current);
  if (current && !after) choose(null);
  else if (after?.revision !== before?.revision) paper.redraw();
  showChoices();
  showTools();
  return saved;
}

function dropRemoved(handwriting) {
  saved = saved.filter((one) => one.id !== handwriting.id);
  if (current === handwriting.id) choose(null);
  showChoices();
  showTools();
  say("removed", { name: handwriting.name });
}

choice.addEventListener("change", () => choose(choice.value));
find("add").addEventListener("click", () => addDialog.open());
find("manage").addEventListener("click", () => manageDialog.open());

// --- The page as a whole

function showLook(isStored) {
  paper.alignRules();
  if (!isStored) say("lookNotKept");
}

find("copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(paper.text);
    say("copied");
  } catch (error) {
    console.error(error);
    say("copyFailed");
  }
});

find("save-picture").addEventListener("click", async () => {
  try {
    const address = URL.createObjectURL(await paper.toPicture());
    const link = document.createElement("a");
    link.href = address;
    link.download = "khatt.png";
    link.click();
    setTimeout(() => URL.revokeObjectURL(address), 60000); // the download needs it for a moment
  } catch (error) {
    console.error(error);
    say("saveFailed");
  }
});

find("clear").addEventListener("click", () => {
  undoClear = paper.clear();
  showTools();
  keepText();
  say("cleared");
  speak.focus();
});

find("undo").addEventListener("click", () => {
  undoClear();
  showTools();
  say(null);
  keepText();
  paper.redraw(); // the handwriting may have been changed since
  speak.focus();
});

find("language").addEventListener("click", () => {
  switchLanguage();
  showLanguage();
});

function showLanguage() {
  translatePage();
  look.translate();
  showChoices();
  showTools();
  showMessage();
}

// The text of the last visit and the saved handwritings.
async function load() {
  const [text] = await Promise.all([keptText.open(), loadHandwritings()]);
  paper.restore(text);
  showTools();
  paper.redraw(); // also reads the handwriting, which takes a second, before the first word needs it
}

async function loadHandwritings() {
  try {
    saved = await api.handwritings();
  } catch (problem) {
    complain(problem);
  }
  current = read(REMEMBER);
  showChoices(); // forgets the remembered one if it was deleted
}

setState("idle");
translatePage();
showChoices();
const loaded = load();
