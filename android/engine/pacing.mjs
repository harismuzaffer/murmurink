// Writes how the engine shares its time, for phone-speed.sh: `node pacing.mjs browser|native > FILE`.
import { NATIVE } from "../../web/engine/native-pace.js";
import { AFTER_NEWS, CALM, LEVELS, MOST_BUSY, WINDOW } from "../../web/engine/pace.js";

const browser = { levels: LEVELS, mostBusy: MOST_BUSY, window: WINDOW, calm: CALM };
const { levels, mostBusy, window, calm } = process.argv[2] === "native" ? NATIVE : browser;
console.log(JSON.stringify({ levels, mostBusy, window, calm, afterNews: AFTER_NEWS }));
