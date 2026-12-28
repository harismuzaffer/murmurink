// web/engine/helper.js for Node, whose workers have another interface.
import { parentPort } from "node:worker_threads";
import { help } from "../../web/engine/threads.js";

parentPort.on("message", (data) => help(data, () => parentPort.postMessage("ready")));
