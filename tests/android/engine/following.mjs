// Runs HoldingSettler on cases from test_native_engine.py: `node following.mjs < cases.json`. Each case is a list of steps:
// ["update", now, words, committed, hold] or ["readAgain", start], and at last ["finish", words].
import { readFileSync } from "node:fs";
import { HoldingSettler } from "../../../web/engine/native-following.js";

const answers = JSON.parse(readFileSync(0)).map((steps) => {
  const settler = new HoldingSettler();
  return steps.flatMap(([kind, ...given]) => {
    if (kind === "readAgain") {
      settler.readAgain(...given);
      return [];
    }
    if (kind === "finish") return [settler.finish(...given)];
    const [now, words, committed, hold] = given;
    settler.hold = hold ?? Infinity;
    return [settler.update(now, words, committed)];
  });
});
console.log(JSON.stringify(answers));
