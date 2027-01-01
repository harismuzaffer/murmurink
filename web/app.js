// Connects the controls, the writing area and what does the work (backend.js).
import { account, isStillMine, watchLogin } from "./account.js";
import { AccountMenu } from "./account-menu.js";
import { api, isApp } from "./backend.js";
import { Dictation } from "./dictation.js";
import { choiceGroup } from "./choices.js";
import { AddDialog, ManageDialog } from "./handwritings.js";
import { FixBubble } from "./fix-bubble.js";
import { Fixes } from "./fixes.js";
import { GettingReady } from "./getting-ready.js";
import { addHarakat, removeHarakat } from "./harakat.js";
import { KeptText } from "./kept-text.js";
import { Layout } from "./layout.js";
import { Look } from "./look.js";
import { Offer } from "./offer.js";
import { Corrections, OwnWordsDialog, remember } from "./own-words.js";
import { toPicture } from "./page-picture.js";
import { Paper } from "./paper.js";
import { Phone } from "./phone.js";
import { Problem } from "./problem.js";
import { backupName, saveFile } from "./save-file.js";
import { LANGUAGES, SpeechOptions } from "./speech-options.js";
import { forgetAll, read, write } from "./storage.js";
import { languageOf, Styles } from "./styles.js";
import { chooseLanguage, explain, language, localNumber, t, translatePage } from "./strings.js";
import { directionIn } from "./word.js";

// Where the choice for a language is kept. Arabic was the first one, and has the name from then.
const rememberFor = (language) => `khatt-handwriting${language === "ar" ? "" : `-${language}`}`;
const KEEP_EVERY = 500; // ms
const QUIET_LEVEL = 0.002; // below this a microphone is muted or not the one being spoken into
const QUIET_SECONDS = 5;
const LOUD_LEVEL = 0.15; // fills the ring around the button

const LASTING = ["cleared", "addingHarakat", "stillWorking", "slowDevice", "firstDownload", "downloading"]; // messages that are true for as long as they stand

// On an empty page: what to do, in the language that is spoken and in its handwriting.
const INVITATION = { ar: "تكلّم أو اكتب هنا.", en: "Speak or type here.", ur: "بولیں یا یہاں لکھیں۔" };
const PAGE_LANGUAGES = [["en", "English"], ["ar", "العربية"]]; // of the buttons

// After these the login may be over. A connection that is refused for that reason gives no reason at all.
const LOGIN_PROBLEMS = ["logged_out", "server_down"];

const find = (id) => document.getElementById(id);
const speak = find("speak");

let state = "idle"; // then "starting", "listening", "finishing"
let dictation = null;
let saved = []; // handwritings on this computer
let hands = {}; // language: id of the one chosen for it; without one a ready-made style is used. Replaced as a whole.
let message = null; // {key or problem, values}, kept so that it can be translated
let undoClear = null;
const keptText = new KeptText();
let keeping = null; // timer of the next save of the text
let languageWaits = false; // it was chosen while somebody spoke, and must be downloaded first
let isLeaving = false; // the text in this browser is removed, and must not be stored again

const paper = new Paper(find("sheet"), find("writing"), { drawInk, onChange: onEdited, onPlace: onMoved, buttons: find("writing-tools") });
const phone = new Phone(paper);
const layout = new Layout(paper.editor);
const options = new SpeechOptions(find("speech-menu"), find("speech-choices"), {
  onChange: showSpeechChoice, onOwnWords: openOwnWords, onAdd: addLanguage,
});
const fixes = new Fixes(paper, { onChange: onFixed, onMade: showFix, onBare: addMissingHarakat });
const fixBubble = new FixBubble(fixes, find("sheet"));
const offer = new Offer(find("offer"), { onLeft: () => speak.focus() });
const corrections = new Corrections(paper.editor, offerOwnWord);
const ownWordsDialog = new OwnWordsDialog();
const styles = new Styles(paper, { onHandwriting: choose, onStyle: showStyle });
const look = new Look(find("sheet"), find("page-menu"), { onChange: showLook });
const addDialog = new AddDialog({ onSaved: useNew, getLanguages: learnableLanguages });
const manageDialog = new ManageDialog({
  getList: refreshList,
  onRenamed: showRenamed,
  onRemoved: dropRemoved,
});
const ready = new GettingReady({ getWishes: () => options.wishes, say, complain, onChange: showTools, onReady: loadAbilities });
new AccountMenu({ onPasswordChanged: () => say("passwordChanged"), onLeaving: stopKeeping });

