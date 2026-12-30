// Calls to the local server.
import { accountHeaders } from "./account.js";
import { Problem } from "./problem.js";

const LOGIN_ENDED = ["not_logged_in", "account_changed"]; // app.js then leaves the page

async function call(method, path, body) {
  const response = await request(method, path, body);
  return response.status === 204 ? null : read(response);
}

// The answer, if it is a good one.
async function request(method, path, body) {
  const options = { method, headers: { ...accountHeaders } };
  if (body instanceof FormData) {
    options.body = body;
  } else if (body) {
    options.body = JSON.stringify(body);
    options.headers["Content-Type"] = "application/json";
  }
  let response;
  try {
    response = await fetch(path, options);
  } catch (error) {
    throw new Problem("server_down", { cause: error });
  }
  if (response.ok) return response;
  const content = await read(response);
  if (LOGIN_ENDED.includes(content.code)) document.dispatchEvent(new Event("khatt-login-ended"));
  throw new Problem(content.code, content);
}

async function read(response, form = "json") {
  try {
    return await response[form]();
  } catch (error) {
    throw new Problem("bad_answer", { cause: error });
  }
}

const WORDS_PER_REQUEST = 100; // for ink

export const api = {
  abilities: () => call("GET", "/api/abilities"),

  // The same words with harakat, 200 at most.
  async addHarakat(words) {
    const { words: marked } = await call("POST", "/api/harakat", { words });
    if (marked?.length !== words.length) throw new Problem("bad_answer");
    return marked;
  },

  // The user's own words and names: a list of {text, heard}. Storing them returns the list as it is stored.
  ownWords: async () => (await call("GET", "/api/words")).words,
  keepOwnWords: async (words) => (await call("PUT", "/api/words", { words })).words,

  handwritings: () => call("GET", "/api/handwritings"),
  rename: (id, name) => call("PATCH", `/api/handwritings/${id}`, { name }),
  remove: (id) => call("DELETE", `/api/handwritings/${id}`),
  // One handwriting as a file, a Blob. The Android app can open it.
  backup: async (id) => read(await request("GET", `/api/handwritings/${id}/backup`), "blob"),
  // All handwritings and the own words as one file.
  backupAll: async () => read(await request("GET", "/api/everything"), "blob"),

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

  // pages: a list of {file, text}
  startLearning(pages, language) {
    const form = new FormData();
    form.append("language", language);
    for (const { file, text } of pages) {
      form.append("page", file);
      form.append("text", text);
    }
    return call("POST", "/api/learn", form);
  },
  learning: (id) => call("GET", `/api/learn/${id}`),
  discard: (id) => call("DELETE", `/api/learn/${id}`),
  save: (id, name) => call("POST", `/api/learn/${id}/save`, { name }),

  logOut: () => call("POST", "/api/logout"),
  logOutEverywhere: () => call("DELETE", "/api/account/sessions"),
  changePassword: (old, password) => call("PUT", "/api/account/password", { old, new: password }),
  deleteAccount: (password) => call("POST", "/api/account/delete", { password }),

  // For the owner. A new link is {address, expires, ...}; its address is never given again.
  people: () => call("GET", "/api/accounts"),
  invite: (note) => call("POST", "/api/links", { note }),
  withdraw: (link) => call("DELETE", `/api/links/${link}`),
  resetLink: (id, password) => call("POST", `/api/accounts/${id}/reset`, { password }),
  block: (id, password) => call("POST", `/api/accounts/${id}/block`, { password }),
  unblock: (id) => call("DELETE", `/api/accounts/${id}/block`),
  removePerson: (id, password) => call("POST", `/api/accounts/${id}/delete`, { password }),
};
