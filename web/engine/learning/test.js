// The learning test for phones: learns the included page, or photos of the person, and shows the time, the memory where the
// browser tells it, and some words in the learned hand. Nothing is uploaded or saved.
import { Inker } from "../ink/inker.js";
import { learnHandwriting } from "./learn.js";

const FOLDER = "/learning-files/";
const SAMPLE = "/static/engine/learning/samples/page.jpg";
const WORDS = "خرج الأطفال إلى الحديقة بعد انتهاء المطر".split(" ");
const UNFINISHED = "khatt-learning-test"; // a phone that runs out of memory closes the page without any error
const HAND = "test";
const MEMORY_WAIT = 20_000; // ms; the browser answers when it likes

const EXPLAINED = {
  heic_picture: "This is a HEIC photo, which browsers cannot open. Choose JPEG: on an iPhone, Settings, Camera, Formats, Most Compatible.",
  not_a_picture: "This file is not a picture that can be read. Use JPG, PNG or WebP.",
  damaged_picture: "This picture is damaged.",
  picture_too_large: "This picture is too large.",
  picture_too_small: "This picture is too small.",
  blank_page: "There is no writing on this page.",
  unreadable_page: "This page could not be read. Use a sharp, evenly lit photo.",
  too_many_pages: "Choose at most 5 photos.",
  download_failed: "The download broke off. Try again: it goes on where it stopped.",
  browser_too_old: "This browser is too old.",
  reader_missing: "The files for learning are not on the server.",
};

const find = (selector) => document.querySelector(selector);
const say = (text) => { find("#state").textContent = text; };
let control = null; // while something is learned
let report = null; // the last result, for the copy button

async function run(files) {
  control = new AbortController();
  showBusy(true);
  const start = performance.now();
  const steps = []; // [share, seconds]
  let learningFrom = start;
  let wasHidden = document.hidden;
  const notice = () => { wasHidden ||= document.hidden; };
  document.addEventListener("visibilitychange", notice);
  const light = await navigator.wakeLock?.request("screen").catch(() => null);
  const memory = watchMemory();
  report = { pages: files.length, bytes: files.map((file) => file.size), cores: navigator.hardwareConcurrency, isIsolated: self.crossOriginIsolated };
  remember(0);
  try {
    const learned = await learnHandwriting(files.map((file) => ({ file })), {
      folder: FOLDER, signal: control.signal,
      onDownload(done, total) {
        if (done < total) say(`Downloading: ${megabytes(done)} of ${megabytes(total)} MB`);
        learningFrom = performance.now();
      },
      onProgress(share) {
        say("Learning…");
        find("#progress").value = share;
        steps.push([Number(share.toFixed(3)), Number(secondsSince(start).toFixed(1))]);
        remember(share);
      },
    });
    Object.assign(report, {
      seconds: secondsSince(learningFrom), secondsWithDownload: secondsSince(start), threads: learned.helpers + 1,
      programMemory: learned.memory, handBytes: learned.profile.length + learned.ink.length,
    });
    await showWords(learned);
    say("Waiting for the browser to tell its memory…");
    report.browserMemory = await memory.most();
    showNumbers();
  } catch (error) {
    if (control.signal.aborted) {
      report = null;
      say("Stopped.");
      return;
    }
    Object.assign(report, { problem: error.code ?? "unknown", message: error.message, page: error.page });
    showProblem(error);
  } finally {
    memory.stop();
    remember(null);
    document.removeEventListener("visibilitychange", notice);
    await light?.release();
    if (report) Object.assign(report, { wasHidden, steps });
    showBusy(false);
  }
}

// Asks again and again for the memory of the page and its workers. Only Chrome and its relatives answer.
function watchMemory() {
  let most = null;
  let isOver = false;
  const ask = async () => {
    const { bytes } = await performance.measureUserAgentSpecificMemory();
    most = Math.max(most ?? 0, bytes);
  };
  const canAsk = self.crossOriginIsolated && "measureUserAgentSpecificMemory" in performance;
  const asking = (async () => {
    while (canAsk && !isOver) await ask();
  })().catch((error) => console.warn("The browser does not tell its memory", error));
  return {
    // The highest answer, or null.
    async most() {
      isOver = true;
      await Promise.race([asking, new Promise((resolve) => setTimeout(resolve, MEMORY_WAIT))]);
      return most;
    },
    stop() { isOver = true; },
  };
}

