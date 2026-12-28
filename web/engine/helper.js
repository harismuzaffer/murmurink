// A helper thread of the recogniser; see threads.js.
import { help } from "./threads.js";

self.onmessage = ({ data }) => help(data, () => self.postMessage("ready"));
