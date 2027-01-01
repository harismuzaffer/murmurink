"""Fetch and build the speech recogniser: `uv run python -m murmurink.speech.setup`.

Needs git, cargo and a network connection, once. The app itself never uses the network.
Everything is pinned: the TinyASR commit, and a SHA-256 for each model file.
"""
import gzip
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPOSITORY = "https://github.com/dkaraush/tinyasr"
COMMIT = "39021c5372df3d311c9968583c60331e03ab097b"
PATCH = Path(__file__).with_name("tinyasr.patch")
FOLDER = Path(__file__).resolve().parents[2] / "models" / "speech" / "tinyasr"
LIBRARY = "libtinyasr.so"
DETECTOR = "tinylid.bin"  # names the language of a sound; in a folder of its own beside FOLDER, see detector()

# The repository holds 38 language packs (over 1 GB); only these paths are downloaded.
SOURCES = ["Cargo.toml", "LICENSE", "README.md", "include", "src"]
# Unpacked name: (path in the repository, SHA-256 of the unpacked file)
MODELS = {
    "ar.tzf": ("models/ar.tzf.gz", "9d7104277ee5cb5e6e2b66ad135ea1eea841ea43b1eb4108227e1ad47bcfaf41"),
    "silero_vad.onnx": ("models/silero_vad.onnx.gz",
                        "f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31"),
}
# Packs that the app can do without: it then offers fewer languages.
MORE_LANGUAGES = {
    "en-es-it-pt.tzf": ("models/en-es-it-pt.tzf.gz",
                        "93d31b5893148bc52012611ad0075fd84d1b51eee5b32bac8fca39fa1c8afdf3"),
    "hi-mr-ur.tzf": ("models/hi-mr-ur.tzf.gz", "8b936c34c4aa1857425c016e5e304db87419129d3509835fd539ade5ddd4a133"),
}
# Without it the app cannot notice that somebody goes over to another language.
DETECTOR_MODEL = {
    DETECTOR: ("models/tinylid.bin.gz", "fd4535843d26625a3267b5ca269e145007c62188da718672930bb409653e64bc"),
}
# Language code of the app: the pack that recognises it
PACKS = {"ar": "ar.tzf", "en": "en-es-it-pt.tzf", "ur": "hi-mr-ur.tzf"}


class SetupError(Exception):
    """The recogniser could not be installed; the message says why."""


def run(*command: str, folder: Path) -> str:
    """Run a command and return its output, or stop with its error text."""
    result = subprocess.run(command, cwd=folder, capture_output=True, text=True)
    if result.returncode:
        raise SetupError(f"`{' '.join(command[:3])}` failed:\n{result.stderr.strip()}")
    return result.stdout.strip()


