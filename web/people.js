// The owner's list: invitations, new password links, and who has an account. It shows names and dates, and nothing
// of what is in the accounts.
import { account } from "./account.js";
import { api } from "./api.js";
import { attempt, find, make, setUpDialog } from "./dialogs.js";
import { localDate, t } from "./strings.js";

export class PeopleDialog {
  constructor() {
    this.dialog = find("#people-dialog");
    this.note = find("#invite-note");
    // The secret part of a link must not stay on the page.
    setUpDialog(this.dialog, () => find("#new-link").replaceChildren());
    find("#invite").addEventListener("submit", (event) => {
      event.preventDefault();
      attempt(this.dialog, () => this.invite());
    });
  }

  async open() {
    this.note.value = "";
    find("#open-links").replaceChildren();
    find("#people").replaceChildren();
    this.dialog.showModal();
    this.note.focus();
    await attempt(this.dialog, () => this.showAll());
  }

  async showAll() {
    const { accounts, links } = await api.people();
    find("#people").replaceChildren(...accounts.map((one) => this.row((row) => this.showPerson(row, one))));
    const list = make("ul", {}, ...links.map((link) => this.row((row) => this.showLink(row, link))));
    find("#open-links").replaceChildren(...(links.length ? [make("h3", {}, t("openLinks")), list] : []));
  }

  row(fill) {
    const row = make("li");
    fill(row);
    return row;
  }

  button(text, action, { className = "", about = "" } = {}) {
    const button = make("button", { type: "button", className }, text);
    if (about) button.setAttribute("aria-label", `${text}: ${about}`);
    button.addEventListener("click", () => attempt(this.dialog, action));
    return button;
  }

  async invite() {
    const note = this.note.value.trim();
    const link = await api.invite(note);
    this.note.value = "";
    this.showNewLink(link, note ? t("linkFor", { name: note }) : t("linkForSomebody"));
    await this.showAll();
  }

  showNewLink(link, title) {
    const address = make("input", { readOnly: true, value: location.origin + link.address, dir: "ltr" });
    address.setAttribute("aria-label", title);
    address.addEventListener("focus", () => address.select());
    const copy = this.button(t("copyLink"), async () => {
      try {
        await navigator.clipboard.writeText(address.value);
        copy.textContent = t("linkCopied");
      } catch (error) {
        console.warn("The browser did not allow copying", error);
        address.focus(); // selected, so that it can be copied by hand
      }
    }, { className: "primary" });
    find("#new-link").replaceChildren(make("strong", {}, title),
      make("div", { className: "in-row" }, address, copy),
      make("p", { className: "help" }, t("linkHelp", { date: localDate(link.expires) })));
    copy.focus();
  }

  showLink(row, link) {
    const what = link.kind === "reset" ? t("resetFor", { name: link.name }) : link.note || t("invitation");
    const withdraw = this.button(t("withdraw"), async () => {
      await api.withdraw(link.id);
      find("#new-link").replaceChildren(); // it may be this one
      await this.showAll();
      this.note.focus();
    }, { className: "quiet", about: what });
    row.append(make("span", { className: "name" }, make("bdi", {}, what),
      make("small", {}, t("until", { date: localDate(link.expires) }))), withdraw);
  }

  showPerson(row, one) {
    const isMe = one.id === account.id;
    const facts = [isMe && t("you"), one.role === "owner" && t("owner"), one.blocked && t("blockedNow"),
      t("since", { date: localDate(one.created) })].filter(Boolean).join(t("comma"));
    row.replaceChildren(make("span", { className: "name" }, make("bdi", {}, one.name), make("small", {}, facts)));
    if (isMe) return;
    const about = one.name;
    const ask = (question, act, className) => () => this.askPassword(row, one, { question, act, className });
    if (one.role !== "owner" && !one.blocked) {
      row.append(this.button(t("resetLink"), ask("askReset", async (password) => {
        const link = await api.resetLink(one.id, password);
        this.showNewLink(link, t("linkFor", { name: one.name }));
      }, "primary"), { about }));
    }
    if (one.blocked) {
      row.append(this.button(t("unblock"), async () => {
        await api.unblock(one.id);
        await this.showAll();
      }, { about }));
    } else {
      row.append(this.button(t("block"), ask("askBlock", (password) => api.block(one.id, password), "danger"), { about }));
    }
    row.append(this.button(t("removePerson"), ask("askRemovePerson", (password) => api.removePerson(one.id, password), "danger"),
      { className: "quiet", about }));
  }

  // These steps need the owner's own password: a computer that was left open must not be enough.
  askPassword(row, one, { question, act, className }) {
    const password = make("input", { type: "password", autocomplete: "current-password", dir: "ltr" });
    password.setAttribute("aria-label", t("yourPassword"));
    password.placeholder = t("yourPassword");
    const goOn = make("button", { className }, t("goOn"));
    const cancel = this.button(t("cancel"), () => {
      this.showPerson(row, one);
      find("button", row).focus();
    }, { className: "quiet" });
    const form = make("form", { method: "post", noValidate: true }, make("p", {}, t(question, { name: one.name })),
      make("div", { className: "in-row" }, password, goOn, cancel));
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (goOn.disabled) return;
      goOn.disabled = true;
      attempt(this.dialog, async () => {
        try {
          await act(password.value);
          await this.showAll();
        } finally {
          goOn.disabled = false;
          password.select();
        }
      });
    });
    row.replaceChildren(form);
    password.focus();
  }
}