// --- Messages

function say(key, values) {
  message = key ? { key, values } : null;
  showMessage();
}

function complain(problem) {
  if (!(problem instanceof Problem)) console.error(problem);
  message = { problem };
  showMessage();
  if (account && LOGIN_PROBLEMS.includes(problem.code)) checkLogin();
}

const hasProblem = () => Boolean(message?.problem) || ["tooQuiet", "noSpeech"].includes(message?.key);

function showMessage() {
  const place = find("message");
  const isProblem = hasProblem();
  place.classList.toggle("problem-text", isProblem);
  place.textContent = !message ? "" : message.problem ? explain(message.problem) : t(message.key, message.values);
  find("undo").hidden = message?.key !== "cleared";
  phone.showNotice(isProblem || LASTING.includes(message?.key));
  if (isProblem || message?.key === "cleared") offer.hide(); // these are more important
}

// --- Keeping the text

function onEdited() {
  if (message?.key === "stopped") say(null); // the user has found out how
  onFixed();
}

function onFixed() {
  fixes.refresh();
  if (offer.about && !fixes.isMade(offer.about)) offer.hide();
  onMoved();
  onTextChanged();
}

// The cursor is at another place, or in another word.
function onMoved() {
  showEditTools();
  fixBubble.look();
  corrections.look();
}

function onTextChanged() {
  showTools();
  if (state === "idle") styles.fitLines();
  if (!isLeaving) keeping ??= setTimeout(keepText, KEEP_EVERY);
}

function keepText() {
  clearTimeout(keeping);
  keeping = null;
  if (!keptText.save(paper.text)) say("notKept");
}

addEventListener("pagehide", () => keeping && keepText());

// --- The login

function stopKeeping() {
  isLeaving = true;
  clearTimeout(keeping);
  keeping = null;
}

// The text stays in the browser under this account, and is there again after the next login.
function goToLogin() {
  if (keeping) keepText();
  location.replace("/"); // leads to the login, or to the page of whoever is logged in now
}

async function checkLogin() {
  if (!(await isStillMine())) goToLogin();
}

document.addEventListener("khatt-login-ended", goToLogin);

watchLogin((isForgotten) => {
  if (isForgotten) {
    stopKeeping();
    forgetAll(); // the other tab could not reach what belongs to this tab only
  }
  goToLogin();
});

// --- Speaking

function setState(next) {
  state = next;
  speak.dataset.state = state;
  if (state !== "listening") showLevel(0);
  showTools();
}

// The ring around the button.
function showLevel(level) {
  find("speaking").style.setProperty("--level", level);
}

function showTools() {
  speak.setAttribute("aria-disabled", state === "starting" || state === "finishing" || ready.isDownloading);
  const label = t({ idle: "start", listening: "stop" }[state] ?? state);
  find("speak-label").textContent = label;
  find("speak-short").textContent = t({ idle: "start_short", listening: "stop_short" }[state] ?? "wait_short");
  speak.setAttribute("aria-label", label);
  const idle = state === "idle";
  for (const id of ["hand-settings", "add", "manage", "page-settings", "open-settings", "open-account"]) find(id).disabled = !idle;
  find("speech-settings").disabled = !idle && state !== "listening";
  for (const id of ["copy", "save-picture", "clear"]) find(id).disabled = !idle || paper.isEmpty;
  find("speech-settings").hidden = options.hasOneLanguage;
  document.body.classList.toggle("speaking", !idle);
  find("hint").hidden = !idle || !paper.isEmpty;
  showHint();
  showEditTools();
}

function showHint() {
  const direction = directionIn(options.language);
  Object.assign(find("hint"), { lang: options.language, dir: direction, textContent: INVITATION[options.language] });
  paper.setBlankDirection(directionIn(options.inUse));
}

function showEditTools() {
  const { editor } = paper;
  find("make-title").setAttribute("aria-pressed", layout.isTitle);
  find("undo-edit").disabled = !editor.history.done.length;
  find("redo-edit").disabled = !editor.history.undone.length;
}

