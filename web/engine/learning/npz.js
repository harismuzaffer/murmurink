// Writes ink.npz, the file in which numpy keeps several pictures: a ZIP with one .npy file for each. They are not
// compressed: one to a few MB are not worth the memory that a compressor for each of a thousand pictures takes.
import { writeZip } from "../store/zip.js";

const encoder = new TextEncoder();

// `places` holds three numbers for each picture: its name, height and width. `ink` holds the pictures' bytes in a row.
export async function writeInk(places, ink) {
  const files = {};
  let start = 0;
  for (let i = 0; i < places.length; i += 3) {
    const [number, height, width] = places.subarray(i, i + 3);
    files[`${number}.npy`] = npy(ink.subarray(start, start + height * width), height, width);
    start += height * width;
  }
  return new Uint8Array(await writeZip(files).arrayBuffer());
}

// One picture in the form of numpy.save. The header is filled with spaces up to a multiple of 64 bytes.
function npy(pixels, height, width) {
  const header = `{'descr': '|u1', 'fortran_order': False, 'shape': (${height}, ${width}), }`;
  const size = Math.ceil((10 + header.length + 1) / 64) * 64 - 10;
  const file = new Uint8Array(10 + size + pixels.length);
  file.set([0x93, ...encoder.encode("NUMPY"), 1, 0, size % 256, size >> 8]);
  file.set(encoder.encode(`${header.padEnd(size - 1)}\n`), 10);
  file.set(pixels, 10 + size);
  return file;
}
