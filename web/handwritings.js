// The two dialogs: add a handwriting, and rename or delete saved ones.
import { api } from "./api.js";
import { drawSample } from "./paper.js";
import { PASSAGE } from "./passages.js";
import { Problem } from "./problem.js";
import { explain, localNumber, t } from "./strings.js";

const MAX_PAGES = 8; // the same limits as in khatt/server/uploads.py
const MAX_FILE_BYTES = 25 * 1024 * 1024;
const POLL_EVERY = 300;
const FROM_PHOTO = "photo"; // Khatt reads the page itself
const SUGGESTED = "suggested";
const OWN_TEXT = "own";

const find = (selector, root = document) => root.querySelector(selector);

// Shorthand for a new element: make("button", {type: "button"}, "Text")
function make(tag, properties = {}, ...children) {
  const element = Object.assign(document.createElement(tag), properties);
  element.append(...children);
  return element;
}

function setUpDialog(dialog, onClose) {
  find(".close", dialog).addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", onClose);
}

function showProblem(dialog, problem) {
  const place = find(".problem", dialog);
  place.textContent = problem ? explain(problem) : "";
  if (problem) place.scrollIntoView({ block: "nearest" });
}

// Problems are shown; anything else is a bug and goes to the console as well.
async function attempt(dialog, action) {
  showProblem(dialog, null);
  try {
    await action();
  } catch (error) {
    if (!(error instanceof Problem)) console.error(error);
    showProblem(dialog, error);
  }
}

export class AddDialog {
  // onSaved(handwriting) once a new one is stored.
  constructor(onSaved) {
    this.onSaved = onSaved;
    this.dialog = find("#add-dialog");
    this.steps = ["#pages-step", "#learning-step", "#preview-step"].map((id) => find(id));
    this.pages = []; // {file, address, choice, text}
    this.job = null;
    setUpDialog(this.dialog, () => this.reset());
    find("#photos").addEventListener("change", (event) => this.addPhotos(event.target));
    find("#pages-step").addEventListener("submit", (event) => this.submit(event, () => this.learn()));
    find("#preview-step").addEventListener("submit", (event) => this.submit(event, () => this.save()));
    find("#cancel-learning").addEventListener("click", () => this.backToPages());
    find("#other-photos").addEventListener("click", () => this.backToPages());
  }

  open() {
    showProblem(this.dialog, null);
    find("#passage").replaceChildren(...PASSAGE.split("\n").map((line) => make("p", {}, line)));
    this.showPages();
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
    const text = make("textarea", { id: `text-${index}`, dir: "rtl", lang: "ar", value: page.text });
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
      const started = await api.startLearning(pages);
      if (!isCurrent()) {
        await api.discard(started.id); // cancelled during the upload
        return;
      }
      this.job = started.id;
      const job = await this.follow(started, isCurrent);
      if (!isCurrent()) return;
      if (job.error) throw new Problem(job.error.code, job.error);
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
      if (file.size > MAX_FILE_BYTES) throw new Problem("file_too_big", { page: i + 1 });
      const says = { [FROM_PHOTO]: "", [SUGGESTED]: PASSAGE, [OWN_TEXT]: text }[choice];
      if (choice === OWN_TEXT && !says.trim()) throw new Problem("no_text", { page: i + 1 });
      return { file, text: says };
    });
  }

  // Show the progress until learning is over or the user leaves; returns the job as last seen.
  async follow(job, isCurrent) {
    while (job.state === "learning" && isCurrent()) {
      this.showProgress(job.progress, "learning");
      await new Promise((resolve) => setTimeout(resolve, POLL_EVERY));
      if (isCurrent()) job = await api.learning(job.id);
    }
    return job;
  }

  showProgress(progress, message) {
    find("#learning-message").textContent = t(message);
    find("#learning-step progress").value = progress;
  }

  async preview(id) {
    this.showStep("#preview-step");
    const name = find("#new-name");
    name.value = "";
    name.placeholder = t("nameExample");
    name.focus();
    await drawSample(find("#sample"), (words) => api.draw(id, words));
  }

  async save() {
    // An empty box takes the suggested name that is shown in it.
    const saved = await api.save(this.job, find("#new-name").value.trim() || t("nameExample"));
    this.job = null;
    this.dialog.close();
    this.pages.forEach((page) => URL.revokeObjectURL(page.address));
    this.pages = [];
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
    find("#sample").replaceChildren();
    // Nothing is lost if this fails: the server drops the job when the next one starts.
    if (job) api.discard(job).catch((error) => console.warn("Could not discard a handwriting", error));
  }
}

export class ManageDialog {
  // getList() returns the saved handwritings; onRenamed(one) and onRemoved(one) after each change.
  constructor({ getList, onRenamed, onRemoved }) {
    Object.assign(this, { getList, onRenamed, onRemoved });
    this.dialog = find("#manage-dialog");
    setUpDialog(this.dialog, () => {});
  }

  open() {
    showProblem(this.dialog, null);
    this.showList();
    this.dialog.showModal();
  }

  showList() {
    const rows = this.getList().map((one) => this.row(one));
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
    const name = make("span", { className: "name", dir: "auto" }, one.name);
    const rename = this.button(t("rename"), () => this.askName(row, one));
    const remove = this.button(t("remove"), () => this.askRemoval(row, one), "quiet");
    rename.setAttribute("aria-label", `${t("rename")}: ${one.name}`);
    remove.setAttribute("aria-label", `${t("remove")}: ${one.name}`);
    row.replaceChildren(name, rename, remove);
  }

  // Put a row back after a question, with the keyboard where it was.
  restore(row, one) {
    this.showName(row, one);
    find("button", row).focus();
  }

  askName(row, one) {
    const input = make("input", { className: "name", value: one.name, maxLength: 40, dir: "auto" });
    input.setAttribute("aria-label", t("nameLabel"));
    const save = () => attempt(this.dialog, async () => {
      const renamed = await api.rename(one.id, input.value);
      this.onRenamed(renamed);
      this.restore(row, renamed);
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter") save();
      if (event.key === "Escape") {
        event.preventDefault(); // Escape would close the whole dialog
        this.restore(row, one);
      }
    });
    row.replaceChildren(input, this.button(t("save"), save, "primary"),
      this.button(t("cancel"), () => this.restore(row, one), "quiet"));
    input.select();
  }

  askRemoval(row, one) {
    const keep = this.button(t("keep"), () => this.restore(row, one));
    const remove = this.button(t("remove"), () => attempt(this.dialog, async () => {
      await api.remove(one.id);
      this.onRemoved(one);
      this.showList();
      find(".close", this.dialog).focus();
    }), "danger");
    row.replaceChildren(make("span", { className: "name" }, t("confirmRemove", { name: one.name })), remove, keep);
    keep.focus();
  }
}

