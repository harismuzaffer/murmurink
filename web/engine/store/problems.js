// Problems of keeping things on the device, besides those of the server. The page translates them by code, as those in
// murmurink/server/problems.py; `message` is the English text.
import { Problem } from "../../problem.js";

const MESSAGES = {
  storage_full: "There is no more room for Murmurink in this browser. Free some space on the device, or delete a handwriting, and try again.",
  storage_refused: "This browser does not let Murmurink keep anything. Leave the private window, or allow this site to store data.",
  storage_failed: "The browser could not store or read this. Try again, and restart the browser if it goes on.",
  storage_old: "Murmurink was updated in another tab. Reload this page.",
  bad_backup: "This file is not a handwriting saved by Murmurink, or it is damaged. Choose another file.",
  backup_too_big: "This file is too big to be a handwriting saved by Murmurink. Choose another file.",
};

export const problem = (code, cause) => new Problem(code, { message: MESSAGES[code], cause });

const CODES = {
  QuotaExceededError: "storage_full",
  SecurityError: "storage_refused",
  InvalidStateError: "storage_refused", // private windows of some browsers
  VersionError: "storage_old",
};

// What an error of the browser's database means to the user.
export function storageProblem(error) {
  if (error instanceof Problem) return error;
  return problem(CODES[error?.name] ?? "storage_failed", error);
}
