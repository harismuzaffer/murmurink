// Runs the pure parts of web/engine/ on cases from test_same_as_python.py: `node replay.mjs settling|harakat|readings|pacing < cases.json`
import { readFileSync } from "node:fs";
import { Pacer } from "../../web/engine/pace.js";
import { SentenceHarakat } from "../../web/engine/sentence-harakat.js";
import { Settler } from "../../web/engine/settling.js";
import { TextMessages } from "../../web/engine/text-messages.js";

const cases = JSON.parse(readFileSync(0));

// Recogniser output over time -> transcripts, and the messages made of them.
function settling(updates) {
  const settler = new Settler();
  const texts = new TextMessages();
  const answers = updates.map(([now, words, committed]) => settler.update(now, words, committed));
  answers.push(settler.finish(updates.at(-1)[1]));
  return { answers, messages: answers.map((answer, index) => texts.next(answer, index === answers.length - 1)) };
}

// Transcripts over time -> words with harakat. The stand-in marks a word with the number of words after it.
function harakat(transcripts) {
  const sentences = new SentenceHarakat((words) => words.map((word, index) => `${word}${words.length - index}`), () => 0);
  return transcripts.map(({ settled, newest }) => sentences.add(settled, newest));
}

// As settling, with the readings: updates are [now, words, committed, { words, count }].
function readings(updates) {
  const settler = new Settler();
  return updates.map((update) => settler.update(...update));
}

// [seconds of audio, seconds of work, seconds since a new word] over time -> the level after each.
function pacing(steps) {
  const pacer = new Pacer();
  return steps.map((step) => (pacer.note(...step), pacer.level));
}

const modes = { settling, harakat, readings, pacing };
console.log(JSON.stringify(cases.map(modes[process.argv[2]])));
