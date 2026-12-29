// Reads the packed lists of web/engine/data/, which browser/build_page_data.py makes.

export async function readData(name) {
  const response = await fetch(new URL(`./data/${name}.bin`, import.meta.url));
  if (!response.ok) throw new Error(`${name}.bin: status ${response.status}`);
  return new Response(response.body.pipeThrough(new DecompressionStream("gzip"))).json();
}