async function startSpeaking() {
  closeMenus(); // some choices move the words, which must stay in place while somebody speaks
  setState("starting");
  say(null);
  await loaded; // the button may be pressed before the page knows the chosen handwriting
  if (await ready.mustAsk()) {
    setState("idle");
    ready.start({ isChosen: true });
    return;
  }
  dictation = newDictation();
  dictation.recording = paper.startRecording(dictation.wishes.language);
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

// The speaker goes on in another language. The recording in the old one gets its last words from the server, and only
// then the new one starts there. The microphone never stops, so no word is lost.
function changeLanguage() {
  if (!dictation.recording) { // chosen again before the new recording has started
    dictation.wishes = { ...dictation.wishes, ...options.wishes };
    return;
  }
  const next = newDictation();
  dictation.next = next;
  next.takeOver(dictation);
  dictation = next;
}

function startNext(next, before) {
  next.hasEarlierWords = before.hasEarlierWords || before.recording.length > 0;
  paper.endRecording();
  next.recording = paper.startRecording(next.wishes.language);
  onTextChanged();
  if (message?.key === "slowDevice") say("listening");
  next.connect();
}

function newDictation() {
  const chosen = hands;
  const dictation = new Dictation({
    wishes: { ...handsToAskFor(), ...options.wishes },
    onText({ settled_from: from, words, language }) {
      // Late ink, after the user has chosen another handwriting. Before the end nothing may be dropped.
      if (dictation.ended && chosen !== hands) return;
      if (language && !dictation.next && !dictation.ended) options.follow(language);
      paper.update(dictation.recording, from, words);
      onTextChanged();
      if (message?.key === "tooQuiet") say("listening");
    },
    onHarakat({ words }) {
      paper.addHarakat(fixes.wordsFor(dictation.recording, words), chosen === hands);
      onTextChanged();
    },
    onFix: (fix) => fixes.take(dictation.recording, fix, chosen === hands),
    onLevel(level) {
      showLevel(Math.min(1, level / LOUD_LEVEL).toFixed(2));
      if (level > QUIET_LEVEL) silence.heard();
    },
    onStopping(problem) {
      if (dictation.next) return;
      if (problem) complain(problem); // at once: somebody who goes on speaking must see that nobody listens
      silence.stop();
      setState("finishing");
    },
    onWaiting: () => dictation.reason || say("stillWorking"),
    onSlow(isSlow) {
      if (isSlow && !message?.problem) say("slowDevice");
      if (!isSlow && message?.key === "slowDevice") say("listening");
    },
    onEnd(problem) {
      const { next } = dictation;
      if (!next) finishSpeaking(dictation, problem);
      else if (problem) next.end(problem);
      else startNext(next, dictation);
    },
  });
  return dictation;
}

function finishSpeaking({ recording, hasEarlierWords }, problem) {
  silence.stop();
  // Without a final text from the server, what is on the page is all there will be.
  paper.endRecording();
  options.follow(null);
  onTextChanged();
  setState("idle");
  if (languageWaits) {
    languageWaits = false;
    ready.start({ isChosen: true });
    return;
  }
  if (problem && message?.problem === problem) return; // shown since it stopped; a screen reader would say it again
  if (problem) complain(problem);
  else say(recording?.length || hasEarlierWords ? "stopped" : "noSpeech");
}

function closeMenus() {
  document.querySelectorAll(".menu:popover-open").forEach((menu) => menu.hidePopover());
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
  if (ready.isDownloading) return;
  if (state === "idle") startSpeaking();
  else if (state === "listening") dictation.stop();
});

// While somebody speaks, Enter is a new line and never the Stop button, which has the focus after Start was
// pressed. The space bar still stops.
document.addEventListener("keydown", (event) => {
  const isElsewhere = document.activeElement === speak || document.activeElement === document.body;
  if (event.key !== "Enter" || state === "idle" || !isElsewhere) return;
  event.preventDefault();
  if (!event.repeat && state !== "starting") layout.newLine(); // the key may still be down from Start
});

// --- Handwriting

// What the start message of a dictation says about them. The first name is all that the device knows so far.
function handsToAskFor() {
  const handwriting = hands.ar ?? null;
  return Object.keys(hands).some((language) => language !== "ar") ? { handwriting, handwritings: hands } : { handwriting };
}

// Ink for words, each with its `language`. Without words the handwritings only get ready.
// Returns null when the answer is out of date, because another handwriting was chosen meanwhile.
async function drawInk(words) {
  const chosen = hands;
  const inks = words.map(() => null); // these words stay readable in the standard font
  try {
    for (const [language, id] of Object.entries(chosen)) {
      const own = words.filter((word) => word.language === language);
      if (words.length && !own.length) continue;
      const drawn = await api.draw(id, own);
      if (chosen !== hands) return null;
      own.forEach((word, i) => (inks[words.indexOf(word)] = drawn[i]));
    }
  } catch (problem) {
    if (chosen !== hands) return null;
    complain(problem);
  }
  return inks;
}

