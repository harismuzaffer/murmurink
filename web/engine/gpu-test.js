// Would the graphics chip make a reading faster on this device? Times the multiplications of one reading (6.8 s of sound,
// made-up weights) on it. Only a measurement: the recogniser does not use the chip. The findings are in docs/research/speed.md.
import { check, GpuProducts, openGpu } from "./gpu.js";
import { share } from "./delay.js";

const TIMES = 12;
const PAUSE = 150; // ms: speech has pauses, and a chip that rests is slower at first
const WRONG = 0.01; // of the largest value

const wait = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

// Returns { chip, way, start, steady, paused } with times in seconds, or { reason } if there is no chip to use.
export async function testGpu() {
  const { device, reason, isSoftware, chip, hasF16, hasInt8 } = await openGpu();
  if (!device) return { reason };
  try {
    const sizes = await (await fetch(new URL("./gpu-sizes.json", import.meta.url))).json();
    const input = Float32Array.from({ length: Math.max(...sizes.map(([rows, , inputs]) => rows * inputs)) }, () => Math.random() - 0.5);
    const results = [];
    for (const way of hasF16 ? ["int8", "f16"] : ["int8"]) { // which one a chip likes better cannot be known before
      results.push({ chip, isSoftware, way, ...await measure(device, sizes, input, way, hasInt8) });
    }
    return results.reduce((best, one) => (one.paused < best.paused ? one : best));
  } finally {
    device.destroy();
  }
}

async function measure(device, sizes, input, way, hasInt8) {
  const began = performance.now();
  const products = new GpuProducts(device, sizes, way, hasInt8);
  try {
    await products.ready;
    await products.run(input);
    const start = (performance.now() - began) / 1000;
    for (const place of [0, 2, sizes.length - 1]) {
      const wrong = check(input, sizes[place], place, await products.run(input, place, place + 1), way);
      if (!(wrong <= WRONG)) throw new Error(`the graphics chip calculates wrongly (${way}, ${wrong})`);
    }
    const middle = async (pause) => {
      const times = [];
      for (let i = 0; i < TIMES; i++) {
        await wait(pause);
        const from = performance.now();
        await products.run(input);
        times.push((performance.now() - from) / 1000);
      }
      return share(times, 0.5);
    };
    return { start, steady: await middle(0), paused: await middle(PAUSE) };
  } finally {
    products.free();
  }
}
