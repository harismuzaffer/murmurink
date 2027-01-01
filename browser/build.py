"""Build the speech engine for the browser and pack its models: `uv run python browser/build.py`.

Needs what `murmurink.speech.setup` and `murmurink.harakat.setup` have installed, and a Rust toolchain with the target
wasm32-unknown-unknown (browser/README.md says how to get one without touching your own). No network.

Everything goes to models/browser/, with a manifest.json that names each file with its size and checksum:
    engine.*           the program, for every browser with SIMD
    engine-relaxed.*   the same with "relaxed SIMD", for browsers that have it: about a third faster
    harakat-engine.*   the program that adds harakat
    engine-source.tar.gz   the source code of the engines, which the GPL asks to offer with them
    ...-threads.*      both engines again for several threads, for a page that may share memory
The others are stored as <name>.<number>.<checksum>.gz in parts of 4 MB, so that a broken download goes on where it stopped
"""
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from safetensors.numpy import load_file  # noqa: E402

from murmurink.harakat import setup as harakat  # noqa: E402  (needs the line above)
from murmurink.speech import setup as speech  # noqa: E402

TARGET = HERE.parent / "models" / "browser"
PLATFORM = "wasm32-unknown-unknown"
SIMD = "+simd128"
FEATURES = {"engine": SIMD, "engine-relaxed": f"{SIMD},+relaxed-simd"}
# Threads need a standard library built with atomics, which only a nightly compiler can do. It is pinned.
NIGHTLY = "+nightly-2026-12-15"
MEGABYTE = 1024 * 1024
THREADS = " ".join(["-C target-feature=+atomics,+bulk-memory,+mutable-globals", *(f"-C link-arg={flag}" for flag in (
    "--shared-memory", "--import-memory", f"--initial-memory={64 * MEGABYTE}", f"--max-memory={512 * MEGABYTE}",
    "--export=__wasm_init_tls", "--export=__tls_size", "--export=__stack_pointer"))])
PART = 4 * MEGABYTE  # before compression
NATIVE = HERE.parent / "android" / "engine" / "rust" / "engine" / "src"
SHARED = ("following.rs", "messages.rs", "reading.rs")  # how the speaker is followed into another language


def run(*command: str, folder: Path, **environment: str) -> None:
    """Run a command, or stop with its error text."""
    environment |= {"RUSTUP_AUTO_INSTALL": "0"}  # a missing compiler must be an error, not a silent installation
    result = subprocess.run(command, cwd=folder, env=os.environ | environment, capture_output=True, text=True)
    if result.returncode:
        sys.exit(f"`{' '.join(command[:3])}` failed:\n{result.stderr.strip()}")


def build_programs(folder: Path) -> dict[str, bytes]:
    """Compile the harakat, and TinyASR exactly as the server uses it, with the small changes that the browser needs."""
    source = folder / "tinyasr"
    shutil.copytree(speech.FOLDER / "source", source)  # has murmurink/speech/tinyasr.patch already
    run("git", "apply", str(HERE / "browser.patch"), folder=source, GIT_CEILING_DIRECTORIES=str(folder.parent))
    shutil.copytree(HERE / "port", folder / "port", ignore=shutil.ignore_patterns("target"))
    for file in SHARED:
        shutil.copy(NATIVE / file, folder / "port" / "src")
    shutil.copytree(HERE / "harakat", folder / "harakat", ignore=shutil.ignore_patterns("target"))
    built = {"harakat-engine": compile_rust(folder / "harakat", "khatt_harakat.wasm", SIMD)}
    for name, features in FEATURES.items():
        built[name] = compile_rust(folder / "port", "khatt_engine.wasm", features)
        built[f"{name}-threads"] = compile_rust(folder / "port", "khatt_engine.wasm", f"{features} {THREADS}",
                                                [NIGHTLY], ["-Zbuild-std=std,panic_abort"])
    return built


def compile_rust(folder: Path, file: str, flags: str, compiler=(), options=()) -> bytes:
    """One version of a program."""
    # The first flag keeps the paths of this computer out of the published file.
    run("cargo", *compiler, "build", "--release", "--offline", "--jobs=2", f"--target={PLATFORM}", *options,
        folder=folder, RUSTFLAGS=f"--remap-path-prefix={Path.home()}=. -C target-feature={flags}")
    return (folder / "target" / PLATFORM / "release" / file).read_bytes()


