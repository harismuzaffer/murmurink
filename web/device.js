// Murmurink without a server. backend.js loads this only where there is none.
import { DEVICE_STRINGS } from "./device-strings.js";
import { DeviceMurmurink } from "./engine/device/murmurink.js";
import { addStrings } from "./strings.js";

const isApp = "khattNative" in window;
const parts = isApp ? await import("./engine/native-engine.js") : await import("./engine/browser-parts.js");
const strings = isApp ? DEVICE_STRINGS : (await import("./browser-strings.js")).BROWSER_STRINGS;

export function openDevice() {
  addStrings(strings);
  document.documentElement.dataset.device = ""; // for style.css
  window.khattBack = goBack;
  return DeviceMurmurink.create({ parts });
}

// Called by the app for Android's back button. Closes what lies on top, and tells whether there was anything.
function goBack() {
  const menus = [...document.querySelectorAll(":popover-open")];
  const menu = menus.find(({ id }) => id !== "more") ?? menus[0]; // the others open from "More", and lie over it
  if (menu) {
    menu.hidePopover();
    return true;
  }
  const dialog = document.querySelector("dialog[open]");
  dialog?.close();
  return Boolean(dialog);
}
