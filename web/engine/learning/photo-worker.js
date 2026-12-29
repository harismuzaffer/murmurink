// Unpacks one photo and hands over its grey rows. A worker of its own for each photo: ending it gives back at once what
// the canvas used, about 100 MB for a phone photo, which would otherwise wait for the garbage collector.
import { unpackPicture } from "./picture.js";

self.onmessage = async ({ data: { file, page } }) => {
  try {
    await unpackPicture(file, page, {
      begin: (height, width) => self.postMessage({ height, width }),
      add: (grey) => {
        const rows = grey.slice();
        self.postMessage({ rows }, [rows.buffer]);
      },
    });
    self.postMessage({ isDone: true });
  } catch ({ code, message }) {
    self.postMessage({ problem: { code: code ?? "learning_failed", message, page } });
  }
};
