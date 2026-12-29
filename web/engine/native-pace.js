// The pace of the native engine on a phone. A phone that computes without a break gets hot, and then each reading takes
// almost three times as long. So here the recogniser works at most half of the time. If readings get slower, it reads again
// more rarely, and guesses unfinished words half as often. The stream itself goes on as before. docs/tickets/A1.md has the measurements.
import { COMMON, LEVELS } from "./pace.js";

const [WHOLE, NEWEST, OFTEN] = LEVELS;
export const NATIVE = {
  // From the least work to the most. `work` was measured at the speeds of a cool and of a warm phone: the same for both.
  levels: [
    { ...COMMON, refresh: 2.5, rest: 3, short: 0, peek: 0.32, work: 1 },
    { ...WHOLE, peek: 0.32, work: 1.13 },
    { ...COMMON, refresh: 0.6, rest: 1.5, short: 1.5, whole: 3, peek: 0.32, work: 1.45 },
    { ...COMMON, refresh: 0.6, rest: 1.5, short: 1.5, whole: 3, work: 1.71 },
    { ...NEWEST, work: 2 },
    { ...OFTEN, work: 2.48 },
  ],
  mostBusy: 0.5,
  window: 4, // more levels than in the browser, so each is decided sooner
  calm: 2, // the work of 4 s of speech varies by about a fifth, so one calm window alone says little
};
