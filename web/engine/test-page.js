// The device test: plays a known recording to the recogniser in this browser, as if it were spoken now, and says how
// late the words appear. Or listens to the microphone and only shows the words. Nothing recorded is sent anywhere.
import { Microphone } from "../microphone.js";
import { language as shownLanguage, switchLanguage } from "../strings.js";
import { canRun } from "./abilities.js";
import { BrowserEngine } from "./browser-engine.js";
import { judge, measure, share } from "./delay.js";
import { testGpu } from "./gpu-test.js";
import { text } from "./test-strings.js";

const FOLDER = "/engine-files/";
const THREADS = Number(new URLSearchParams(location.search).get("threads")) || undefined; // ?threads=2, to compare
const CHUNK = 320; // samples: 20 ms, as the microphone sends them
const RATE = 16000;
const ROUNDS = 5; // of the longer test
const KNOWN_PROBLEMS = ["browser_too_old", "download_failed", "file_damaged", "not_installed", "not_secure",
  "mic_refused", "mic_missing", "mic_in_use", "too_slow", "hidden"];

const find = (selector) => document.querySelector(selector);
let engine = null;
let loadedFor = ""; // the choices that the engine was loaded for
let stopSpeaking = null; // while the microphone is on
let report = null; // the last result, kept to be shown in the other language

const spoken = () => find("input[name=spoken]:checked").value;
const wantsHarakat = () => spoken() === "ar" && find("#harakat").checked;
const seconds = (value) => text("seconds", { n: value.toFixed(2) });
const megabytes = (bytes) => (bytes / 1e6).toFixed(0);

class TestProblem extends Error {
  constructor(code) {
    super(code);
    this.code = code;
  }
}

// Texts

function showTexts() {
  document.documentElement.lang = shownLanguage;
  document.documentElement.dir = shownLanguage === "ar" ? "rtl" : "ltr";
  document.querySelectorAll("[data-t]").forEach((element) => { element.textContent = text(element.dataset.t); });
  find("#talk").textContent = text(stopSpeaking ? "stop" : "speak");
  if (report) showReport();
}

function say(key, values) {
  find("#state").textContent = key ? text(key, values) : "";
}

function showProblem(error) {
  console.error(error);
  const known = KNOWN_PROBLEMS.includes(error.code);
  find("#problem").textContent = known ? text(error.code) : text("failed", { reason: error.message ?? String(error) });
}

function showWords(words) {
  find("#text").lang = spoken();
  find("#text").dir = spoken() === "ar" ? "rtl" : "ltr";
  find("#text").replaceChildren(...words.flatMap((word) => {
    const element = document.createElement("span");
    element.textContent = word.text;
    if (!word.settled) element.className = "open";
    return [element, " "];
  }));
}

// The engine

async function loadEngine() {
  if (!window.isSecureContext) throw new TestProblem("not_secure");
  if (!canRun()) throw new TestProblem("browser_too_old");
  const choice = `${spoken()} ${wantsHarakat()}`;
  if (engine && loadedFor === choice) return;
  engine?.close(); // first, so that two of them are never in memory together
  engine = null;
  const manifest = await fetch(`${FOLDER}manifest.json`, { method: "HEAD" }).catch(() => null);
  if (manifest?.status === 404) throw new TestProblem("not_installed");
  say("starting");
  engine = await BrowserEngine.load({
    folder: FOLDER, language: spoken(), harakat: wantsHarakat(), threads: THREADS,
    onProgress: (done, total) => {
      find("#progress").hidden = !total || done >= total;
      find("#progress").value = total ? done / total : 0;
      if (total) say(done < total ? "downloading" : "starting", { done: megabytes(done), total: megabytes(total) });
    },
  });
  loadedFor = choice;
}

// Opens a recording. onWords(words) after each change; `ended` resolves when the last harakat are there.
function listen(onWords, onWork) {
  const socket = engine.connect({ onWork });
  let words = [];
  const opened = new Promise((resolve) => { socket.onopen = resolve; });
  const ended = new Promise((resolve, reject) => {
    socket.onclose = () => resolve();
    socket.onmessage = ({ data }) => {
      const message = JSON.parse(data);
      if (message.type === "error" || message.type === "please_stop") {
        reject(Object.assign(new Error(message.code), { code: message.code }));
        socket.close();
      } else if (message.type === "text") {
        words = [...words.slice(0, message.settled_from), ...message.words];
        onWords(words, message);
      } else if (message.type === "harakat") {
        for (const { id, text: marked } of message.words) words[id] = { ...words[id], text: marked };
        onWords(words, message);
      }
    };
  });
  const start = () => socket.send(JSON.stringify({ type: "start", language: spoken(), harakat: wantsHarakat() }));
  const stop = () => socket.send(JSON.stringify({ type: "stop" }));
  return { opened, ended, start, stop, send: (audio) => socket.send(audio) };
}

