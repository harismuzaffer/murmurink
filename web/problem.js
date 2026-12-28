// An error with a code that strings.js can explain to the user.
export class Problem extends Error {
  constructor(code, { message = code, page = null, cause } = {}) {
    super(message, { cause });
    this.code = code;
    this.page = page; // which uploaded page, counted from 1
  }
}