// The languages whose handwriting can be learned, that of the speaker first.
function learnableLanguages() {
  const { hands: learnable } = options.abilities;
  return learnable.toSorted((one, other) => (other === options.language) - (one === options.language));
}

function showChoices() {
  const isThere = ([language, id]) => saved.some((one) => one.id === id && languageOf(one) === language);
  const kept = Object.entries(hands).filter(isThere);
  if (kept.length < Object.keys(hands).length) hands = Object.fromEntries(kept);
  styles.show(saved, hands, options.language, options.abilities.hands);
}

// Use a handwriting for its language, or with null a ready-made style.
function choose(language, id) {
  const { [language]: _, ...others } = hands;
  hands = id ? { ...others, [language]: id } : others;
  if (!write(rememberFor(language), id)) say("choiceNotKept");
  showChoices();
  showTools();
  return paper.redraw();
}

function showStyle(isStored) {
  showChoices();
  if (!isStored) say("styleNotKept");
}

function useNew(handwriting) {
  saved.push(handwriting);
  const language = languageOf(handwriting);
  choose(language, handwriting.id);
  say("saved", { name: handwriting.name, language: t(`in_${language}`) });
}

function showRenamed(handwriting) {
  saved = saved.map((one) => (one.id === handwriting.id ? handwriting : one));
  showChoices();
}

// The saved handwritings as they are now: another tab may have changed them.
async function refreshList() {
  saved = await api.handwritings();
  for (const [language, id] of Object.entries(hands)) if (!saved.some((one) => one.id === id)) choose(language, null);
  showChoices();
  showTools();
  return saved;
}

function dropRemoved(handwriting) {
  saved = saved.filter((one) => one.id !== handwriting.id);
  const language = languageOf(handwriting);
  if (hands[language] === handwriting.id) choose(language, null);
  showChoices();
  showTools();
  say("removed", { name: handwriting.name });
}

for (const [id, dialog] of [["add", addDialog], ["manage", manageDialog]]) {
  find(id).addEventListener("click", () => {
    find("hand-menu").hidePopover();
    dialog.open();
  });
}

find("open-backup").hidden = !api.openBackup;
find("open-backup").addEventListener("click", () => {
  find("hand-menu").hidePopover();
  find("backup-file").click();
});

find("backup-file").addEventListener("change", async ({ target }) => {
  const [file] = target.files;
  target.value = ""; // so that the same file can be chosen again
  if (!file) return;
  say("openingBackup");
  try {
    showOpened(await api.openBackup(file));
  } catch (problem) {
    complain(problem);
  }
});

function showOpened({ handwritings, words, bad, isEverything }) {
  if (!isEverything) {
    useNew(handwritings[0]);
    return;
  }
  saved.push(...handwritings);
  // The last one of each language that has none in use, as somebody who has just moved here expects.
  for (const one of handwritings.toReversed()) if (!hands[languageOf(one)]) choose(languageOf(one), one.id);
  showChoices();
  const isNew = handwritings.length || words;
  const numbers = { hands: localNumber(handwritings.length), words: localNumber(words), bad: localNumber(bad) };
  say(bad ? "everythingPartly" : isNew ? "everythingOpened" : "nothingNew", numbers);
}

find("save-everything").addEventListener("click", async () => {
  find("hand-menu").hidePopover();
  try {
    const day = new Date().toLocaleDateString("sv"); // 2026-12-30
    if (await saveFile(await api.backupAll(), backupName(`Murmurink ${day}`))) say("backupSaved");
  } catch (problem) {
    complain(problem);
  }
});

// --- How Murmurink listens

// Not while somebody speaks: the recogniser in use must finish its last words first.
async function useChosenLanguage() {
  if (state === "listening" && (await mustDownload())) {
    languageWaits = true; // nobody should speak on for a minute without seeing a word
    dictation.stop();
  } else if (state === "listening") {
    changeLanguage();
  } else {
    ready.start({ isChosen: true });
  }
}

async function mustDownload() {
  try {
    return await ready.mustDownload();
  } catch (problem) {
    console.warn("It is not known what must be downloaded", problem);
    return false; // the new recording finds out, and tells
  }
}

// Another language to follow the speaker into.
function addLanguage(language) {
  closeMenus(); // the progress is below them
  ready.start({ isChosen: true, also: language });
}

// In the app nobody expects a microphone that still listens behind other apps.
document.addEventListener("visibilitychange", () => {
  if (isApp && document.hidden && state === "listening") dictation.stop();
});

