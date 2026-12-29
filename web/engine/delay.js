// How long after it was spoken each word of a known recording was on the screen.
// The same measure as in experiments/speech/app_replay.py.

const DROPPED = /[\u0610-\u061a\u064b-\u065f\u0670\u0640]|[^\p{L}\p{N}]/gu; // harakat and punctuation
const LETTERS = { "أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه" }; // spelling variants that count as right
const FAST = { median: 0.3, most: 0.5 }; // seconds: the goals of the project
const BORDERLINE = { median: 0.6, most: 1.0 };

export const plain = (word) => word.normalize("NFKC").toLowerCase().replace(DROPPED, "").replace(/[أإآىة]/g, (c) => LETTERS[c]);

// Pairs of places [i, j] of the longest common order of words of both lists.
export function matches(a, b) {
  const longest = Array.from({ length: a.length + 1 }, () => new Uint16Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      longest[i][j] = a[i] === b[j] ? longest[i + 1][j + 1] + 1 : Math.max(longest[i + 1][j], longest[i][j + 1]);
    }
  }
  const pairs = [];
  for (let i = 0, j = 0; i < a.length && j < b.length;) {
    if (a[i] === b[j]) pairs.push([i++, j++]);
    else if (longest[i + 1][j] >= longest[i][j + 1]) i++;
    else j++;
  }
  return pairs;
}

// `spoken`: [[word, end in seconds or null]]. `screens`: [{ time, words }], everything shown after each change.
// Returns the delay of each word that was recognised, how many of the spoken words that is, and the others.
export function measure(spoken, screens) {
  const final = (screens.at(-1)?.words ?? []).map(plain);
  const firstSeen = new Map(); // place in the final text -> time
  for (const { time, words } of screens) {
    for (const [place] of matches(final, words.map(plain))) {
      if (!firstSeen.has(place)) firstSeen.set(place, time);
    }
  }
  const right = matches(final, spoken.map(([word]) => plain(word)));
  const delays = right.filter(([, j]) => spoken[j][1] !== null).map(([i, j]) => firstSeen.get(i) - spoken[j][1]);
  const found = new Set(right.map(([, j]) => j));
  const missed = spoken.filter((_, j) => !found.has(j)).map(([word]) => word);
  return { delays, right: right.length, spoken: spoken.length, missed };
}

export function share(values, part) {
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.round(part * (sorted.length - 1))];
}

// "fast", "borderline" or "slow".
export function judge(median, most) {
  const isWithin = (limit) => median <= limit.median && most <= limit.most;
  if (isWithin(FAST)) return "fast";
  return isWithin(BORDERLINE) ? "borderline" : "slow";
}