def harakat_weights() -> bytes:
    """The weights as 16-bit floats, half the size, in the order in which browser/harakat/src/network.rs takes them.
    On 7,570 words they gave the same harakat as the 32-bit ones."""
    weights = load_file(harakat.FOLDER / harakat.WEIGHTS)
    both = ("weight", "bias")
    names = ["embedding.weight"]
    names += [f"context_gru.{kind}_{source}_l{layer}{direction}" for layer in range(3) for direction in ("", "_reverse")
              for source in ("ih", "hh") for kind in both]
    names += [f"context_norm.{kind}" for kind in both]
    for block in (f"attn_blocks.{number}" for number in range(2)):
        names += [f"{block}.norm1.{kind}" for kind in both]
        names += [f"{block}.attn.in_proj_{kind}" for kind in both] + [f"{block}.attn.out_proj.{kind}" for kind in both]
        names += [f"{block}.scale1"] + [f"{block}.norm2.{kind}" for kind in both]
        names += [f"{block}.ff.{part}.{kind}" for part in (0, 3) for kind in both] + [f"{block}.scale2"]
    for expert in (f"experts.{number}" for number in range(8)):
        names += [f"{expert}.gate"] + [f"{expert}.{part}.{kind}" for part in ("fc1", "fc2") for kind in both]
    names += [f"{part}.{kind}" for part in ("feature_norm", "classifier") for kind in both]
    if set(names) != set(weights):
        sys.exit("The harakat model has other parts than this program knows")
    return b"".join(weights[name].astype("<f2").tobytes() for name in names)


def models() -> dict[str, bytes]:
    """The model files, by the name that the page asks for."""
    files = {language: (speech.FOLDER / speech.PACKS[language]).read_bytes() for language in speech.languages()}
    files["voice"] = (speech.FOLDER / "silero_vad.onnx").read_bytes()
    if speech.detector().exists():
        files["detector"] = speech.detector().read_bytes()
    if harakat.installed():
        files["harakat"] = harakat_weights()
        files["characters"] = (harakat.FOLDER / harakat.CHARACTERS).read_bytes()
    return files


def pack_source(work: Path, target: Path) -> None:
    """Everything that is needed to build the published engines again, with the licence of TinyASR."""
    with tarfile.open(target, "w:gz") as archive:
        for folder in ("tinyasr", "port", "harakat"):  # tinyasr has both patches already
            archive.add(work / folder, f"khatt-engine/{folder}", filter=without_traces)
        for file in ("build.py", "README.md"):
            archive.add(HERE / file, f"khatt-engine/{file}", filter=without_traces)


def without_traces(entry: tarfile.TarInfo) -> tarfile.TarInfo | None:
    """Leave out what was built, and who packed it."""
    if "target" in Path(entry.name).parts:
        return None
    entry.uid = entry.gid = entry.mtime = 0
    entry.uname = entry.gname = ""
    return entry


def write_part(folder: Path, name: str, data: bytes) -> dict:
    """Store one part compressed. The name holds the checksum, so a browser may keep the file for good."""
    checksum = hashlib.sha256(data).hexdigest()
    packed = gzip.compress(data, 9, mtime=0)
    file = f"{name}.{checksum[:12]}.gz"
    (folder / file).write_bytes(packed)
    return {"file": file, "size": len(data), "packed": len(packed), "sha256": checksum}


def main() -> None:
    """Build everything into a new folder, then put it in the place of the old one."""
    if not speech.installed():
        sys.exit("The speech recogniser is not installed. Run: uv run python -m murmurink.speech.setup")
    TARGET.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TARGET.parent, prefix=".browser") as temporary:
        work, fresh = Path(temporary) / "work", Path(temporary) / "fresh"
        work.mkdir()
        fresh.mkdir()
        manifest = {}
        for name, data in (build_programs(work) | models()).items():
            parts = [data[start:start + PART] for start in range(0, len(data), PART)]
            manifest[name] = [write_part(fresh, f"{name}.{number}", part) for number, part in enumerate(parts)]
        pack_source(work, fresh / "engine-source.tar.gz")
        (fresh / "manifest.json").write_text(json.dumps(manifest, indent=1))
        if TARGET.exists():
            shutil.rmtree(TARGET)
        fresh.replace(TARGET)
    for name, parts in manifest.items():
        sizes = [sum(part[key] for part in parts) / 1e6 for key in ("size", "packed")]
        print(f"{name:15} {sizes[0]:6.1f} MB, {sizes[1]:6.1f} MB to download")


if __name__ == "__main__":
    main()