async function showSpeechChoice(name, isStored) {
  if (name === "language") {
    showChoices();
    useChosenLanguage();
  }
  showTools();
  if (name === "notice" && options.notices && !ready.isNeeded) ready.start({ isChosen: true });
  if (name === "harakat") {
    if (options.wishes.harakat && !ready.isNeeded) await ready.start({ isChosen: true });
    await switchHarakat();
  }
  if (!isStored) say("speechNotKept");
}

// Also for the text that is on the page already.
async function switchHarakat() {
  if (paper.isEmpty) return;
  const isWanted = () => options.chosen.harakat === "on";
  if (!isWanted()) {
    removeHarakat(paper);
    onTextChanged();
    say("harakatRemoved");
    return;
  }
  say("addingHarakat");
  try {
    await addHarakat(paper, { isWanted });
    if (message?.key === "addingHarakat") say("harakatAdded");
  } catch (problem) {
    complain(problem);
    options.set("harakat", "off");
    removeHarakat(paper, { onlyAdded: true }); // some may have come before the problem
  }
  onTextChanged();
}

// For words that the server has sent no harakat for, because it did not know that the page would show them.
async function addMissingHarakat(words) {
  if (!options.wishes.harakat || !words.some(({ language }) => language !== "en")) return;
  try {
    await addHarakat(paper, { isFor: (word) => words.includes(word) && !word.plain });
    onTextChanged();
  } catch (problem) {
    complain(problem);
  }
}

// --- Corrections

// Murmurink has changed something by itself: say what, with a way back. Later a click on the words offers it too.
function showFix(fix) {
  const text = () => t(fix.text ? "changed" : "cutOut", { heard: fix.heardText, text: fix.text });
  if (!hasProblem()) offer.show({ text, buttons: [[() => t("undo"), () => fixes.refuse(fix)]], about: fix });
}

function offerOwnWord(text, heard) {
  if (!options.hasFixes || hasProblem()) return;
  const keep = async () => {
    try {
      await remember(text, heard);
      say("wordKept", { text });
    } catch (problem) {
      complain(problem);
    }
  };
  const buttons = [[() => t("yes"), keep], [() => t("no"), () => corrections.decline(text)]];
  offer.show({ text: () => t("offerWord", { text }), buttons });
}

function openOwnWords() {
  find("settings-menu").hidePopover();
  ownWordsDialog.open();
}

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
    await saveFile(await toPicture(paper), "murmurink.png");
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
  speak.focus();
});

for (const [id, act] of Object.entries({
  "new-line": () => layout.newLine(),
  "new-paragraph": () => layout.newParagraph(),
  "make-title": () => layout.toggleTitle(),
  "undo-edit": () => paper.editor.undo(),
  "redo-edit": () => paper.editor.redo(),
})) {
  find(id).addEventListener("mousedown", (event) => event.preventDefault()); // the cursor stays in the text
  find(id).addEventListener("click", act);
}

find("page-language").addEventListener("change", ({ target }) => {
  chooseLanguage(target.value);
  showLanguage();
  closeMenus(); // they belong on the other side now
});

function showPageLanguage() {
  find("page-language").replaceChildren(choiceGroup("page-language", t("pageLanguage"), PAGE_LANGUAGES, language));
}

function showLanguage() {
  translatePage();
  showPageLanguage();
  look.translate();
  options.translate();
  offer.translate();
  ready.translate();
  showChoices();
  showTools();
  showMessage();
}

// The text of the last visit and the saved handwritings.
async function load() {
  const [text] = await Promise.all([keptText.open(), loadHandwritings(), loadAbilities()]);
  paper.restore(text);
  styles.fitLines(); // the text may have Urdu in it
  showTools();
  ready.start();
  paper.redraw(); // also reads the handwriting, which takes a second, before the first word needs it
}

async function loadAbilities() {
  try {
    options.allow(await api.abilities());
    showChoices();
  } catch (problem) {
    console.warn("The page does not know what the server can do, so it offers only the usual", problem);
  }
  showTools();
}

async function loadHandwritings() {
  try {
    saved = await api.handwritings();
  } catch (problem) {
    complain(problem);
  }
  hands = Object.fromEntries(Object.keys(LANGUAGES).map((language) => [language, read(rememberFor(language))]).filter(([, id]) => id));
  showChoices(); // forgets the remembered ones that were deleted
}

setState("idle");
translatePage();
showPageLanguage();
showChoices();
const loaded = load();