// The check with a known recording

async function loadSample(language) {
  const [sound, list] = await Promise.all(["wav", "json"].map(async (kind) => {
    const response = await fetch(new URL(`./samples/${language}.${kind}`, import.meta.url));
    if (!response.ok) throw new TestProblem("download_failed");
    return kind === "wav" ? response.arrayBuffer() : response.json();
  }));
  return { samples: new Int16Array(sound.slice(44)), words: list.words }; // 44 bytes: the header of our own files
}

async function playRound(sample) {
  const screens = [];
  const work = [];
  let began = 0;
  let last = 0;
  const now = () => (performance.now() - began) / 1000;
  const recording = listen((words, message) => {
    // Harakat are not part of the delay: letters come first, and `plain` in delay.js leaves the marks out.
    if (message.type === "text") screens.push({ time: now(), words: words.map((word) => word.text) });
    if (message.final) last = now();
    showWords(words);
  }, (step) => work.push(step));
  await recording.opened;
  recording.start();
  began = performance.now();
  await new Promise((resolve) => {
    let sent = 0;
    const timer = setInterval(() => { // all that would have been spoken by now
      const due = Math.min(sample.samples.length, Math.floor((now() * RATE) / CHUNK) * CHUNK);
      for (; sent < due; sent += CHUNK) recording.send(sample.samples.slice(sent, sent + CHUNK).buffer);
      if (now() * RATE < sample.samples.length) return;
      if (sent < sample.samples.length) recording.send(sample.samples.slice(sent).buffer);
      clearInterval(timer);
      resolve();
    }, 10);
    recording.ended.catch(() => { clearInterval(timer); resolve(); });
  });
  const stopped = now();
  say("finishing");
  const level = work.at(-1)?.level; // of pace.js: 2 is the quickest
  const readings = work.filter((step) => step.isReading).map((step) => step.ms);
  recording.stop();
  try {
    await recording.ended;
  } catch (error) {
    if (error.code !== "too_slow") throw error;
    return { gaveUp: true, readings }; // this is a result too
  }
  const { delays, right, spoken: all, missed } = measure(sample.words, screens);
  const busy = work.reduce((sum, { ms }) => sum + ms, 0) / 1000 / stopped; // share of the time in which the recogniser worked
  return { delays, right, all, missed, busy, level, finish: last - stopped, readings };
}

async function check() {
  await loadEngine();
  const sample = await loadSample(spoken());
  const rounds = [];
  let wasHidden = document.hidden;
  const notice = () => { wasHidden ||= document.hidden; };
  document.addEventListener("visibilitychange", notice);
  const light = await navigator.wakeLock?.request("screen").catch(() => null); // else the screen goes off meanwhile
  try {
    for (let round = 0; round < (find("#long").checked ? ROUNDS : 1); round++) {
      say("playing");
      rounds.push(await playRound(sample));
      if (rounds.at(-1).gaveUp) break;
    }
  } finally {
    document.removeEventListener("visibilitychange", notice);
    await light?.release();
  }
  if (wasHidden) throw new TestProblem("hidden");
  report = summary(rounds);
  showReport();
}

function summary(rounds) {
  const reading = share(rounds.flatMap((round) => round.readings), 0.5) / 1000;
  const device = {
    language: spoken(), reading, start: engine.loadTime / 1000, startSteps: engine.startSteps, memory: engine.memory, threads: engine.helpers + 1,
    program: engine.program, cores: navigator.hardwareConcurrency, isKept: engine.isKept,
  };
  if (rounds.at(-1).gaveUp) return { ...device, verdict: "slow", gaveUp: true };
  const delays = rounds.flatMap((round) => round.delays);
  const latest = rounds.at(-1);
  // A device that slows down is judged by how it is when it is warm.
  const judged = rounds.length > 1 ? latest.delays : delays;
  return {
    ...device, verdict: judge(share(judged, 0.5), share(judged, 0.95)),
    median: share(delays, 0.5), most: share(delays, 0.95), warm: rounds.length > 1 ? share(latest.delays, 0.95) : null,
    finish: Math.max(...rounds.map((round) => round.finish)),
    right: rounds.reduce((sum, round) => sum + round.right, 0), all: rounds.reduce((sum, round) => sum + round.all, 0),
    harakat: engine.longestHarakat / 1000, busy: latest.busy, missed: [...new Set(rounds.flatMap((round) => round.missed))],
    rounds: rounds.map((round) => ({ // the course over time, for the copied numbers
      reading: share(round.readings, 0.5) / 1000, median: share(round.delays, 0.5), most: share(round.delays, 0.95),
      finish: round.finish, busy: round.busy, level: round.level, right: round.right,
    })),
  };
}

