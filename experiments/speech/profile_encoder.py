"""Show which operator types the Nemotron encoder spends its time on.

Usage: profile_encoder.py ENCODER.onnx THREADS
"""
import collections
import json
import os
import sys
import time

import numpy as np
import onnxruntime as ort

options = ort.SessionOptions()
options.intra_op_num_threads = int(sys.argv[2])
options.enable_profiling = True
options.profile_file_prefix = "/tmp/claude-1000/s/659293091723/scratchpad/ort"
session = ort.InferenceSession(sys.argv[1], options, providers=["CPUExecutionProvider"])
kinds = {"tensor(float)": np.float32, "tensor(int64)": np.int64, "tensor(int32)": np.int32}
meta = session.get_modelmeta().custom_metadata_map
print({k: v[:60] for k, v in meta.items() if k != "prompt_dictionary"})
values = {}
for item in session.get_inputs():
    shape = [d if isinstance(d, int) else 1 for d in item.shape]
    if item.name == "cache_last_channel":
        shape[2] = int(meta["cache_last_channel_dim2"])
    if item.name == "cache_last_time":
        shape[3] = int(meta["cache_last_time_dim3"])
    if item.name == "audio_signal":
        shape = [1, 128, int(meta["window_size"])]
        values[item.name] = np.random.randn(*shape).astype(np.float32)
    elif item.name == "length":
        values[item.name] = np.array([int(meta["window_size"])], kinds[item.type])
    elif item.name == "cache_last_channel_len":
        values[item.name] = np.array([int(meta.get("cache_last_channel_dim2", 56))], kinds[item.type])
    else:
        values[item.name] = np.zeros(shape, kinds[item.type])
    print(item.name, item.shape, "->", shape)
times = []
for _ in range(20):
    began = time.perf_counter()
    session.run(None, values)
    times.append(time.perf_counter() - began)
print("median run ms", round(1000 * np.median(times), 1))
path = session.end_profiling()
print("sum of kernels follows")
total = collections.Counter()
for event in json.load(open(path)):
    if event.get("cat") == "Node":
        total[event["args"].get("op_name")] += event["dur"] / 20000
os.remove(path)
for name, ms in total.most_common(24):
    print(f"{name:32} {ms:7.1f} ms per run")
