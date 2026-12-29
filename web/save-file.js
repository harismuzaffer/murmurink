// Gives the user a file: a normal download, or in the Android app its "save as", because downloads do not work there.
import { Problem } from "./problem.js";

// Resolves to false if the user changed their mind; a browser does not tell.
export async function saveFile(file, name) {
  if ("khattApp" in window) return askApp(file, name);
  const address = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = address;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(address), 60000); // the download needs it for a moment
  return true;
}

async function askApp(file, name) {
  const data = await toBase64(file);
  const type = await new Promise((resolve) => {
    window.khattApp.onmessage = (event) => resolve(JSON.parse(event.data).type);
    window.khattApp.postMessage(JSON.stringify({ type: "save", name, data }));
  });
  if (type === "saved") return true;
  if (type === "cancelled") return false;
  throw new Problem("save_failed");
}

function toBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.slice(reader.result.indexOf(",") + 1));
    reader.onerror = () => reject(new Problem("save_failed", { cause: reader.error }));
    reader.readAsDataURL(file);
  });
}

// The name of the file for a handwriting, without anything that a file system does not take.
export function backupName(name) {
  return `${name.replace(/[\\/:*?"<>|.\s]+/g, " ").trim() || "murmurink"}.murmurink`;
}
