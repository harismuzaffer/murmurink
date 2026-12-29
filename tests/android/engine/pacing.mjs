// The levels that the native pacing chooses: `node pacing.mjs SHARE...` hears a minute of speech for each share of the time
// that work takes at the richest level. Prints the level after each, the work there, and how often the level changed in the
// last 20 seconds.
import { NATIVE } from "../../../web/engine/native-pace.js";
import { Pacer } from "../../../web/engine/pace.js";

const pacer = new Pacer(NATIVE);
const most = NATIVE.levels.at(-1).work;
const after = process.argv.slice(2).map((share) => {
  const busy = () => (share * pacer.pace.work) / most;
  let changes = 0;
  for (let i = 0; i < 600; i++) if (pacer.note(0.1, 0.1 * busy(), 0) && i >= 400) changes++;
  return [pacer.level, busy(), changes];
});
console.log(JSON.stringify(after));
