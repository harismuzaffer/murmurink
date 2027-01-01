"""Build Murmurink's native engine: `uv run python android/engine/build.py`.

Needs what `murmurink.speech.setup`, `murmurink.harakat.setup` and `murmurink.handwriting.download` have installed, the Android NDK
(ANDROID_NDK_HOME), and Rust with the target aarch64-linux-android; README.md says how to get one
without touching your own. The first time cargo fetches serde_json, later there is no network.

Everything goes to android/engine/build/:
    jniLibs/<abi>/libkhatt_engine.so   for the app
    models/                            for the app: the folder that NativeEngine gets
    khatt-engine                       the same engine as a program for this computer, for the tests
    khatt-network                      runs a network that reads handwriting, for the tests
    khatt-speed, arm64/khatt-speed     times the recogniser, here and on a phone: phone-speed.sh
    work/                              the sources put together, and what cargo keeps
    sources.txt                        a checksum of the sources of khatt-engine; the tests refuse an old one
Options: `programs` or `models` builds only that; `host` only the program for this computer.
"""
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "browser"), str(ROOT / "browser" / "learning")]

BUILT = HERE / "build"
WORK = BUILT / "work"
CRATES = WORK / "crates"
WORDS = [Path("murmurink/handwriting") / name for name in ("common_words.txt", "common_words_urdu.txt", "english/common_words.txt")]
SOURCES = BUILT / "sources.txt"
ANDROID = 29  # the oldest version that the app runs on
PLATFORMS = {"arm64-v8a": "aarch64-linux-android"}  # an emulator would also need "x86_64": "x86_64-linux-android"
PAGE = 16384  # newer phones have memory pages of this size and refuse libraries made for smaller ones


def run(*command: str, folder: Path, **environment: str) -> None:
    """Run a command, or stop with its error text."""
    environment |= {"RUSTUP_AUTO_INSTALL": "0"}  # a missing compiler must be an error, not a silent installation
    result = subprocess.run(command, cwd=folder, env=os.environ | environment, capture_output=True, text=True)
    if result.returncode:
        sys.exit(f"`{' '.join(command[:3])}` failed:\n{result.stderr.strip()}")


def fingerprint() -> str:
    """A checksum of all that the programs are made of."""
    folders = [ROOT / "models" / "speech" / "tinyasr" / "source", ROOT / "browser" / "harakat" / "src", ROOT / "browser" / "learning" / "src", HERE / "rust"]
    files = [path for folder in folders for path in folder.rglob("*") if path.is_file() and "target" not in path.relative_to(folder).parts]
    files += [ROOT / "browser" / "browser.patch", HERE / "tinyasr.patch", HERE / "learning.patch", *(ROOT / words for words in WORDS), Path(__file__).resolve()]
    checksum = hashlib.sha256()
    for file in sorted(files):
        checksum.update(f"{file.relative_to(ROOT)}\n{hashlib.sha256(file.read_bytes()).hexdigest()}\n".encode())
    return checksum.hexdigest()


def put_together() -> None:
    """The sources in one folder, with the changes that each needs. What cargo has built stays."""
    for name in ("tinyasr", "harakat", "learning", "engine"):
        shutil.rmtree(CRATES / name, ignore_errors=True)
    shutil.copytree(ROOT / "models" / "speech" / "tinyasr" / "source", CRATES / "tinyasr")  # has murmurink/speech/tinyasr.patch already
    apply(ROOT / "browser" / "browser.patch", CRATES / "tinyasr")
    apply(HERE / "tinyasr.patch", CRATES / "tinyasr")
    for name in ("harakat", "learning"):
        shutil.copytree(ROOT / "browser" / name / "src", CRATES / name / "src")
    apply(HERE / "learning.patch", CRATES / "learning")
    # The crates here replace the browser's lib.rs and threads.rs.
    shutil.copytree(HERE / "rust", CRATES, dirs_exist_ok=True)
    # Where learning.rs, urdu.rs and english/learning.rs in browser/learning/src look for them, seen from CRATES/learning/src.
    for words in WORDS:
        target = (CRATES / "learning" / "src" / "../../.." / words).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / words, target)


