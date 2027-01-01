// The two dialogs: add a handwriting, and manage the saved ones.
import { api } from "./backend.js";
import { choiceGroup, closeChoice } from "./choices.js";
import { attempt, find, make, setUpDialog, showProblem } from "./dialogs.js";
import { directionIn, drawSample } from "./word.js";
import { PASSAGES } from "./passages.js";
import { Problem } from "./problem.js";
import { backupName, saveFile } from "./save-file.js";
import { LANGUAGES } from "./speech-options.js";
import { localNumber, localPercent, t } from "./strings.js";
import { languageOf } from "./styles.js";

const MAX_PAGES = 5; // the same limits as in murmurink/server/uploads.py
const MAX_FILE_BYTES = 25 * 1024 * 1024;
const POLL_EVERY = 300;
const ASK_AGAIN = 5 * 60 * 1000; // ms; the server drops a preview after half an hour without a question
const FROM_PHOTO = "photo"; // Murmurink reads the page itself
const SUGGESTED = "suggested";
const OWN_TEXT = "own";
const RENAME = 1; // places of the buttons in a row of the list
const REMOVE = 3;

export class AddDialog {
  // onSaved(handwriting) once it is stored. getLanguages() says which can be learned, that of the speaker first.
  constructor({ onSaved, getLanguages }) {
    Object.assign(this, { onSaved, getLanguages });
    this.dialog = find("#add-dialog");
    this.steps = ["#pages-step", "#learning-step", "#preview-step"].map((id) => find(id));
    this.pages = []; // {file, address, choice, text}
    this.job = null;
    setUpDialog(this.dialog, () => this.reset());
    find("#hand-language").addEventListener("change", ({ target }) => this.use(target.value));
    find("#photos").addEventListener("change", (event) => this.addPhotos(event.target));
    find("#pages-step").addEventListener("submit", (event) => this.submit(event, () => this.learn()));
    find("#preview-step").addEventListener("submit", (event) => this.submit(event, () => this.save()));
    find("#cancel-learning").addEventListener("click", () => this.backToPages());
    find("#other-photos").addEventListener("click", () => this.backToPages());
  }

  open() {
    showProblem(this.dialog, null);
    this.showLanguages();
    this.showStep("#pages-step");
    this.dialog.showModal();
  }

  submit(event, action) {
    event.preventDefault();
    attempt(this.dialog, action);
  }

  showStep(id) {
    this.steps.forEach((step) => (step.hidden = `#${step.id}` !== id));
  }

  // --- Choosing pages

  // Says for which language the handwriting will be used, whatever language is spoken at the moment.
  showLanguages() {
    const learnable = this.getLanguages();
    const group = choiceGroup("hand-language", t("handLanguage"), Object.entries(LANGUAGES), learnable[0]);
    for (const language of Object.keys(LANGUAGES)) {
      if (!learnable.includes(language)) closeChoice(group, language, t("notYet"));
    }
    find("#hand-language").replaceChildren(group);
    this.use(learnable[0]);
  }

  // The pages are in this language: show its help and its text to copy.
  use(language) {
    this.language = language;
    const direction = { lang: language, dir: directionIn(language) };
    Object.assign(find("#passage"), direction).replaceChildren(...PASSAGES[language].split("\n").map((line) => make("p", {}, line)));
    find("#photo-help").textContent = t("photoHelp", { language: t(`in_${language}`) });
    find("#write-help").textContent = t(`writeHelp_${language}`);
    this.showPages();
  }

  addPhotos(input) {
    const files = [...input.files];
    input.value = ""; // so that the same file can be chosen again
    attempt(this.dialog, async () => {
      if (this.pages.length + files.length > MAX_PAGES) throw new Problem("too_many_pages");
      for (const file of files) {
        this.pages.push({
          file, address: URL.createObjectURL(file), text: "",
          choice: FROM_PHOTO,
        });
      }
      this.showPages();
    });
  }

  showPages() {
    find("#pages").replaceChildren(...this.pages.map((page, i) => this.pageCard(page, i)));
    find("#learn").disabled = !this.pages.length;
  }

