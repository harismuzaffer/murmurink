// An error with a code that strings.js can explain to the user.
export class Problem extends Error {
  constructor(code, { message = code, page = null, saved = false, room, cause } = {}) {
    super(message, { cause });
    this.code = code;
    this.page = page; // counted from 1; the saved pages of a handwriting come before the new ones
    this.saved = saved; // whether that page was saved before
    this.room = room; // how many new pages still fit
  }
}
