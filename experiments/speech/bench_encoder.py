"""Plain encoder step time, without profiling. Usage: bench_encoder.py THREADS ENCODER..."""
import sys
import time

import numpy as np
import onnxruntime as ort

from speedup_encoder import example_inputs

for path in sys.argv[2:]:
    options = ort.SessionOptions()
    options.intra_op_num_threads = int(sys.argv[1])
    session = ort.InferenceSession(path, options, providers=["CPUExecutionProvider"])
    values = example_inputs(session, session.get_modelmeta().custom_metadata_map)
    times = []
    for _ in range(40):
        began = time.perf_counter()
        session.run(None, values)
        times.append(1000 * (time.perf_counter() - began))
    print(f"{path.split('/')[-2]:22} threads={sys.argv[1]} p50={np.median(times):.0f} ms p95={np.percentile(times, 95):.0f} ms", flush=True)