def sha256(path: Path) -> str:
    """Hash a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download(source: Path, paths: list[str]) -> None:
    """Fetch these paths of the pinned commit. Git checks every file against the commit id."""
    source.mkdir()
    run("git", "init", "--quiet", folder=source)
    run("git", "remote", "add", "origin", REPOSITORY, folder=source)
    run("git", "fetch", "--quiet", "--depth=1", "--filter=blob:none", "origin", COMMIT, folder=source)
    run("git", "checkout", "--quiet", COMMIT, "--", *paths, folder=source)


def unpack(models: dict[str, tuple[str, str]], source: Path, target: Path) -> None:
    """Unpack downloaded models and check them."""
    for name, (packed, expected) in models.items():
        fresh = target / f"{name}.new"  # a running app may have the old file open
        with gzip.open(source / packed) as compressed, open(fresh, "wb") as output:
            shutil.copyfileobj(compressed, output)
        if sha256(fresh) != expected:
            fresh.unlink()
            raise SetupError(f"{name} is not the file this version of Murmurink was tested with")
        fresh.replace(target / name)


def build(source: Path, target: Path) -> None:
    """Apply our timing changes and compile the library. TinyASR has no other dependencies."""
    run("git", "apply", str(PATCH), folder=source)
    run("cargo", "rustc", "--release", "--offline", "--features", "c-api", "--crate-type", "cdylib", folder=source)
    # Replace, not overwrite: writing into a library that a running app has open would crash it.
    fresh = target / f"{LIBRARY}.new"
    shutil.copy(source / "target" / "release" / LIBRARY, fresh)
    fresh.replace(target / LIBRARY)


def keep_source(source: Path, target: Path) -> None:
    """Keep the changed source beside the library: the GPL asks for it if the app is passed on."""
    kept = target / "source"
    if kept.exists():
        shutil.rmtree(kept)
    kept.mkdir()
    for name in SOURCES:
        copy = shutil.copytree if (source / name).is_dir() else shutil.copy
        copy(source / name, kept / name)


def installed(folder: Path = FOLDER) -> bool:
    """Whether the recogniser is in place and current, with Arabic at least."""
    stamp = folder / "version.txt"
    return stamp.exists() and stamp.read_text() == version() and all(
        (folder / name).exists() for name in [LIBRARY, *MODELS])


def languages(folder: Path = FOLDER) -> list[str]:
    """The languages that can be recognised, Arabic first."""
    return [language for language, pack in PACKS.items() if (folder / pack).exists()]


def detector(folder: Path = FOLDER) -> Path:
    """Where the model is, or would be, that names the language of a sound."""
    return folder.parent / "tinylid" / DETECTOR


def version() -> str:
    """Changes whenever the pinned commit or our patch does."""
    return f"{COMMIT} {sha256(PATCH)}\n"


def need(*tools: str) -> None:
    """Stop with a clear message if a program is missing."""
    for tool in tools:
        if not shutil.which(tool):
            raise SetupError(f"`{tool}` is needed to install the speech recogniser")


def install(folder: Path = FOLDER) -> None:
    """Download, check and build the recogniser with its Arabic pack, and put everything in `folder`."""
    need("git", "cargo")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "version.txt").unlink(missing_ok=True)  # a half-finished installation must not look complete
    with tempfile.TemporaryDirectory(dir=folder) as temporary:
        source = Path(temporary) / "tinyasr"
        print("Downloading TinyASR and its Arabic pack (about 35 MB)...", flush=True)
        download(source, SOURCES + [path for path, _ in MODELS.values()])
        unpack(MODELS, source, folder)
        print("Building (about a minute)...", flush=True)
        build(source, folder)
        keep_source(source, folder)
    (folder / "version.txt").write_text(version())


def add_languages(folder: Path = FOLDER) -> None:
    """Download and check the packs of the other languages that are missing. Nothing is built again."""
    missing = {name: model for name, model in MORE_LANGUAGES.items() if not (folder / name).exists()}
    if not missing:
        return
    need("git")
    with tempfile.TemporaryDirectory(dir=folder) as temporary:
        source = Path(temporary) / "tinyasr"
        print(f"Downloading {len(missing)} more language packs (about 32 MB each)...", flush=True)
        download(source, [path for path, _ in missing.values()])
        unpack(missing, source, folder)


def add_detector(folder: Path = FOLDER) -> None:
    """Download and check the model that names the language of a sound, with its licence."""
    target = detector(folder).parent
    if detector(folder).exists():
        return
    need("git")
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target) as temporary:
        source = Path(temporary) / "tinyasr"
        print("Downloading the model that notices another language (4 MB)...", flush=True)
        download(source, ["LICENSE", *(path for path, _ in DETECTOR_MODEL.values())])
        shutil.copy(source / "LICENSE", target)
        unpack(DETECTOR_MODEL, source, target)


def main() -> None:
    """Install whatever is missing."""
    try:
        if installed():
            print(f"The speech recogniser is already installed in {FOLDER}")
        else:
            install()
        add_languages()
        add_detector()
    except SetupError as error:
        sys.exit(f"Setup failed. {error}")
    print(f"Done. Languages: {', '.join(languages())}")


if __name__ == "__main__":
    main()
