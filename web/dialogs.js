// What all dialogs share: elements, the Close button and the place for problems.
import { Problem } from "./problem.js";
import { explain } from "./strings.js";

export const find = (selector, root = document) => root.querySelector(selector);

// Shorthand for a new element: make("button", {type: "button"}, "Text")
export function make(tag, properties = {}, ...children) {
  const element = Object.assign(document.createElement(tag), properties);
  element.append(...children);
  return element;
}

export function setUpDialog(dialog, onClose) {
  find(".close", dialog).addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", onClose);
}

export function showProblem(dialog, problem) {
  const place = find(".problem", dialog);
  place.textContent = problem ? explain(problem) : "";
  if (problem) place.scrollIntoView({ block: "nearest" });
}

// Problems are shown; anything else is a bug and goes to the console as well.
export async function attempt(dialog, action) {
  showProblem(dialog, null);
  try {
    await action();
  } catch (error) {
    if (!(error instanceof Problem)) console.error(error);
    showProblem(dialog, error);
  }
}
