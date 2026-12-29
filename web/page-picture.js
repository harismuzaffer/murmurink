// "Save picture": the same page as on the screen, down to the last line of writing.
const SAVE_SCALE = 2;
const MAX_CANVAS_HEIGHT = 30000; // Firefox refuses canvases taller than 32767

export async function toPicture(paper) {
  const { writing, words } = paper;
  const area = writing.getBoundingClientRect();
  const margin = parseFloat(getComputedStyle(writing).paddingLeft);
  const height = words.at(-1).element.parentElement.getBoundingClientRect().bottom - area.top + margin;
  const scale = Math.min(SAVE_SCALE, MAX_CANVAS_HEIGHT / height);
  const page = layer(area.width, height, scale);
  const style = getComputedStyle(writing);
  drawPaper(page, paper, style, area.width, height);
  page.drawImage(drawWords(paper, style, area, height, scale), 0, 0, area.width, height);
  const { canvas } = page;
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
  if (!blob) throw new Error("The browser could not make the picture");
  return blob;
}

function drawPaper(pen, paper, style, width, height) {
  const value = (name) => style.getPropertyValue(name).trim();
  pen.fillStyle = value("--page");
  pen.fillRect(0, 0, width, height);
  if (paper.sheet.dataset.paper !== "lined") return;
  const margin = parseFloat(style.paddingLeft);
  pen.fillStyle = value("--rule");
  for (let y = paper.firstBaseline() + 1; y < height - margin / 2; y += paper.pitch()) pen.fillRect(margin, y, width - 2 * margin, 1);
}

// All words on a transparent layer, so that they can be given one colour together.
function drawWords(paper, style, area, height, scale) {
  const pen = layer(area.width, height, scale);
  pen.fillStyle = style.color;
  pen.textAlign = "right";
  for (const word of paper.words) drawOn(pen, word, area, paper);
  const colour = style.getPropertyValue("--one-ink").trim();
  if (colour) {
    pen.globalCompositeOperation = "source-in"; // only where there is ink
    pen.fillStyle = colour;
    pen.fillRect(0, 0, area.width, height);
  }
  return pen.canvas;
}

function drawOn(pen, word, area, paper) {
  const { element } = word;
  const picture = element.querySelector("img");
  if (picture) {
    const inked = picture.getBoundingClientRect();
    pen.drawImage(picture, inked.left - area.left, inked.top - area.top, inked.width, inked.height);
    return;
  }
  const { fontWeight, fontSize, fontFamily } = getComputedStyle(element);
  pen.font = `${fontWeight} ${fontSize} ${fontFamily}`;
  // As on the screen, where the place of a full stop depends on the words around it.
  pen.direction = word.boxAt(0).left > word.boxAt(word.text.length).left ? "rtl" : "ltr";
  // The box of the letters starts at the top of their font. Rounding puts the word exactly on a ruled line.
  const letters = document.createRange();
  letters.selectNodeContents(element);
  const box = letters.getBoundingClientRect();
  const [first, pitch] = [paper.firstBaseline(), paper.pitch()];
  const guess = box.top - area.top + pen.measureText(word.text).fontBoundingBoxAscent;
  pen.fillText(word.text, box.right - area.left, first + Math.round((guess - first) / pitch) * pitch);
}

// An empty canvas to draw on in page pixels.
function layer(width, height, scale) {
  const canvas = document.createElement("canvas");
  canvas.width = Math.ceil(width * scale);
  canvas.height = Math.ceil(height * scale);
  const pen = canvas.getContext("2d");
  pen.scale(scale, scale);
  return pen;
}