async function showWords({ profile, ink }) {
  const inker = new Inker("khatt-learning-test");
  try {
    const start = performance.now();
    await inker.open(HAND, { profile, ink });
    const line = find("#words");
    line.replaceChildren();
    for (const [i, word] of WORDS.entries()) {
      const drawn = await inker.draw(HAND, word, i);
      if (drawn) line.append(picture(drawn, word));
    }
    report.drawingSeconds = secondsSince(start);
  } finally {
    inker.close();
  }
}

function picture({ src, height, baseline, line_height: lineHeight }, word) {
  const image = new Image();
  const scale = 44 / lineHeight; // px on the screen
  image.src = src;
  image.alt = word;
  image.style.height = `${height * scale}px`;
  image.style.marginBottom = `${-(height - baseline) * scale}px`; // so that all words stand on one line
  return image;
}

function showNumbers() {
  const rows = {
    "Time to learn": `${report.seconds.toFixed(0)} s`,
    "Threads": `${report.threads} of ${report.cores ?? "?"} cores`,
    "Memory of the learning program": `${megabytes(report.programMemory)} MB`,
    "Most memory of the page, by the browser": report.browserMemory ? `${megabytes(report.browserMemory)} MB` : "not told",
    "Size of the learned handwriting": `${megabytes(report.handBytes)} MB`,
    "Writing these words": `${report.drawingSeconds.toFixed(1)} s`,
  };
  find("#numbers").replaceChildren(...Object.entries(rows).map(([name, value]) => {
    const row = document.createElement("tr");
    const [head, cell] = [document.createElement("th"), document.createElement("td")];
    [head.textContent, cell.textContent] = [name, value];
    row.append(head, cell);
    return row;
  }));
  find("#result").hidden = false;
  say("");
}

function showProblem(error) {
  if (!error.code) console.error(error);
  const page = error.page ? `Photo ${error.page}: ` : "";
  find("#problem").textContent = page + (EXPLAINED[error.code] ?? `Learning failed: ${error.message}`);
  say("");
}

function showBusy(isBusy) {
  for (const id of ["#sample", "#choose"]) find(id).disabled = isBusy;
  find("#stop").hidden = find("#progress").hidden = !isBusy;
  find("#copy").hidden = isBusy || !report;
  if (!isBusy) return;
  find("#result").hidden = true;
  find("#problem").textContent = "";
  find("#progress").value = 0;
  say("Getting ready…");
}

// How far a run has come, until it ends. null: no run.
function remember(share) {
  try {
    if (share === null) localStorage.removeItem(UNFINISHED);
    else localStorage.setItem(UNFINISHED, JSON.stringify({ share, pages: report.pages }));
  } catch (error) { // some browsers refuse storage; the test works without
    console.warn(error);
  }
}

function tellUnfinished() {
  let left;
  try {
    left = JSON.parse(localStorage.getItem(UNFINISHED));
  } catch {
    return;
  }
  if (!left) return;
  report = { wasClosed: true, ...left };
  find("#problem").textContent = `The last test ended at ${Math.round(100 * left.share)}% without a result. If you did not close or reload ` +
    "the page yourself, the browser did, most likely because the memory was full. That is a result too: please copy it.";
  find("#copy").hidden = false;
  remember(null);
}

const secondsSince = (start) => (performance.now() - start) / 1000;
const megabytes = (bytes) => (bytes / 1e6).toFixed(bytes < 1e7 ? 1 : 0);

find("#sample").onclick = async () => {
  try {
    const response = await fetch(SAMPLE);
    if (!response.ok) throw new Error(`status ${response.status}`);
    await run([await response.blob()]);
  } catch (error) {
    showProblem(error);
  }
};
find("#choose").onclick = () => find("#files").click();
find("#files").onchange = async ({ target }) => {
  const files = [...target.files];
  target.value = "";
  if (files.length) await run(files);
};
find("#stop").onclick = () => control.abort(new Error("stopped"));
find("#copy").onclick = async () => {
  await navigator.clipboard.writeText(JSON.stringify({ ...report, browser: navigator.userAgent }, null, 1));
  find("#copy").textContent = "Copied";
};
tellUnfinished();
