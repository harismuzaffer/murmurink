// Line breaks that the user has made behind words which may still change.
//
// Such a break is kept by its number: the count of dictated words before it. The recogniser may then write
// those words differently, join two of them or split one, and the numbers have to move along.

// What it costs to take some old words for some new ones; less is more likely.
const CHANGED_COMPLETELY = 0.7; // cheaper than a lost word: another word in the same place is a correction
const GROWN = 0.2; // the end of a word that was only half spoken
const JOINED_OR_SPLIT = 0.3;
const LOST = 0.8;
const NEW_BETWEEN = 0.8; // new words at the end cost nothing: they were spoken after all others

// For each count of old words (0 to all) how many of the new words are the same part of the speech.
export function matchingCounts(oldTexts, newTexts) {
  const [old, now] = [oldTexts, newTexts].map((texts) => texts.map(lettersOf));
  // best[i][j]: the cheapest way to take the first i old words for the first j new ones, and its last step.
  const best = old.concat("").map(() => now.concat("").map(() => ({ cost: Infinity })));
  best[0][0] = { cost: 0 };
  const steps = (i, j) => [
    [1, 1, () => changeCost(old[i - 1], now[j - 1])],
    [2, 1, () => JOINED_OR_SPLIT + difference(old[i - 2] + old[i - 1], now[j - 1])],
    [1, 2, () => JOINED_OR_SPLIT + difference(old[i - 1], now[j - 2] + now[j - 1])],
    [1, 0, () => LOST],
    [0, 1, () => NEW_BETWEEN],
  ];
  for (let i = 0; i <= old.length; i++) {
    for (let j = 0; j <= now.length; j++) {
      for (const [olds, news, price] of steps(i, j)) {
        if (olds > i || news > j) continue;
        const cost = best[i - olds][j - news].cost + price();
        if (cost < best[i][j].cost) best[i][j] = { cost, olds, news };
      }
    }
  }
  let i = old.length;
  let j = best[i].reduce((one, { cost }, other) => (cost < best[i][one].cost ? other : one), 0);
  const counts = Array(old.length + 1).fill(0);
  counts[i] = j;
  while (i > 0 || j > 0) {
    const { olds, news } = best[i][j];
    // A break between two old words that became one goes behind it: the word had begun before the break.
    if (olds === 2) counts[i - 1] = j;
    i -= olds;
    j -= news;
    if (olds) counts[i] = j;
  }
  return counts;
}

export const lettersOf = (text) => text.replace(/[^\p{L}\p{N}]/gu, "");

function changeCost(old, now) {
  if (now === old) return 0;
  if (old && now.startsWith(old)) return GROWN;
  return Math.min(CHANGED_COMPLETELY, difference(old, now));
}

// The share of letters that differ: 0 for the same, 1 for nothing in common.
export function difference(one, other) {
  let row = Array.from({ length: other.length + 1 }, (_, j) => j);
  for (let i = 1; i <= one.length; i++) {
    const next = [i];
    for (let j = 1; j <= other.length; j++) {
      next[j] = Math.min(row[j] + 1, next[j - 1] + 1, row[j - 1] + (one[i - 1] === other[j - 1] ? 0 : 1));
    }
    row = next;
  }
  return row.at(-1) / Math.max(1, one.length, other.length);
}
