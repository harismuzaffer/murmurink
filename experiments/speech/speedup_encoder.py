"""Remove repeated work from a Nemotron streaming encoder without retraining it.

Usage: speedup_encoder.py SOURCE_FOLDER TARGET_FOLDER

The published encoder redoes three things at every step. This rewrites the graph so that:
1. the projected position table, which never changes, is stored instead of recomputed;
2. attention keys and values are cached; the original caches their input and projects
   all 56 past frames again. The cache gets twice as wide, and sherpa-onnx learns
   that from the model metadata, so it needs no change;
3. 1x1 convolutions run as matrix multiplications, which ONNX Runtime does faster.
"""
import shutil
import sys
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
from onnx import helper, numpy_helper


def input_sizes(meta) -> dict[str, list[int]]:
    """The exact input sizes sherpa-onnx uses; every other input is a single number."""
    return {
        "audio_signal": [1, int(meta["feat_dim"]), int(meta["window_size"])],
        "cache_last_channel": [1, *(int(meta[f"cache_last_channel_dim{i}"]) for i in (1, 2, 3))],
        "cache_last_time": [1, *(int(meta[f"cache_last_time_dim{i}"]) for i in (1, 2, 3))],
    }


def example_inputs(session, meta) -> dict:
    """Silent inputs of the right sizes."""
    kinds = {"tensor(float)": np.float32, "tensor(int64)": np.int64, "tensor(int32)": np.int32}
    sizes = input_sizes(meta)
    values = {i.name: np.zeros(sizes.get(i.name, [1]), kinds[i.type]) for i in session.get_inputs()}
    values["length"][:] = int(meta["window_size"])
    return values


def position_tables(path: Path, names: list[str], meta) -> dict[str, np.ndarray]:
    """Run the original encoder once and read out each layer's projected position table."""
    model = onnx.load(path)
    for name in names:
        model.graph.output.append(helper.make_empty_tensor_value_info(name))
    session = ort.InferenceSession(model.SerializeToString(), providers=["CPUExecutionProvider"])
    return dict(zip(names, session.run(names, example_inputs(session, meta))))


def store_positions(graph, tables):
    for node in list(graph.node):
        if node.output[0] in tables:
            graph.node.remove(node)
    for name, table in tables.items():
        graph.initializer.append(numpy_helper.from_array(table, name))


def cache_keys_and_values(graph, layer: int):
    by_name = {n.name: n for n in graph.node}
    attention = f"/layers.{layer}/self_attn"
    query = f"/layers.{layer}/norm_self_att/Add_1_output_0"

    def swap(node_name, old, new):
        node = by_name[f"{attention}/{node_name}"]
        assert old in node.input, f"{node_name} does not read {old}"
        for i, value in enumerate(node.input):
            if value == old:
                node.input[i] = new

    # Project only the new frames; the query path already quantises them.
    joined = by_name[f"{attention}/linear_k/MatMul_quant"].input[0].removesuffix("_quantized")
    for part in ("k", "v"):
        swap(f"linear_{part}/MatMul_quant", f"{joined}_quantized", f"{query}_quantized")
        swap(f"linear_{part}/MatMul_quant", f"{joined}_zero_point", f"{query}_zero_point")
        swap(f"linear_{part}/MatMul_quant_scales_mul", f"{joined}_scale", f"{query}_scale")

    concat = next(n for n in graph.node if joined in n.output)
    cache = concat.input[0]
    new_nodes = [helper.make_node("Split", [cache], [f"{attention}/old_k", f"{attention}/old_v"],
                                  name=f"{attention}/SplitCache", axis=2)]
    for part, reshape in (("k", "Reshape_1"), ("v", "Reshape_2")):
        projected = f"{attention}/linear_{part}/MatMul_output_0"
        new_nodes.append(helper.make_node("Concat", [f"{attention}/old_{part}", projected],
                                          [f"{attention}/all_{part}"], name=f"{attention}/Join_{part}", axis=1))
        swap(reshape, projected, f"{attention}/all_{part}")
    new_nodes.append(helper.make_node(
        "Concat", [f"{attention}/linear_k/MatMul_output_0", f"{attention}/linear_v/MatMul_output_0"],
        [f"{attention}/new_kv"], name=f"{attention}/JoinNew", axis=2))
    swap("Slice_1", query, f"{attention}/new_kv")

    graph.node.remove(concat)
    graph.node.remove(by_name[f"{joined}_QuantizeLinear"])
    graph.node.extend(new_nodes)


