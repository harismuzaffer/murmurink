// Reads and writes small ZIP files: the form of ink.npz and of a backup file. A file may come from anywhere, so nothing
// in it is believed: sizes are checked before and while unpacking, and every part against its checksum.
import { crc32OfBytes } from "../like-python.js";

const [LOCAL, CENTRAL, END] = [0x04034b50, 0x02014b50, 0x06054b50];
const LONGEST_COMMENT = 65535;
const STORED = 0;
const DEFLATED = 8;
const UTF8_NAMES = 0x800;
const VERSION = 20; // of ZIP that a reader needs: 2.0
const DAY_ONE = 0x21; // 1 January 1980. The real time would be one more thing to give away.

const decoder = new TextDecoder("utf-8", { fatal: true });

// The files of a ZIP as a Map from name to bytes. Throws an Error if there are more than `most` files, if they are
// larger than `largest` bytes together or one is larger than `largestPart`, or if anything is damaged.
export async function readZip(bytes, { most, largest, largestPart = largest }) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const end = findEnd(view);
  const count = view.getUint16(end + 10, true);
  if (count > most) throw new Error(`the file holds ${count} parts`);
  const files = new Map();
  let place = view.getUint32(end + 16, true);
  let room = largest;
  for (let i = 0; i < count; i++) {
    if (view.getUint32(place, true) !== CENTRAL) throw new Error("the list of parts is damaged");
    const entry = {
      flags: view.getUint16(place + 8, true), method: view.getUint16(place + 10, true),
      checksum: view.getUint32(place + 16, true), packed: view.getUint32(place + 20, true),
      size: view.getUint32(place + 24, true), start: view.getUint32(place + 42, true),
    };
    const [name, extra, comment] = [28, 30, 32].map((offset) => view.getUint16(place + offset, true));
    entry.name = decoder.decode(part(bytes, place + 46, name));
    if (entry.flags & 1) throw new Error("the file is encrypted");
    if (files.has(entry.name)) throw new Error("two parts have the same name");
    room -= entry.size;
    if (room < 0 || entry.size > largestPart) throw new Error("the file is too large");
    files.set(entry.name, await unpack(bytes, view, entry));
    place += 46 + name + extra + comment;
  }
  return files;
}

function findEnd(view) {
  const first = Math.max(0, view.byteLength - 22 - LONGEST_COMMENT);
  for (let place = view.byteLength - 22; place >= first; place--) {
    if (view.getUint32(place, true) === END) return place;
  }
  throw new Error("this is not a ZIP file, or it is cut off");
}

function part(bytes, start, size) {
  if (start + size > bytes.length) throw new Error("the file is cut off");
  return bytes.subarray(start, start + size);
}

async function unpack(bytes, view, { method, checksum, packed, size, start }) {
  if (view.getUint32(start, true) !== LOCAL) throw new Error("a part is damaged");
  const content = part(bytes, start + 30 + view.getUint16(start + 26, true) + view.getUint16(start + 28, true), packed);
  let result;
  if (method === STORED && packed === size) result = content.slice();
  else if (method === DEFLATED) result = await inflate(content, size);
  else throw new Error("a part is packed in an unknown way");
  if (crc32OfBytes(result) !== checksum) throw new Error("a part is damaged");
  return result;
}

// Stops as soon as there is more than promised, so that a small file cannot fill the memory.
async function inflate(packed, size) {
  const result = new Uint8Array(size);
  const reader = new Blob([packed]).stream().pipeThrough(new DecompressionStream("deflate-raw")).getReader();
  let done = 0;
  for (let chunk = await reader.read(); !chunk.done; chunk = await reader.read()) {
    if (done + chunk.value.length > size) {
      reader.cancel().catch(() => {}); // the error below says what is wrong
      throw new Error("a part is larger than it says");
    }
    result.set(chunk.value, done);
    done += chunk.value.length;
  }
  if (done !== size) throw new Error("a part is smaller than it says");
  return result;
}

// A ZIP with these files, not compressed: { name: bytes }. The ink is compressed already.
export function writeZip(files) {
  const encoder = new TextEncoder();
  const [parts, list] = [[], []];
  let place = 0;
  for (const [name, content] of Object.entries(files)) {
    const written = encoder.encode(name);
    const common = [
      [2, VERSION], [2, UTF8_NAMES], [2, STORED], [2, 0], [2, DAY_ONE], [4, crc32OfBytes(content)],
      [4, content.length], [4, content.length], [2, written.length], [2, 0],
    ];
    list.push(numbers([[4, CENTRAL], [2, VERSION], ...common, [2, 0], [2, 0], [2, 0], [4, 0], [4, place]]), written);
    parts.push(numbers([[4, LOCAL], ...common]), written, content);
    place += 30 + written.length + content.length;
  }
  const count = Object.keys(files).length;
  const size = list.reduce((sum, { length }) => sum + length, 0);
  const end = numbers([[4, END], [2, 0], [2, 0], [2, count], [2, count], [4, size], [4, place], [2, 0]]);
  return new Blob([...parts, ...list, end], { type: "application/zip" });
}

// Numbers of 2 or 4 bytes, the smallest byte first.
function numbers(fields) {
  const bytes = new Uint8Array(fields.reduce((sum, [size]) => sum + size, 0));
  const view = new DataView(bytes.buffer);
  let place = 0;
  for (const [size, value] of fields) {
    if (size === 2) view.setUint16(place, value, true);
    else view.setUint32(place, value, true);
    place += size;
  }
  return bytes;
}
