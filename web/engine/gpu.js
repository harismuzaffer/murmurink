// The int4 products of one reading on the graphics chip (WebGPU), for the measurement only. The arithmetic is that of the engine: every row of
// inputs becomes 8-bit numbers in groups of 64 with a scale each; weights have 4 bits and a scale per output and group.
const GROUP = 64;

const common = (int8) => `${int8 ? "requires packed_4x8_integer_dot_product;" : ""}
struct Size { rows: u32, outs: u32, words: u32, groups: u32 } // words: inputs / 16
@group(0) @binding(0) var<uniform> size: Size;`;

// Rows of floats to int8 (16 per vec4<u32>), then per row and group: scale, and 8 x the sum (weights are stored from 0 to 15).
const QUANTIZE = (int8) => `${common(int8)}
@group(0) @binding(1) var<storage, read> x: array<vec4<f32>>;
@group(0) @binding(2) var<storage, read_write> q: array<vec4<u32>>;
@group(0) @binding(3) var<storage, read_write> s: array<vec2<f32>>;
@compute @workgroup_size(4, 16) fn main(@builtin(global_invocation_id) id: vec3<u32>) {
  let row = id.y; let group = id.x;
  if (row >= size.rows || group >= size.groups) { return; }
  let first = (row * size.groups + group) * 16u;
  var most = vec4<f32>(0.0);
  for (var i = 0u; i < 16u; i++) { most = max(most, abs(x[first + i])); }
  let top = max(max(most.x, most.y), max(most.z, most.w));
  let scale = max(top, 1e-9) / 127.0;
  var sum = vec4<f32>(0.0);
  for (var w = 0u; w < 4u; w++) {
    var packed = vec4<u32>(0u);
    for (var i = 0u; i < 4u; i++) {
      let v = round(x[first + w * 4u + i] / scale);
      sum += v;
      packed[i] = pack4x8snorm(v / 127.0);
    }
    q[(row * size.groups + group) * 4u + w] = packed;
  }
  s[row * size.groups + group] = vec2<f32>(scale, 8.0 * (sum.x + sum.y + sum.z + sum.w));
}`;

// Four rows by four outputs per call. A weight word holds 8 inputs: low halves the first four, high halves the next four.
// Written out line by line, because loops over small arrays are slow on some chips.
const four = (line, between = "\n") => [0, 1, 2, 3].map(line).join(between);

// Way "int8": 8-bit inputs and the chip's instruction for sums of products, as on the processor.
const MULTIPLY = (int8) => `${common(int8)}
@group(0) @binding(1) var<storage, read> q: array<vec4<u32>>;
@group(0) @binding(2) var<storage, read> s: array<vec2<f32>>;
@group(0) @binding(3) var<storage, read> weights: array<vec4<u32>>;
@group(0) @binding(4) var<storage, read> scales: array<vec4<f32>>;
@group(0) @binding(5) var<storage, read_write> out: array<vec4<f32>>;
${int8 ? "fn dot4(a: u32, b: u32) -> i32 { return dot4I8Packed(a, b); }"
    : `fn bytes(a: u32) -> vec4<i32> { return (vec4<i32>(bitcast<i32>(a)) << vec4<u32>(24u, 16u, 8u, 0u)) >> vec4<u32>(24u); }
fn dot4(a: u32, b: u32) -> i32 { return dot(bytes(a), bytes(b)); }`}
fn part(a: vec4<u32>, low: vec2<u32>, high: vec2<u32>) -> i32 {
  return dot4(a.x, low.x) + dot4(a.y, high.x) + dot4(a.z, low.y) + dot4(a.w, high.y);
}
@compute @workgroup_size(8, 8) fn main(@builtin(global_invocation_id) id: vec3<u32>) {
  let row = id.y * 4u; let block = id.x;
  if (row >= size.rows || block * 4u >= size.outs) { return; }
  let last = size.rows - 1u;
  ${four((r) => `let row${r} = min(row + ${r}u, last); var total${r} = vec4<f32>(0.0);`)}
  let line = size.groups * 2u;
  for (var g = 0u; g < size.groups; g++) {
    ${four((r) => `var sums${r} = vec4<i32>(0);`)}
    for (var pair = 0u; pair < 2u; pair++) { // 32 inputs each
      let at = g * 4u + pair * 2u;
      ${four((r) => `let a${r} = q[row${r} * size.words + at]; let b${r} = q[row${r} * size.words + at + 1u];`)}
      let start = block * 4u * line + g * 2u + pair;
      ${four((c) => `{
        let w = weights[start + ${c}u * line];
        let low = w & vec4<u32>(0x0f0f0f0fu); let high = (w >> vec4<u32>(4u)) & vec4<u32>(0x0f0f0f0fu);
        ${four((r) => `sums${r}.${"xyzw"[c]} += part(a${r}, low.xy, high.xy) + part(b${r}, low.zw, high.zw);`)}
      }`)}
    }
    let scale = scales[block * size.groups + g];
    ${four((r) => `{ let one = s[row${r} * size.groups + g]; total${r} += (vec4<f32>(sums${r}) - one.y) * one.x * scale; }`)}
  }
  ${four((r) => `if (row + ${r}u < size.rows) { out[(row + ${r}u) * (size.outs / 4u) + block] = total${r}; }`)}
}`;