  pageCard(page, index) {
    const number = localNumber(index + 1);
    const photo = make("img", { className: "photo", src: page.address, alt: page.file.name });
    photo.addEventListener("error", () => (photo.alt = t("cannotPreview")));
    const removeButton = make("button", { type: "button", className: "quiet" }, t("removePage"));
    removeButton.setAttribute("aria-label", `${t("removePage")}: ${t("pageNumber", { number })}`);
    removeButton.addEventListener("click", () => this.removePage(page));

    const choice = make("select", { id: `choice-${index}` },
      new Option(t("fromPhoto"), FROM_PHOTO),
      new Option(t("suggestedText"), SUGGESTED),
      new Option(t("ownText"), OWN_TEXT));
    choice.value = page.choice;
    const text = make("textarea", { id: `text-${index}`, dir: directionIn(this.language), lang: this.language, value: page.text });
    const own = make("div", {}, make("label", { htmlFor: text.id }, t("ownTextLabel")), text);
    own.hidden = page.choice !== OWN_TEXT;
    choice.addEventListener("change", () => {
      page.choice = choice.value;
      own.hidden = page.choice !== OWN_TEXT;
    });
    text.addEventListener("input", () => (page.text = text.value));

    return make("li", {}, photo, make("div", {},
      make("div", { className: "page-head" }, t("pageNumber", { number }), removeButton),
      make("label", { htmlFor: choice.id }, t("pageSays")), choice, own));
  }

  dropPhotos() {
    this.pages.forEach((page) => URL.revokeObjectURL(page.address));
    this.pages = [];
  }

  removePage(page) {
    URL.revokeObjectURL(page.address);
    this.pages = this.pages.filter((other) => other !== page);
    this.showPages();
    find("#photos").focus();
  }

  // --- Learning

  async learn() {
    const pages = this.checkedPages();
    const attemptNumber = (this.attemptNumber = (this.attemptNumber ?? 0) + 1);
    const isCurrent = () => this.attemptNumber === attemptNumber;
    this.showProgress(0, "uploading");
    this.showStep("#learning-step");
    find("#cancel-learning").focus();
    try {
      const started = await api.startLearning(pages, this.language);
      if (!isCurrent()) {
        await api.discard(started.id); // cancelled during the upload
        return;
      }
      this.job = started.id;
      const job = await this.follow(started, isCurrent);
      if (!isCurrent()) return;
      if (job.error) throw new Problem(job.error.code, { ...job.error, language: this.language });
      await this.preview(job.id);
    } catch (error) {
      if (!isCurrent()) return; // the user has already left this attempt
      this.job = null;
      this.showStep("#pages-step");
      throw error;
    }
  }

  // The chosen files with their texts, as the server wants them.
  checkedPages() {
    if (!this.pages.length) throw new Problem("no_pages");
    return this.pages.map(({ file, choice, text }, i) => {
      const page = i + 1;
      if (file.size > MAX_FILE_BYTES) throw new Problem("file_too_big", { page });
      const says = { [FROM_PHOTO]: "", [SUGGESTED]: PASSAGES[this.language], [OWN_TEXT]: text }[choice];
      if (choice === OWN_TEXT && !says.trim()) throw new Problem("no_text", { page });
      return { file, text: says };
    });
  }

  // Show the progress until learning is over or the user leaves; returns the job as last seen.
  async follow(job, isCurrent) {
    while (job.state === "learning" && isCurrent()) {
      if (job.download) this.showProgress(job.download.done / job.download.total, "learningDownload"); // only without a server
      else this.showProgress(job.progress, "learning");
      await new Promise((resolve) => setTimeout(resolve, POLL_EVERY));
      if (isCurrent()) job = await api.learning(job.id);
    }
    return job;
  }

  showProgress(progress, message) {
    find("#learning-message").textContent = t(message);
    find("#learning-step progress").value = progress;
    find("#learning-percent").textContent = localPercent(progress);
  }

  async preview(id) {
    this.showStep("#preview-step");
    this.askForName();
    clearInterval(this.asking);
    this.asking = setInterval(() => api.learning(id).catch((error) => console.warn("The preview is gone", error)), ASK_AGAIN);
    await drawSample(find("#sample"), (words) => api.draw(id, words), this.language);
  }

