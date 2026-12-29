// Plays a recording to the engine as if it were spoken now, but without waiting: time is counted, not spent.
// `slower` makes the computer look that many times slower, for the engine's own pacing too.
// `options` are those of Recording. The result has the form of experiments/speech/app_trace.py, so that app_replay.py can measure it.
import { Recording, SAMPLE_RATE } from "../../web/engine/recording.js";

const CHUNK = 320; // 20 ms, as the microphone sends it

// Keeps all words, because the result lists them.
class WholeRecording extends Recording {
  forgetSettled() {}
}

export function play(engine, language, samples, slower = 1, clock = () => performance.now() / 1000, options = {}) {
  const recording = new WholeRecording(engine, language, { clock: () => slower * clock(), ...options });
  const rows = [];
  const walls = [];
  const screens = [];
  let [now, done, busy, before] = [0, 0, 0, ""];
  while (done < samples.length) {
    const heard = Math.floor((now * SAMPLE_RATE + 1e-6) / CHUNK) * CHUNK;
    const ready = now * SAMPLE_RATE >= samples.length ? samples.length : Math.min(samples.length, heard);
    if (ready <= done) {
      now = Math.min(done + CHUNK, samples.length) / SAMPLE_RATE;
      continue;
    }
    const began = clock();
    const transcript = recording.feed(samples.subarray(done, ready));
    const spent = slower * (clock() - began);
    now += spent;
    busy += spent;
    done = ready;
    walls.push([now, done / SAMPLE_RATE]);
    if (transcript) screens.push([now, transcript.settled.length, [...transcript.settled, ...transcript.newest]]);
    const words = [...recording.committed, ...recording.live].map((word) => [word.text, word.start, word.end]);
    const state = JSON.stringify([words, recording.committed.length]);
    if (state !== before) rows.push([now, done / SAMPLE_RATE, recording.committed.length, words]);
    before = state;
  }
  const { readings } = recording.session;
  const began = clock();
  const final = recording.finish();
  const finish = slower * (clock() - began);
  return {
    rows, walls, screens, readings, level: recording.pacer?.level, seconds: samples.length / SAMPLE_RATE, finish_ms: 1000 * finish, busy, settled: final.settled,
    final_words: recording.committed.map((word) => [word.text, word.start, word.end]),
  };
}
