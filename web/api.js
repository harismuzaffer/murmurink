// Calls to the local server.
import { Problem } from "./problem.js";

async function call(method, path, body) {
  const options = { method };
  if (body instanceof FormData) {
    options.body = body;
  } else if (body) {
    options.body = JSON.stringify(body);
    options.headers = { "Content-Type": "application/json" };
  }
  let response;
  try {
    response = await fetch(path, options);
  } catch (error) {
    throw new Problem("server_down", { cause: error });
  }
  if (response.status === 204) return null;
  let content;
  try {
    content = await response.json();
  } catch (error) {
    throw new Problem("bad_answer", { cause: error });
  }
  if (!response.ok) throw new Problem(content.code, content);
  return content;
}

const WORDS_PER_REQUEST = 100; // for ink and for harakat

export const api = {
  abilities: () => call("GET", "/api/abilities"),

  // The same words with harakat. `lines` is a list of lists of words, because the marks depend on the phrase.
  async addHarakat(lines) {
    const answer = [];
    for (const words of inParts(lines)) {
      const { words: marked } = await call("POST", "/api/harakat", { words });
      if (marked?.length !== words.length) throw new Problem("bad_answer");
      answer.push(...marked);
    }
    return answer;
  },

  handwritings: () => call("GET", "/api/handwritings"),
  rename: (id, name) => call("PATCH", `/api/handwritings/${id}`, { name }),
  remove: (id) => call("DELETE", `/api/handwritings/${id}`),

  // Ink for a list of {text, seed}, in the same order.
  async draw(id, words) {
    const inks = [];
    // At least one request: with no words it only gets the handwriting ready.
    for (let i = 0; i === 0 || i < words.length; i += WORDS_PER_REQUEST) {
      const part = words.slice(i, i + WORDS_PER_REQUEST).map(({ text, seed }) => ({ text, seed }));
      inks.push(...(await call("POST", `/api/handwritings/${id}/words`, { words: part })));
    }
    return inks;
  },

  // pages: a list of {file, text}. With the id of a saved handwriting, its own pages are learned as well.
  startLearning(pages, improves = null) {
    const form = new FormData();
    for (const { file, text } of pages) {
      form.append("page", file);
      form.append("text", text);
    }
    return call("POST", improves ? `/api/handwritings/${improves}/pages` : "/api/learn", form);
  },
  learning: (id) => call("GET", `/api/learn/${id}`),
  discard: (id) => call("DELETE", `/api/learn/${id}`),
  save: (id, name) => call("POST", `/api/learn/${id}/save`, { name }),
  replace: (id) => call("POST", `/api/learn/${id}/replace`),
};

// Whole lines together as far as one request holds them. Only a longer line is cut.
function inParts(lines) {
  const parts = [[]];
  for (const line of lines) {
    if (parts.at(-1).length + line.length > WORDS_PER_REQUEST) parts.push([]);
    for (const word of line) {
      if (parts.at(-1).length === WORDS_PER_REQUEST) parts.push([]);
      parts.at(-1).push(word);
    }
  }
  return parts.filter((part) => part.length);
}