// Way "f16": the inputs stay fractions, with 16 bits while they are multiplied. More exact than the engine, no first step.
const MULTIPLY_F16 = `enable f16;
${common(false)}
@group(0) @binding(1) var<storage, read> x: array<vec4<f32>>;
@group(0) @binding(3) var<storage, read> weights: array<vec4<u32>>;
@group(0) @binding(4) var<storage, read> scales: array<vec4<f32>>;
@group(0) @binding(5) var<storage, read_write> out: array<vec4<f32>>;
fn numbers(w: u32) -> vec4<f16> { return vec4<f16>(unpack4xU8(w & 0x0f0f0f0fu)) - 8.0h; }
@compute @workgroup_size(8, 8) fn main(@builtin(global_invocation_id) id: vec3<u32>) {
  let row = id.y * 4u; let block = id.x;
  if (row >= size.rows || block * 4u >= size.outs) { return; }
  let last = size.rows - 1u; let width = size.words * 4u;
  ${four((r) => `let row${r} = min(row + ${r}u, last) * width; var total${r} = vec4<f32>(0.0);`)}
  let line = size.groups * 2u;
  for (var g = 0u; g < size.groups; g++) {
    ${four((r) => `var sums${r} = vec4<f16>(0.0h);`)}
    for (var part = 0u; part < 8u; part++) { // 8 inputs each
      let at = g * 16u + part * 2u;
      ${four((r) => `let a${r} = vec4<f16>(x[row${r} + at]); let b${r} = vec4<f16>(x[row${r} + at + 1u]);`)}
      let start = block * 4u * line + g * 2u + part / 4u;
      ${four((c) => `{
        let w = weights[start + ${c}u * line][part % 4u];
        let low = numbers(w); let high = numbers(w >> 4u);
        ${four((r) => `sums${r}.${"xyzw"[c]} += dot(a${r}, low) + dot(b${r}, high);`)}
      }`)}
    }
    let scale = scales[block * size.groups + g];
    ${four((r) => `total${r} += vec4<f32>(sums${r}) * scale;`)}
  }
  ${four((r) => `if (row + ${r}u < size.rows) { out[(row + ${r}u) * (size.outs / 4u) + block] = total${r}; }`)}
}`;

export async function openGpu() {
  if (!navigator.gpu) return { reason: "this browser has no WebGPU" };
  const adapter = await navigator.gpu.requestAdapter({ powerPreference: "low-power" });
  if (!adapter) return { reason: "WebGPU is there, but offers no graphics chip" };
  const { maxStorageBufferBindingSize, maxBufferSize } = adapter.limits;
  const requiredFeatures = adapter.features.has("shader-f16") ? ["shader-f16"] : [];
  const device = await adapter.requestDevice({ requiredFeatures, requiredLimits: { maxStorageBufferBindingSize, maxBufferSize } });
  const { vendor, architecture, description, device: name } = adapter.info ?? {};
  const isSoftware = /swiftshader|llvmpipe|lavapipe/i.test(`${vendor} ${architecture} ${description} ${name}`) || adapter.info?.isFallbackAdapter === true;
  return {
    device, isSoftware, chip: [vendor, architecture, name, description].filter(Boolean).join(" ") || "not told",
    hasF16: adapter.features.has("shader-f16"), hasSubgroups: adapter.features.has("subgroups"),
    hasInt8: navigator.gpu.wgslLanguageFeatures?.has("packed_4x8_integer_dot_product") ?? false,
  };
}

