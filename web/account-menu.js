// The menu "Account": change the password, log out, delete the account. On a computer without accounts it stays hidden.
import { account, tellOthers } from "./account.js";
import { api } from "./api.js";
import { attempt, find, setUpDialog, showProblem } from "./dialogs.js";
import { PeopleDialog } from "./people.js";
import { Problem } from "./problem.js";
import { forgetAll } from "./storage.js";
import { t } from "./strings.js";

const SHORTEST = 10; // characters of a password, as in murmurink/accounts/passwords.py

// The ways to leave: what the question says, and what is asked of the server.
const WAYS = {
  logOut: { help: "confirmLogOut", button: "logOut", act: () => api.logOut() },
  logOutEverywhere: { help: "confirmLogOutEverywhere", button: "logOutEverywhere", act: () => api.logOutEverywhere() },
  deleteAccount: { help: "deleteHelp", button: "deleteForGood", asksPassword: true, act: (password) => api.deleteAccount(password) },
};

export class AccountMenu {
  // onPasswordChanged() once it is done; onLeaving() before the page is left for good: it must not store anything any more.
  constructor({ onPasswordChanged, onLeaving }) {
    if (!account) return;
    Object.assign(this, { onPasswordChanged, onLeaving });
    this.menu = find("#account-menu");
    this.passwordDialog = find("#password-dialog");
    this.leaveDialog = find("#leave-dialog");
    find("#open-account").hidden = false;
    find("#account-name").textContent = account.name;
    document.querySelectorAll(".account-name").forEach((field) => (field.value = account.name));
    const isOwner = account.role === "owner";
    find("#is-owner").hidden = !isOwner;
    find("#open-people").hidden = !isOwner;
    if (isOwner) this.people = new PeopleDialog();
    this.listen();
  }

  listen() {
    const buttons = {
      "#open-people": () => this.people.open(),
      "#change-password": () => this.openPassword(),
      "#log-out": () => this.askToLeave("logOut"),
      "#log-out-everywhere": () => this.askToLeave("logOutEverywhere"),
      "#delete-account": () => this.askToLeave("deleteAccount"),
    };
    for (const [button, action] of Object.entries(buttons)) {
      find(button).addEventListener("click", () => {
        this.menu.hidePopover();
        find("#more").hidePopover(); // on a phone the menu lies over this one
        action();
      });
    }
    for (const dialog of [this.passwordDialog, this.leaveDialog]) setUpDialog(dialog, () => find("form", dialog).reset());
    this.onSubmit(this.passwordDialog, () => this.changePassword());
    this.onSubmit(this.leaveDialog, () => this.leave());
    find("#stay").addEventListener("click", () => this.leaveDialog.close());
  }

  // One at a time: a second press while the server still works on the first must not do it twice.
  onSubmit(dialog, action) {
    find("form", dialog).addEventListener("submit", async (event) => {
      event.preventDefault();
      if (dialog.ariaBusy === "true") return;
      dialog.ariaBusy = "true";
      await attempt(dialog, action);
      dialog.ariaBusy = "false";
    });
  }

  openPassword() {
    showProblem(this.passwordDialog, null);
    this.passwordDialog.showModal();
    find("#old-password").focus();
  }

  async changePassword() {
    const [old, password] = [find("#old-password").value, find("#new-password").value];
    if ([...password].length < SHORTEST) throw new Problem("short_password");
    await api.changePassword(old, password);
    this.passwordDialog.close();
    this.onPasswordChanged();
  }

  askToLeave(way) {
    this.way = WAYS[way];
    showProblem(this.leaveDialog, null);
    find("#leave-title").textContent = t(way);
    find("#leave-help").textContent = t(this.way.help);
    find("#leave").textContent = t(this.way.button);
    find("#leave-password").hidden = !this.way.asksPassword;
    this.leaveDialog.showModal();
    find(this.way.asksPassword ? "#delete-password" : "#stay").focus(); // Enter must not do it by accident
  }

  async leave() {
    try {
      await this.way.act(find("#delete-password").value);
    } catch (problem) {
      // The login was over already, or the account is closed but for some files: there is nothing to stay for.
      if (!["not_logged_in", "files_left"].includes(problem.code)) throw problem;
    }
    this.onLeaving();
    forgetAll();
    tellOthers();
    location.replace("/login");
  }
}
