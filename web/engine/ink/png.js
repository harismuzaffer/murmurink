// Writes a word as a PNG. Not with a canvas, because browsers that protect against tracking change its pixels a little.
import { crc32OfBytes, round } from "../like-python.js";

const SIGNATURE = [137, 80, 78, 71, 13, 10, 26, 10];
const PALETTE = 3;
const letters = new TextEncoder();

// One grey level, and the ink as transparency: a palette with 256 steps, so each pixel takes one byte.
export async function toPng({ data, width, height }, darkness) {
  const rows = new Uint8Array((width + 1) * height); // each row begins with 0: "not filtered"
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) rows[y * (width + 1) + x + 1] = round(Math.fround(data[y * width + x] * 255));
  }
  const header = new Uint8Array(13);
  const view = new DataView(header.buffer);
  view.setUint32(0, width);
  view.setUint32(4, height);
  header.set([8, PALETTE], 8);
  const packed = new Blob([rows]).stream().pipeThrough(new CompressionStream("deflate"));
  return new Blob([
    Uint8Array.from(SIGNATURE),
    ...chunk("IHDR", header),
    ...chunk("PLTE", new Uint8Array(256 * 3).fill(round(darkness))),
    ...chunk("tRNS", Uint8Array.from({ length: 256 }, (_, alpha) => alpha)),
    ...chunk("IDAT", new Uint8Array(await new Response(packed).arrayBuffer())),
    ...chunk("IEND", new Uint8Array()),
  ], { type: "image/png" });
}

function chunk(name, content) {
  const named = new Uint8Array(4 + content.length);
  named.set(letters.encode(name));
  named.set(content, 4);
  return [bigEndian(content.length), named, bigEndian(crc32OfBytes(named))];
}

function bigEndian(number) {
  const bytes = new Uint8Array(4);
  new DataView(bytes.buffer).setUint32(0, number);
  return bytes;
}