  askForName() {
    const name = find("#new-name");
    name.value = "";
    name.placeholder = t("nameExample");
    name.focus();
  }

  async save() {
    // An empty box takes the suggested name that is shown in it.
    const saved = await api.save(this.job, find("#new-name").value.trim() || t("nameExample"));
    this.job = null;
    this.dialog.close();
    this.dropPhotos();
    this.onSaved(saved);
  }

  backToPages() {
    this.reset();
    this.showStep("#pages-step");
    find("#photos").focus();
  }

  // Stop learning, or drop a preview that was not saved. The chosen photos stay for another try.
  reset() {
    this.attemptNumber = (this.attemptNumber ?? 0) + 1;
    const job = this.job;
    this.job = null;
    clearInterval(this.asking);
    find("#sample").replaceChildren();
    // Nothing is lost if this fails: the server drops the job when the next one starts.
    if (job) api.discard(job).catch((error) => console.warn("Could not discard a handwriting", error));
  }
}

export class ManageDialog {
  // getList() resolves to the saved handwritings; onRenamed(one) and onRemoved(one) after each change.
  constructor({ getList, onRenamed, onRemoved }) {
    Object.assign(this, { getList, onRenamed, onRemoved });
    this.dialog = find("#manage-dialog");
    setUpDialog(this.dialog, () => {});
  }

  async open() {
    await attempt(this.dialog, () => this.showList());
    if (!this.dialog.open) this.dialog.showModal();
  }

  async showList() {
    const list = await this.getList();
    this.areMixed = new Set(list.map(languageOf)).size > 1;
    const rows = list.map((one) => this.row(one));
    find("#saved").replaceChildren(...(rows.length ? rows : [make("li", {}, t("noneSaved"))]));
  }

  button(text, action, className = "") {
    const button = make("button", { type: "button", className }, text);
    button.addEventListener("click", action);
    return button;
  }

  row(one) {
    const row = make("li");
    this.showName(row, one);
    return row;
  }

  showName(row, one) {
    const name = make("span", { className: "name" },
      make("bdi", {}, one.name),
      make("small", {}, (this.areMixed ? `${LANGUAGES[languageOf(one)]} · ` : "") + t("pageCount", { count: localNumber(one.pages) })));
    const rename = this.button(t("rename"), () => this.askName(row, one));
    const backup = this.button(t("saveBackup"), () => attempt(this.dialog, async () => {
      if (await saveFile(await api.backup(one.id), backupName(one.name))) backup.textContent = t("backupSaved");
    }));
    const remove = this.button(t("remove"), () => this.askRemoval(row, one), "quiet");
    rename.setAttribute("aria-label", `${t("rename")}: ${one.name}`);
    remove.setAttribute("aria-label", `${t("remove")}: ${one.name}`);
    row.replaceChildren(name, rename, backup, remove);
  }

  // Put a row back after a question, with the keyboard on the button that asked it.
  restore(row, one, asked) {
    this.showName(row, one);
    find(`button:nth-of-type(${asked})`, row).focus();
  }

  askName(row, one) {
    const input = make("input", { className: "name", value: one.name, maxLength: 40, dir: "auto" });
    input.setAttribute("aria-label", t("nameLabel"));
    const save = () => attempt(this.dialog, async () => {
      const renamed = await api.rename(one.id, input.value);
      this.onRenamed(renamed);
      this.restore(row, renamed, RENAME);
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter") save();
      if (event.key === "Escape") {
        event.preventDefault(); // Escape would close the whole dialog
        this.restore(row, one, RENAME);
      }
    });
    row.replaceChildren(input, this.button(t("save"), save, "primary"),
      this.button(t("cancel"), () => this.restore(row, one, RENAME), "quiet"));
    input.select();
  }

  askRemoval(row, one) {
    const keep = this.button(t("keep"), () => this.restore(row, one, REMOVE));
    const remove = this.button(t("remove"), () => attempt(this.dialog, async () => {
      await api.remove(one.id);
      this.onRemoved(one);
      await this.showList();
      find(".close", this.dialog).focus();
    }), "danger");
    row.replaceChildren(make("span", { className: "name" }, t("confirmRemove", { name: one.name })), remove, keep);
    keep.focus();
  }
}

