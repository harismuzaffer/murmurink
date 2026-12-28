// The programs and models of the browser's own recogniser: downloaded once, checked, and kept by the browser.
//
// browser/build.py cuts them into parts of 4 MB and lists the parts with their checksums in manifest.json. Each part is
// kept as soon as it is there, so a broken download goes on where it stopped. The name of a part holds its checksum:
// a new version has new names, and the old parts are removed once the new ones are complete.

const KEPT = "khatt-engine";
const MANIFEST = "manifest.json";
const TRIES = 3; // per part: phones lose their connection now and then
const PAUSE = 1000; // ms before the next try

// `code` says what went wrong: "download_failed", "file_damaged" or "browser_too_old".
export class FileProblem extends Error {
  constructor(code, options) {
    super(code, options);
    this.code = code;
  }
}

export class EngineFiles {
  // `folder` is the address of the files, with a slash at the end.
  constructor(folder) {
    this.folder = folder;
    this.isKept = true; // false when the browser refuses to keep files: everything works, but is loaded again next time
  }

  static async open(folder) {
    if (typeof DecompressionStream === "undefined") throw new FileProblem("browser_too_old");
    const files = new EngineFiles(folder);
    try {
      files.cache = await caches.open(KEPT);
    } catch { // private windows of some browsers
      files.cache = null;
      files.isKept = false;
    }
    files.manifest = await files.readManifest();
    return files;
  }

  // The newest list; without a connection the one that belongs to the kept files.
  async readManifest() {
    const address = this.folder + MANIFEST;
    let response;
    try {
      response = await fetch(address, { cache: "no-cache" });
      if (!response.ok) throw new Error(`status ${response.status}`);
    } catch (error) {
      const kept = await this.cache?.match(address);
      if (!kept) throw new FileProblem("download_failed", { cause: error });
      return kept.json();
    }
    const manifest = await response.json();
    this.isNew = true;
    return manifest;
  }

  has(name) {
    return name in this.manifest;
  }

  // Bytes still to download for these files.
  async missing(names) {
    let bytes = 0;
    for (const part of this.parts(names)) {
      if (!(await this.kept(part))) bytes += part.packed;
    }
    return bytes;
  }

  // The files as Blobs, by name. A Blob may stay on the disk, so a large model does not fill the memory.
  // onProgress(done, total) counts downloaded bytes.
  async load(names, onProgress = () => {}) {
    const total = await this.missing(names);
    let done = 0;
    onProgress(done, total);
    const files = {};
    for (const name of names) {
      const parts = [];
      for (const part of this.manifest[name]) {
        let blob = await this.kept(part);
        if (!blob) {
          blob = await this.download(part, (bytes) => onProgress(done + bytes, total));
          done += part.packed;
        }
        parts.push(blob);
      }
      files[name] = new Blob(parts);
    }
    await this.tidy();
    return files;
  }

  parts(names) {
    return names.flatMap((name) => this.manifest[name]);
  }

  async kept(part) {
    const response = await this.cache?.match(this.folder + part.file);
    const blob = await response?.blob();
    return blob?.size === part.size ? blob : null;
  }

  async download(part, onBytes) {
    for (let attempt = 1; ; attempt++) {
      try {
        const bytes = await this.fetchPart(part, onBytes);
        return await this.keep(part, bytes);
      } catch (error) {
        if (attempt === TRIES) throw error instanceof FileProblem ? error : new FileProblem("download_failed", { cause: error });
        await new Promise((resolve) => setTimeout(resolve, PAUSE));
      }
    }
  }

  async fetchPart(part, onBytes) {
    const response = await fetch(this.folder + part.file, { cache: "no-store" }); // it is kept unpacked, once is enough
    if (!response.ok) throw new Error(`status ${response.status}`);
    let received = 0;
    const counter = new TransformStream({
      transform(chunk, controller) {
        received += chunk.length;
        onBytes(received);
        controller.enqueue(chunk);
      },
    });
    const unpacked = response.body.pipeThrough(counter).pipeThrough(new DecompressionStream("gzip"));
    const bytes = await new Response(unpacked).arrayBuffer();
    const checksum = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
    const hex = Array.from(checksum, (byte) => byte.toString(16).padStart(2, "0")).join("");
    if (hex !== part.sha256) throw new FileProblem("file_damaged");
    return bytes;
  }

  async keep(part, bytes) {
    if (this.isKept) {
      try {
        await this.cache.put(this.folder + part.file, new Response(bytes));
        return (await this.kept(part)) ?? new Blob([bytes]);
      } catch (error) { // the disk is full, or the browser grants no more room: go on without keeping
        console.warn("The browser does not keep the engine files", error);
        this.isKept = false;
      }
    }
    return new Blob([bytes]);
  }

  // Remember the list, for a start without a connection, and remove the parts of older versions.
  async tidy() {
    if (!this.isNew || !this.isKept) return;
    await this.cache.put(this.folder + MANIFEST, new Response(JSON.stringify(this.manifest)));
    const names = new Set(this.parts(Object.keys(this.manifest)).map((part) => part.file)).add(MANIFEST);
    for (const request of await this.cache.keys()) {
      if (!names.has(new URL(request.url).pathname.split("/").at(-1))) await this.cache.delete(request);
    }
  }
}

// Remove everything that was kept, for a user who needs the room.
export function removeFiles() {
  return caches.delete(KEPT);
}
