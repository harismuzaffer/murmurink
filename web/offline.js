// Keeps the page in the browser with service-worker.js, and goes over to a new version when the page is opened: later a
// dictation or a text could be lost.
const WORKER = "/service-worker.js";
const PATIENCE = 3000; // ms; a page that opens late is worse than one that is a version behind

export async function keepPage() {
  const { serviceWorker } = navigator;
  if (!serviceWorker) return; // some private windows: the page works, but only with a connection
  try {
    const known = await serviceWorker.getRegistration();
    if (known?.waiting && (await takesOver(known.waiting))) {
      location.reload();
      await new Promise(() => {}); // nothing may start on the old page any more
    }
  } catch (error) {
    console.warn("The new version could not take over yet", error);
  }
  lookForNewVersion(serviceWorker);
}

// Behind a password of the web server the browser refuses this file after a restart, without a word, and the page would stay
// at its old version for ever. Only a request of the page itself makes the browser ask for the password, so that comes first.
async function lookForNewVersion(serviceWorker) {
  try {
    if (serviceWorker.controller) await fetch(WORKER, { cache: "no-store" });
    await serviceWorker.register(WORKER, { updateViaCache: "none" });
  } catch (error) {
    console.warn("There is no connection, or the page cannot be kept for a start without one", error);
  }
}

function takesOver(worker) {
  return new Promise((resolve) => {
    setTimeout(() => resolve(false), PATIENCE);
    navigator.serviceWorker.addEventListener("controllerchange", () => resolve(true), { once: true });
    const { port1, port2 } = new MessageChannel();
    port1.onmessage = ({ data: willTakeOver }) => willTakeOver || resolve(false);
    worker.postMessage("take over", [port2]);
  });
}
