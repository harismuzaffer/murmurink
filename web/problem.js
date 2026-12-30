// An error with a code that strings.js can explain to the user.
export class Problem extends Error {
  constructor(code, { message = code, page = null, limit, seconds, language, cause } = {}) {
    super(message, { cause });
    this.code = code;
    this.page = page; // counted from 1
    this.limit = limit; // how many handwritings there may be
    this.seconds = seconds; // how long to wait
    this.language = language; // of the page, as the user has chosen it
  }
}
