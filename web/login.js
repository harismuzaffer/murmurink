// Logging in, accepting an invitation and setting a new password. Which one it is stands behind # in the
// address: #invite=TOKEN or #reset=TOKEN. Browsers do not send that part to the server or to other sites.
import { language, switchLanguage } from "./strings.js";
import { explain, text } from "./login-strings.js";

const find = (selector) => document.querySelector(selector);
const form = find("#entry");
const name = find("#name");
const password = find("#password");

let token = ""; // of the link; only here, so it is gone when the page is closed
let step = "login"; // or "invite" or "reset"
let accountName = ""; // whose password is being reset
let loggedInAs = "";
let shown = null; // the problem on the page: {code}, kept so that it can be shown in the other language
let isSending = false;

async function call(path, body) {
  const options = body && {
    method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" },
  };
  let response;
  try {
    response = await fetch(path, options);
  } catch (error) {
    console.warn("The server cannot be reached", error);
    throw { code: "server_down" };
  }
  const content = await response.json().catch(() => ({ code: "other" })); // a proxy may answer with a page
  if (!response.ok) throw content;
  return content;
}

// Reads the address, and shows the form that belongs to it.
async function open() {
  const [, kind, secret] = location.hash.match(/^#(invite|reset)(?:=(.+))?$/) ?? [];
  // Out of the address bar and the tab's history at once. What stays tells a reload what to say.
  if (secret) history.replaceState(null, "", `#${kind}`);
  token = secret ?? "";
  shown = null;
  try {
    const { account } = await call("/api/account");
    // Coming from another site, the browser holds the login back at first (SameSite=Strict), so "/" led here.
    if (account && !kind) return location.replace("/");
    loggedInAs = account?.name ?? "";
    step = "login";
    if (secret) {
      const link = await call("/api/link", { token });
      step = link.kind;
      accountName = link.name;
    } else if (kind) {
      shown = { code: "openAgain" };
    }
  } catch (problem) {
    if (problem.code === "bad_link") step = "login";
    shown = problem;
  }
  show();
  focusFirst();
}

// Everything on the page, in the language of the moment.
function show() {
  document.documentElement.lang = language;
  document.documentElement.dir = language === "ar" ? "rtl" : "ltr";
  document.querySelectorAll("[data-t]").forEach((element) => (element.textContent = text(element.dataset.t)));
  const isNew = step !== "login";
  find("#heading").textContent = text(`${step}_heading`);
  document.title = `${text(`${step}_heading`)} · ${text("title")}`;
  const other = isNew && loggedInAs ? ` ${text("otherAccount", { name: loggedInAs })}` : "";
  find("#intro").textContent = text(`${step}_intro`, { name: accountName }) + other;
  find("#send").textContent = text(`${step}_send`);
  find("label[for=password]").textContent = text(step === "reset" ? "newPassword" : "password");

  // A hidden name still tells a password manager whose new password this is.
  find("#name-field").hidden = step === "reset";
  if (step === "reset") name.value = accountName;
  find("#name-help").hidden = step !== "invite";
  find("#password-help").hidden = !isNew;
  password.autocomplete = isNew ? "new-password" : "current-password";
  find("#forgotten").hidden = isNew;
  find("#to-login").hidden = !isNew;
  showPassword(password.type === "text");
  showProblem(shown);
  find("#working").textContent = isSending ? text("working") : "";
  form.hidden = false;
}

// Shows the text of the password or dots.
function showPassword(visible) {
  password.type = visible ? "text" : "password";
  find("#show").textContent = text(visible ? "hide" : "show");
  find("#show").setAttribute("aria-label", text(visible ? "hideLabel" : "showLabel"));
}

const FIELDS = { no_name: name, bad_name: name, name_taken: name, no_password: password, short_password: password,
                 long_password: password, weak_password: password, wrong_login: password };

function showProblem(problem) {
  shown = problem;
  const words = !problem ? "" : problem.code === "openAgain" ? text("openAgain") : explain(problem);
  if (find("#problem").textContent !== words) find("#problem").textContent = words;
  for (const field of [name, password]) {
    const isWrong = FIELDS[problem?.code] === field;
    field.setAttribute("aria-invalid", isWrong);
    const help = find(`#${field.id}-help`);
    field.setAttribute("aria-describedby", [isWrong && "problem", !help.hidden && help.id].filter(Boolean).join(" "));
  }
}

// To the first empty field, or to the heading if there is something to read before that.
function focusFirst() {
  if (step !== "login") find("#heading").focus();
  else (name.value ? password : name).focus();
}

function whatIsMissing() {
  if (step !== "reset" && !name.value.trim()) return { code: "no_name" };
  if (!password.value) return { code: "no_password" };
  if (step !== "login" && [...password.value].length < 10) return { code: "short_password" };
  return null;
}

async function send() {
  const given = { name: name.value, password: password.value };
  if (step === "login") await call("/api/login", given);
  if (step === "invite") await call("/api/invitation", { token, ...given });
  if (step === "reset") await call("/api/reset", { token, password: given.password });
  token = "";
  // Without the cookie "/" would lead back here without a word.
  const { account } = await call("/api/account");
  if (!account) {
    step = "login";
    throw { code: "no_cookie" };
  }
  location.replace("/");
}

form.addEventListener("submit", async (event) => {
  event.preventDefault(); // the page's own rules forbid sending forms; fetch does it
  if (isSending) return;
  showProblem(null);
  const missing = whatIsMissing();
  if (missing) {
    showProblem(missing);
    FIELDS[missing.code].focus();
    return;
  }
  showPassword(false); // browsers may remember what stands in an open text field
  setSending(true);
  try {
    await send();
  } catch (problem) {
    if (problem instanceof Error) console.error(problem); // a mistake in this file
    setSending(false);
    if (problem.code === "bad_link") step = "login";
    shown = problem;
    show();
    FIELDS[problem.code]?.focus();
    if (problem.code === "wrong_login") password.select();
  }
});

function setSending(value) {
  isSending = value;
  find("#send").setAttribute("aria-disabled", value); // not disabled: the focus would be lost
  find("#working").textContent = value ? text("working") : "";
}

find("#show").addEventListener("click", () => {
  showPassword(password.type === "password");
  password.focus();
});

find("#language").addEventListener("click", () => {
  switchLanguage();
  show();
});

find("#to-login").addEventListener("click", () => {
  if (loggedInAs) return location.replace("/");
  history.replaceState(null, "", location.pathname);
  step = "login";
  password.value = "";
  shown = null;
  show();
  focusFirst();
});

window.addEventListener("hashchange", open); // a link that is pasted into this very tab
open();
