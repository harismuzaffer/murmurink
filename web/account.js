// Whose page this is. The server writes it into the page when there are accounts; on a computer that one person
// uses there is none, and then nothing here does anything.
const written = document.querySelector("meta[name=khatt-account]")?.content;

export const account = written ? JSON.parse(written) : null; // {id, name, role}

// Sent with every request, so that a tab that was left open never works with the data of the next person.
export const accountHeaders = account ? { "X-Khatt-Account": account.id } : {};
export const accountQuery = account ? `?account=${account.id}` : "";

const news = account && new BroadcastChannel("khatt-account");

// Tell the other tabs of this browser that this account has left it.
export function tellOthers() {
  news.postMessage(account.id);
}

// Calls onLeft(isForgotten) when this page should no longer be open: with true after a logout in this browser, which
// also removed what the browser kept; with false when the login has ended or somebody else has logged in.
export function watchLogin(onLeft) {
  if (!account) return;
  news.addEventListener("message", ({ data }) => data === account.id && onLeft(true));
  document.addEventListener("visibilitychange", async () => {
    if (!document.hidden && !(await isStillMine())) onLeft(false);
  });
}

// Whether this browser is still logged in with the account of this page. Without an answer nothing is known, so yes.
export async function isStillMine() {
  try {
    const response = await fetch("/api/account");
    return !response.ok || (await response.json()).account?.id === account.id;
  } catch (error) {
    console.warn("The server cannot be asked who is logged in", error);
    return true;
  }
}
