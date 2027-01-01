// Opens photos of pages: the checks of murmurink/server/uploads.py, and the grey picture in strips.
import { Problem } from "../../problem.js";

const MOST_BYTES = 25 * 1024 * 1024;
const MOST_PIXELS = 60_000_000;
const SMALLEST_LONG_SIDE = 800;
const STRIP = 128; // rows that are unpacked at once
const SEARCHED = 1024 * 1024; // bytes read at once when looking for the end of a picture

const text = (bytes, from, to) => String.fromCharCode(...bytes.subarray(from, to));
const read = async (blob, from, size) => new Uint8Array(await blob.slice(from, from + size).arrayBuffer());

// Problems that the server does not have. The page may translate them by their code.
const HEIC = "This is a HEIC picture, which this browser cannot open. In the iPhone's settings choose Camera, Formats, Most Compatible, or send the picture to yourself as a JPG.";

// Checks everything that can be known without unpacking the picture. `page` counts from 1.
export async function checkPicture(blob, page) {
  if (blob.size > MOST_BYTES) throw new Problem("file_too_big", { page });
  if (blob.size === 0) throw new Problem("empty_file", { page });
  const size = await sizeOf(blob, page);
  if (size.width * size.height > MOST_PIXELS) throw new Problem("picture_too_large", { page });
  if (Math.max(size.width, size.height) < SMALLEST_LONG_SIDE) throw new Problem("picture_too_small", { page });
  // Browsers show the first part of a broken picture and fill the rest with grey, which must not be learned.
  if (!size.isWhole) throw new Problem("damaged_picture", { page });
}

async function sizeOf(blob, page) {
  const start = await read(blob, 0, 40);
  if (start[0] === 0xff && start[1] === 0xd8) return sizeOfJpeg(blob, page);
  if (text(start, 1, 4) === "PNG") return sizeOfPng(blob, start);
  if (text(start, 0, 4) === "RIFF" && text(start, 8, 12) === "WEBP") return sizeOfWebp(blob, start, page);
  // The iPhone's own form. Safari could open it, but then the same photo would work on one device only.
  const isHeic = text(start, 4, 8) === "ftyp" && /hei|hev|mif1|msf1/.test(text(start, 8, 40));
  if (isHeic) throw new Problem("heic_picture", { page, message: HEIC });
  throw new Problem("not_a_picture", { page });
}

// A JPEG is a row of parts, each with its length. The size stands in the part before the first row of pixels.
async function sizeOfJpeg(blob, page) {
  let size = null;
  for (let place = 2; place < blob.size;) {
    const part = await read(blob, place, 9);
    if (part.length < 4 || part[0] !== 0xff) break;
    const kind = part[1];
    if (kind === 0xff) { // filling
      place += 1;
      continue;
    }
    const isSize = kind >= 0xc0 && kind <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(kind);
    if (isSize && part.length === 9) size = { height: part[5] * 256 + part[6], width: part[7] * 256 + part[8] };
    place += 2 + part[2] * 256 + part[3];
    // Pixels follow. In them, the two bytes of the end mark can only be the real end.
    if (kind === 0xda) return withEnd(size, await finds(blob, place, 0xff, 0xd9), page);
  }
  return withEnd(size, false, page);
}

function withEnd(size, isWhole, page) {
  if (!size) throw new Problem("damaged_picture", { page });
  return { ...size, isWhole };
}

async function finds(blob, start, first, second) {
  for (let place = start; place < blob.size; place += SEARCHED - 1) { // one byte twice, for a pair on the border
    const bytes = await read(blob, place, SEARCHED);
    for (let i = bytes.indexOf(first); i >= 0; i = bytes.indexOf(first, i + 1)) {
      if (bytes[i + 1] === second) return true;
    }
  }
  return false;
}

async function sizeOfPng(blob, start) {
  const view = new DataView(start.buffer);
  const end = await read(blob, Math.max(0, blob.size - 65536), 65536); // programs may add something after the end
  let isWhole = false;
  for (let i = end.indexOf(0x49); i >= 0 && !isWhole; i = end.indexOf(0x49, i + 1)) isWhole = text(end, i, i + 4) === "IEND";
  return { width: view.getUint32(16), height: view.getUint32(20), isWhole };
}

function sizeOfWebp(blob, start, page) {
  const view = new DataView(start.buffer);
  const isWhole = view.getUint32(4, true) + 8 <= blob.size;
  const kind = text(start, 12, 16);
  if (kind === "VP8X") {
    const side = (place) => 1 + start[place] + 256 * start[place + 1] + 65536 * start[place + 2];
    return { width: side(24), height: side(27), isWhole };
  }
  if (kind === "VP8 ") return { width: view.getUint16(26, true) & 0x3fff, height: view.getUint16(28, true) & 0x3fff, isWhole };
  if (kind === "VP8L") {
    const bits = view.getUint32(21, true);
    return { width: 1 + (bits & 0x3fff), height: 1 + ((bits >>> 14) & 0x3fff), isWhole };
  }
  throw new Problem("not_a_picture", { page });
}

// Unpacks a picture the right way up. begin(height, width) is called once, then add(grey) with whole rows from the top.
export async function unpackPicture(blob, page, { begin, add }) {
  let picture;
  try {
    picture = await createImageBitmap(blob, { imageOrientation: "from-image", colorSpaceConversion: "none" });
  } catch (error) {
    throw new Problem("damaged_picture", { page, cause: error });
  }
  try {
    const { width, height } = picture;
    begin(height, width);
    // A small canvas, because one of the whole picture would take as much memory as the picture again.
    const canvas = new OffscreenCanvas(width, STRIP);
    const context = canvas.getContext("2d", { willReadFrequently: true, alpha: false });
    const grey = new Uint8Array(width * STRIP);
    for (let top = 0; top < height; top += STRIP) {
      const rows = Math.min(STRIP, height - top);
      context.fillStyle = "white"; // paper under a transparent picture
      context.fillRect(0, 0, width, rows);
      context.drawImage(picture, 0, top, width, rows, 0, 0, width, rows);
      const { data } = context.getImageData(0, 0, width, rows);
      for (let i = 0; i < width * rows; i++) {
        grey[i] = (data[4 * i] * 19595 + data[4 * i + 1] * 38470 + data[4 * i + 2] * 7471 + 0x8000) >> 16; // as Pillow does
      }
      add(grey.subarray(0, width * rows));
    }
    canvas.width = canvas.height = 1; // gives the memory back at once
  } finally {
    picture.close();
  }
}