function rows() {
  const delays = report.gaveUp ? [] : [
    ["median", seconds(report.median)], ["most", seconds(report.most)],
    ...(report.warm === null ? [] : [["warm", seconds(report.warm)]]),
    ["last", seconds(report.finish)], ["right", text("of", { n: report.right, all: report.all })],
    ["busy", text("percent", { n: Math.round(100 * report.busy) })],
  ];
  return [
    ...delays, ["reading", seconds(report.reading)], ...(report.harakat ? [["harakatTime", seconds(report.harakat)]] : []),
    ["start", seconds(report.start)], ["memory", text("megabytes", { n: megabytes(report.memory) })],
    ["device", `${report.threads}, ${report.program.replace("engine", "simd").replace("-threads", "")}`],
  ];
}

// The graphics chip

async function checkGpu() {
  if (!window.isSecureContext) throw new TestProblem("not_secure");
  say("gpuWorking");
  report = { gpu: await testGpu() };
  showReport();
}

function gpuRows() {
  const { chip, start, steady, paused } = report.gpu;
  return [["gpuPaused", seconds(paused)], ["gpuSteady", seconds(steady)], ["gpuStart", seconds(start)], ["gpuChip", chip]];
}

function showGpuReport() {
  const { reason, isSoftware } = report.gpu;
  delete find("#result").dataset.verdict; // the numbers must be compared first
  find("#verdict").textContent = text(reason ? "gpuNone" : "gpuDone");
  find("#meaning").textContent = reason ? "" : text(isSoftware ? "gpuSoftware" : "gpuMeaning");
  showRows(reason ? [] : gpuRows());
}

function showReport() {
  find("#result").hidden = false;
  if (report.gpu) {
    showGpuReport();
    return;
  }
  find("#result").dataset.verdict = report.verdict;
  find("#verdict").textContent = text(report.verdict);
  find("#meaning").textContent = text(report.gaveUp ? "gave_up" : `${report.verdict}_meaning`) + (report.isKept ? "" : ` ${text("notKept")}`);
  showRows(rows());
}

function showRows(rows) {
  find("#numbers").replaceChildren(...rows.map(([key, value]) => {
    const row = document.createElement("tr");
    const name = document.createElement("th");
    const number = document.createElement("td");
    name.scope = "row";
    name.textContent = text(key);
    number.textContent = value;
    number.dir = "auto";
    row.append(name, number);
    return row;
  }));
}

async function copyReport() {
  await navigator.clipboard.writeText(JSON.stringify({ ...report, browser: navigator.userAgent }, null, 1));
  find("#copy").textContent = text("copied");
}

// Speaking

async function speak() {
  await loadEngine();
  const recording = listen(showWords);
  await recording.opened;
  recording.start();
  let microphone;
  const isOver = new Promise((resolve) => { stopSpeaking = resolve; });
  try {
    microphone = await Microphone.open((audio) => recording.send(audio), stopSpeaking);
    say("listening");
    find("#talk").disabled = false;
    find("#talk").textContent = text("stop");
    await Promise.race([isOver, recording.ended]);
    say("finishing");
    find("#talk").disabled = true;
    await microphone.stop();
    recording.stop();
    await recording.ended;
  } finally {
    await microphone?.close();
    recording.stop();
    stopSpeaking = null;
  }
}

// One thing at a time.
async function run(action) {
  const controls = document.querySelectorAll("main button:not(#copy), main input");
  controls.forEach((control) => { control.disabled = true; });
  report = null;
  find("#result").hidden = true;
  find("#problem").textContent = "";
  showWords([]);
  try {
    await action();
  } catch (error) {
    showProblem(error);
  } finally {
    say("");
    find("#progress").hidden = true;
    controls.forEach((control) => { control.disabled = false; });
    showTexts();
    showChoices();
  }
}

function showChoices() {
  find("#harakat-choice").hidden = spoken() !== "ar"; // harakat are for Arabic only
}

find("#language").onclick = () => { switchLanguage(); showTexts(); };
find("#check").onclick = () => run(check);
find("#talk").onclick = () => (stopSpeaking ? stopSpeaking() : run(speak));
find("#gpu").onclick = () => run(checkGpu);
find("#copy").onclick = () => copyReport().catch(showProblem);
document.querySelectorAll("input[name=spoken]").forEach((input) => { input.onchange = showChoices; });
showTexts();
showChoices();
