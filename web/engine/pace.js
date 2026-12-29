// How the recogniser shares its time, in seconds; `Pace` in browser/browser.patch explains each value.
//
// The stream reads each sound once and is cheap, but it writes a word only about 0.8 s after its end. So between its steps
// a "peek" asks what it would write if silence followed. Reading the last seconds again finds the best words, but costs
// several times as much, so it only happens now and then and in pauses. docs/tickets/D1.md has the measurements.
export const PACE = {
  chunk: 0.32, // audio that the stream reads in one step
  peek: 0.16,
  peekStep: 0.64, // what the stream has not read yet, and silence up to this length
  refresh: 1.5, // between two readings of the last seconds while somebody speaks
  rest: 2, // after a reading, as a multiple of its time: slow and warm devices read less often by themselves
  context: 2, // of finished words, before those that are read again
  cap: 5, // of words that are read again
  turn: 5, // read in a pause, to tell whether the speaker has finished
};
