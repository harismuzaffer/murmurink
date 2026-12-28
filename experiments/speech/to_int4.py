"""Store the encoder's big matrices in 4 bits, halving what must be read from memory per step.

Usage: to_int4.py FAST_FOLDER TARGET_FOLDER  (FAST_FOLDER comes from speedup_encoder.py)

Every step reads all 600 MB of weights, and this laptop's memory speed is the limit.
"""
import shutil
import sys
from pathlib import Path

import numpy as np
import onnx
from onnx import helper, numpy_helper

BLOCK = 32


def pack(weight: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Quantise a [K, N] matrix to signed 4-bit blocks of 32 in MatMulNBits layout."""
    rows, columns = weight.shape
    blocks = weight.T.reshape(columns, rows // BLOCK, BLOCK)
    peak = np.take_along_axis(blocks, abs(blocks).argmax(axis=2)[..., None], axis=2)
    scale = np.where(peak == 0, 1, peak / -8)
    codes = np.clip(np.round(blocks / scale) + 8, 0, 15).astype(np.uint8)
    return codes[..., ::2] | codes[..., 1::2] << 4, scale[..., 0].astype(np.float32)


def convert(graph) -> int:
    """Replace DynamicQuantizeLinear + MatMulInteger + Cast + Mul with one 4-bit MatMul."""
    weights = {i.name: i for i in graph.initializer}
    made_by = {o: n for n in graph.node for o in n.output}
    readers = {}
    for node in graph.node:
        for name in node.input:
            readers.setdefault(name, []).append(node)
    count = 0
    for node in list(graph.node):
        if node.op_type != "MatMulInteger" or node.input[1] not in weights:
            continue
        stored = numpy_helper.to_array(weights[node.input[1]])
        if stored.shape[0] % BLOCK:
            continue
        # 1x1 convolutions have a Transpose on each side; step over it.
        source, transposed = made_by[node.input[0]], False
        if source.op_type == "Transpose":
            source, transposed = made_by[source.input[0]], True
        result = readers[node.output[0]][0]
        if transposed:
            result = readers[result.output[0]][0]
        assert source.op_type == "DynamicQuantizeLinear" and result.op_type == "Cast", node.name
        rescale = readers[result.output[0]][0]
        scales = made_by[next(i for i in rescale.input if i != result.output[0])]
        weight_scale = next(weights[i] for i in scales.input if i in weights)
        zero = numpy_helper.to_array(weights[node.input[3]]) if len(node.input) > 3 and node.input[3] else 0
        real = (stored.astype(np.float32) - np.float32(zero)) * numpy_helper.to_array(weight_scale)

        codes, block_scales = pack(real)
        base = node.input[1]
        graph.initializer.extend([numpy_helper.from_array(codes, f"{base}_int4"),
                                  numpy_helper.from_array(block_scales, f"{base}_int4_scale")])
        graph.initializer.remove(weights[base])
        plain_input, plain_output = source.input[0], rescale.output[0]
        inner_input = f"{node.name}_float_in" if transposed else plain_input
        inner_output = f"{node.name}_float_out" if transposed else plain_output
        graph.node.remove(rescale)
        if transposed:
            graph.node.append(helper.make_node("Transpose", [plain_input], [inner_input], perm=[0, 2, 1]))
            graph.node.append(helper.make_node("Transpose", [inner_output], [plain_output], perm=[0, 2, 1]))
        graph.node.append(helper.make_node(
            "MatMulNBits", [inner_input, f"{base}_int4", f"{base}_int4_scale"], [inner_output],
            name=f"{node.name}_int4", domain="com.microsoft", K=real.shape[0], N=real.shape[1],
            bits=4, block_size=BLOCK, accuracy_level=4))
        count += 1
    return count


def drop_unused(graph):
    """Remove nodes and weights that nothing reads any more."""
    while True:
        used = {i for n in graph.node for i in n.input} | {o.name for o in graph.output}
        dead = [n for n in graph.node if not any(o in used for o in n.output)]
        if not dead:
            break
        for node in dead:
            graph.node.remove(node)
    for item in [i for i in graph.initializer if i.name not in used]:
        graph.initializer.remove(item)


def main():
    from speedup_encoder import sort_nodes

    source, target = Path(sys.argv[1]), Path(sys.argv[2])
    model = onnx.load(source / "encoder.int8.onnx")
    print("matrices converted:", convert(model.graph))
    drop_unused(model.graph)
    sort_nodes(model.graph)
    if not any(o.domain == "com.microsoft" for o in model.opset_import):
        model.opset_import.append(helper.make_opsetid("com.microsoft", 1))
    target.mkdir(parents=True, exist_ok=True)
    onnx.save(model, target / "encoder.int4.onnx")
    for name in ("decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt"):
        shutil.copy(source / name, target / name)


if __name__ == "__main__":
    main()
