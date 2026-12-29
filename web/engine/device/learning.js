// Learning a handwriting on the device, asked for in the same way as on the server (khatt/server/learning.py): start a job,
// ask how far it is, look at the preview, save it or drop it. There is one job at a time.
import { keepSafe } from "../store/saved.js";
import { Problem } from "../../problem.js";

let jobs = 0;

export class Learning {
  // `learn` is learnHandwriting() of the engine in use, `save` keeps a new handwriting and gives it back.
  constructor({ learn, inker, save }) {
    Object.assign(this, { learn, inker, save });
    this.job = null;
  }

  // `pages` is a list of { file, text }. The photos are only here until learning ends.
  start(pages) {
    this.discard();
    const job = { id: `preview-${++jobs}`, state: "learning", progress: 0, error: null, pages: pages.length, stop: new AbortController() };
    this.job = job;
    this.run(job, pages);
    return describe(job);
  }

  async run(job, pages) {
    const { signal } = job.stop;
    try {
      const { profile, ink } = await this.learn(pages, { signal, onProgress: (share) => (job.progress = share) });
      signal.throwIfAborted();
      await this.inker.open(job.id, { profile, ink }); // from here on its words can be drawn
      Object.assign(job, { learned: { profile, ink }, state: "ready" });
    } catch (error) {
      if (signal.aborted) return; // nobody asks about it any more
      if (!(error instanceof Problem)) console.error("Learning a handwriting failed", error);
      const { code, message, page } = error instanceof Problem ? error : new Problem("learning_failed");
      Object.assign(job, { error: { code, message, page }, state: "failed" });
    }
  }

  // The job with this id, as the page sees it.
  find(id) {
    return describe(this.current(id));
  }

  current(id) {
    if (this.job?.id !== id) throw new Problem("preview_gone");
    return this.job;
  }

  // Stop learning, or drop the preview.
  discard(id = this.job?.id) {
    if (!this.job || this.job.id !== id) return;
    this.job.stop.abort();
    this.inker.forget(this.job.id);
    this.job = null;
  }

  async keep(id, name) {
    const job = this.current(id);
    if (job.state !== "ready") throw new Problem("not_ready");
    job.state = "saving"; // a second click must not save twice
    let saved;
    try {
      saved = await this.save({ name, pages: job.pages, ...job.learned });
    } catch (error) {
      job.state = "ready";
      throw error;
    }
    this.discard(id);
    keepSafe(); // may ask the user, so nothing waits for it
    return saved;
  }
}

const describe = ({ id, state, progress, error }) => ({ id, state, progress, error });