export class GpuProducts {
  // `sizes`: [rows, outputs, inputs] of each product, in the order of the model.
  // `way`: "f16", or "int8" with `hasInt8` if the browser knows the instruction.
  constructor(device, sizes, way, hasInt8) {
    this.device = device;
    this.sizes = sizes;
    const { STORAGE, COPY_DST, COPY_SRC, UNIFORM, MAP_READ } = GPUBufferUsage;
    this.buffers = [];
    const buffer = (bytes, usage) => {
      this.buffers.push(device.createBuffer({ size: Math.max(16, Math.ceil(bytes / 16) * 16), usage }));
      return this.buffers.at(-1);
    };
    const most = (f) => Math.max(...sizes.map(f));
    const values = most(([m, n, k]) => m * Math.max(n, k));
    // Results go to and fro between two buffers, so that each product must wait for the one before, as in the model.
    this.values = [0, 1].map(() => buffer(4 * values, STORAGE | COPY_DST | COPY_SRC));
    this.codes = buffer(values, STORAGE | COPY_SRC);
    this.rowScales = buffer(8 * most(([m, , k]) => m * (k / GROUP)), STORAGE);
    this.answer = buffer(4 * values, MAP_READ | COPY_DST);
    const pipeline = (code) => device.createComputePipelineAsync({ layout: "auto", compute: { module: device.createShaderModule({ code }), entryPoint: "main" } });
    this.ready = Promise.all(way === "f16" ? [null, pipeline(MULTIPLY_F16)] : [pipeline(QUANTIZE(hasInt8)), pipeline(MULTIPLY(hasInt8))]).then(([quantize, multiply]) => {
      this.quantize = quantize;
      this.multiply = multiply;
      this.steps = sizes.map(([rows, outs, inputs], number) => {
        const groups = inputs / GROUP;
        const size = buffer(16, UNIFORM | COPY_DST);
        device.queue.writeBuffer(size, 0, new Uint32Array([rows, outs, inputs / 16, groups]));
        const weights = buffer((outs * inputs) / 2, STORAGE | COPY_DST);
        const scales = buffer(4 * outs * groups, STORAGE | COPY_DST);
        device.queue.writeBuffer(weights, 0, randomWords((outs * inputs) / 8, number + 1));
        device.queue.writeBuffer(scales, 0, new Float32Array(outs * groups).fill(0.01));
        const [from, to] = [this.values[number % 2], this.values[(number + 1) % 2]];
        const bind = (of, buffers) => device.createBindGroup({
          layout: of.getBindGroupLayout(0), entries: Object.entries(buffers).map(([binding, b]) => ({ binding: Number(binding), resource: { buffer: b } })),
        });
        return {
          first: quantize && bind(quantize, [size, from, this.codes, this.rowScales]),
          second: bind(multiply, quantize ? [size, this.codes, this.rowScales, weights, scales, to] : { 0: size, 1: from, 3: weights, 4: scales, 5: to }),
          calls: [[Math.ceil(groups / 4), Math.ceil(rows / 16)], [Math.ceil(outs / 32), Math.ceil(rows / 32)]],
        };
      });
    });
  }

  // Gives the chip's memory back.
  free() {
    this.buffers.forEach((buffer) => buffer.destroy());
  }

  add(pass, { first, second, calls }) {
    if (first) {
      pass.setPipeline(this.quantize);
      pass.setBindGroup(0, first);
      pass.dispatchWorkgroups(...calls[0]);
    }
    pass.setPipeline(this.multiply);
    pass.setBindGroup(0, second);
    pass.dispatchWorkgroups(...calls[1]);
  }

  // Runs some products in one go: puts the input there, and waits until the result of the last can be read here.
  async run(input, from = 0, to = this.steps.length) {
    const { device } = this;
    device.queue.writeBuffer(this.values[from % 2], 0, input);
    const encoder = device.createCommandEncoder();
    const pass = encoder.beginComputePass();
    for (let i = from; i < to; i++) this.add(pass, this.steps[i]);
    pass.end();
    const [rows, outs] = this.sizes[to - 1];
    encoder.copyBufferToBuffer(this.values[to % 2], 0, this.answer, 0, 4 * rows * outs);
    device.queue.submit([encoder.finish()]);
    await this.answer.mapAsync(GPUMapMode.READ, 0, 4 * rows * outs);
    const result = new Float32Array(this.answer.getMappedRange(0, 4 * rows * outs).slice(0));
    this.answer.unmap();
    return result;
  }
}

export function randomWords(count, seed) {
  const words = new Uint32Array(count);
  let x = seed * 2654435761 >>> 0 || 1;
  for (let i = 0; i < count; i++) {
    x ^= x << 13; x ^= x >>> 17; x ^= x << 5;
    words[i] = x >>> 0;
  }
  return words;
}

// One product as plain JavaScript, to check that the chip calculates right.
export function check(input, [rows, outs, inputs], number, result, way) {
  const weights = randomWords((outs * inputs) / 8, number + 1);
  let worst = 0;
  let largest = 0;
  for (const row of [0, 1, rows - 1]) {
    for (const out of [0, 5, outs - 1]) {
      let total = 0;
      for (let g = 0; g < inputs / GROUP; g++) {
        const part = Array.from(input.subarray(row * inputs + g * GROUP, row * inputs + (g + 1) * GROUP));
        const scale = Math.max(...part.map(Math.abs)) / 127;
        let sum = 0;
        part.forEach((v, i) => {
          const at = g * GROUP + i;
          const word = weights[(out * inputs + at) >> 3];
          sum += (way === "f16" ? v / scale : Math.round(v / scale)) * (((word >>> (8 * (at % 4) + (at % 8 > 3 ? 4 : 0))) & 15) - 8);
        });
        total += sum * scale * 0.01;
      }
      worst = Math.max(worst, Math.abs(total - result[row * outs + out]));
      largest = Math.max(largest, Math.abs(total));
    }
  }
  return worst / largest;
}
