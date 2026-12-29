// Khatt without a server. backend.js loads this only where there is none.
import { DEVICE_STRINGS } from "./device-strings.js";
import { DeviceKhatt } from "./engine/device/khatt.js";
import { addStrings } from "./strings.js";

const parts = "khattNative" in window ? await import("./engine/native-engine.js") : await import("./engine/browser-parts.js");

export function openDevice() {
  addStrings(DEVICE_STRINGS);
  document.documentElement.dataset.device = ""; // for style.css
  window.khattBack = goBack;
  return DeviceKhatt.create({ parts });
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