def convolutions_to_matmul(graph) -> int:
    """Replace every quantised 1x1 convolution; the integer result is identical."""
    weights = {i.name: i for i in graph.initializer}
    count = 0
    for node in list(graph.node):
        if node.op_type != "ConvInteger" or list(weights[node.input[1]].dims)[2:] != [1]:
            continue
        group = next((a.i for a in node.attribute if a.name == "group"), 1)
        if group != 1:
            continue
        weight = numpy_helper.to_array(weights[node.input[1]])
        flat = f"{node.input[1]}_matmul"
        graph.initializer.append(numpy_helper.from_array(weight[:, :, 0].T.copy(), flat))
        graph.initializer.remove(weights[node.input[1]])
        source, target = node.input[0], node.output[0]
        graph.node.remove(node)
        graph.node.extend([
            helper.make_node("Transpose", [source], [f"{target}_in"], name=f"{node.name}_in", perm=[0, 2, 1]),
            helper.make_node("MatMulInteger", [f"{target}_in", flat, *node.input[2:]], [f"{target}_out"], name=node.name),
            helper.make_node("Transpose", [f"{target}_out"], [target], name=f"{node.name}_out", perm=[0, 2, 1])])
        count += 1
    return count


def sort_nodes(graph):
    """Put nodes back into execution order after the edits."""
    ready = {i.name for i in graph.input} | {i.name for i in graph.initializer} | {""}
    waiting, ordered = list(graph.node), []
    while waiting:
        later = []
        for node in waiting:
            if all(i in ready for i in node.input):
                ordered.append(node)
                ready.update(node.output)
            else:
                later.append(node)
        if len(later) == len(waiting):
            raise RuntimeError(f"graph has a missing input near {later[0].name}")
        waiting = later
    del graph.node[:]
    graph.node.extend(ordered)


def main():
    source, target = Path(sys.argv[1]), Path(sys.argv[2])
    model = onnx.load(source / "encoder.int8.onnx")
    graph = model.graph
    meta = {p.key: p.value for p in model.metadata_props}
    layers = int(meta["cache_last_channel_dim1"])

    names = [f"/layers.{i}/self_attn/Transpose_3_output_0" for i in range(layers)]
    store_positions(graph, position_tables(source / "encoder.int8.onnx", names, meta))
    for layer in range(layers):
        cache_keys_and_values(graph, layer)
    print("1x1 convolutions replaced:", convolutions_to_matmul(graph))

    width = str(2 * int(meta["cache_last_channel_dim3"]))
    for prop in model.metadata_props:
        if prop.key == "cache_last_channel_dim3":
            prop.value = width
    for value in [*graph.input, *graph.output]:
        if value.name in ("cache_last_channel", "cache_last_channel_next"):
            value.type.tensor_type.shape.dim[3].dim_value = int(width)
    # sherpa-onnx always sends one stream and a fixed window, so fix every input size.
    # ONNX Runtime can then work out thousands of shape calculations once, at load time.
    sizes = input_sizes(meta | {"cache_last_channel_dim3": width})
    for value in graph.input:
        for dim, size in zip(value.type.tensor_type.shape.dim, sizes.get(value.name, [1])):
            dim.dim_value = size
    del graph.value_info[:]
    sort_nodes(graph)

    target.mkdir(parents=True, exist_ok=True)
    onnx.save(model, target / "encoder.int8.onnx")
    for name in ("decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt"):
        shutil.copy(source / name, target / name)


if __name__ == "__main__":
    main()