def apply(patch: Path, folder: Path) -> None:
    """Change copied sources."""
    # Otherwise git takes the folder for a part of the project and changes nothing, without an error.
    run("git", "apply", str(patch), folder=folder, GIT_CEILING_DIRECTORIES=str(folder.parent))


def cargo(*options: str, **environment: str) -> Path:
    """Compile the engine; returns the folder of the results."""
    flags = f"--remap-path-prefix={Path.home()}=. {environment.pop('flags', '')}"  # no paths of this computer in the files
    run("cargo", "build", "--locked", "--release", "--jobs=2", *options, folder=CRATES / "engine",
        CARGO_TARGET_DIR=str(WORK / "target"), RUSTFLAGS=flags.strip(), **environment)
    return WORK / "target"


def build_host() -> None:
    """The program for the tests."""
    made_of = fingerprint()
    built = cargo("--bins", "--lib") / "release"
    for file in ("khatt-engine", "khatt-speed", "khatt-network", "libkhatt_engine.so"):
        shutil.copy(built / file, BUILT)
    SOURCES.write_text(made_of)


def build_android() -> None:
    """The library for each kind of processor."""
    ndk = os.environ.get("ANDROID_NDK_HOME")
    if not ndk:
        sys.exit("Set ANDROID_NDK_HOME to the folder of the Android NDK")
    tools = Path(ndk) / "toolchains" / "llvm" / "prebuilt" / "linux-x86_64" / "bin"
    for abi, platform in PLATFORMS.items():
        linker = f"CARGO_TARGET_{platform.upper().replace('-', '_')}_LINKER"
        flags = f"-C link-arg=-Wl,-z,max-page-size={PAGE}"
        built = cargo("--lib", "--bin=khatt-speed", f"--target={platform}", flags=flags, **{linker: str(tools / f"{platform}{ANDROID}-clang")})
        folder = BUILT / "jniLibs" / abi
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy(built / platform / "release" / "libkhatt_engine.so", folder)
    (BUILT / "arm64").mkdir(exist_ok=True)
    shutil.copy(built / PLATFORMS["arm64-v8a"] / "release" / "khatt-speed", BUILT / "arm64")


def build_models() -> None:
    """All model files in the form that the engine reads."""
    import importlib.util

    import build as browser  # browser/build.py

    spec = importlib.util.spec_from_file_location("learning_build", ROOT / "browser" / "learning" / "build.py")
    learning = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(learning)
    fresh = BUILT / "models.new"
    shutil.rmtree(fresh, ignore_errors=True)
    fresh.mkdir(parents=True)
    speech = browser.speech
    for language in speech.languages():
        shutil.copy(speech.FOLDER / speech.PACKS[language], fresh)
    shutil.copy(speech.FOLDER / "silero_vad.onnx", fresh)
    if speech.detector().exists():
        shutil.copy(speech.detector(), fresh)
    if browser.harakat.installed():
        (fresh / "harakat.bin").write_bytes(browser.harakat_weights())
        shutil.copy(browser.harakat.FOLDER / browser.harakat.CHARACTERS, fresh / "characters.json")
    if (learning.READER / "model.safetensors").exists():
        for name, content in learning.data().items():
            (fresh / f"{name}.{'txt' if 'letters' in name else 'bin'}").write_bytes(content)
    shutil.rmtree(BUILT / "models", ignore_errors=True)
    fresh.rename(BUILT / "models")


def main() -> None:
    """Build what was asked for, or everything."""
    wanted = set(sys.argv[1:]) or {"programs", "models"}
    if unknown := wanted - {"programs", "models", "host"}:
        sys.exit(f"Unknown: {', '.join(sorted(unknown))}. Use programs, models or host.")
    WORK.mkdir(parents=True, exist_ok=True)
    if wanted & {"programs", "host"}:
        put_together()
        build_host()
    if "programs" in wanted:
        build_android()
    if "models" in wanted:
        build_models()
    for file in sorted(path for path in BUILT.rglob("*") if path.is_file() and WORK not in path.parents):
        print(f"{file.relative_to(BUILT)}: {file.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
