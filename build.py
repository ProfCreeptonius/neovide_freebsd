import shutil
import sys
import subprocess
import tomllib
import os
import glob
import urllib.request
import tarfile
import hashlib
from subprocess import CompletedProcess
from pathlib import Path
from typing import List

SCRIPT_DIR = Path(__file__).resolve().parent

REQUIRED_TOOLS = ["gn", "python3", "ninja", "pkgconf", "git", "cargo", "rustup"]

def run(cmd: List[str], cwd: Path = SCRIPT_DIR, env=None) -> CompletedProcess[str]:
    print("$", " ".join(cmd), f"(in {cwd})", flush=True)
    return subprocess.run(cmd, cwd=cwd, env=env, text=True)

def check(status: CompletedProcess[str], what: str):
    if status.returncode != 0:
        raise BuildError(f"Failed to {what}")

def warn_ask(question: str):
    print(f"WARNING: {question}")
    user_choice: str = input("Proceed anyways? (y/n)")
    if (user_choice[0] != 'y'):
        raise BuildError("You didn't answer yes to question, aborting.")


class BuildError(Exception):
    pass

def check_prerequisites():
    for tool in REQUIRED_TOOLS:
        if shutil.which(tool) is None:
            raise BuildError(f"Error: Prerequisite not satisfied: Tool not found: {tool}")
    have_libclang_var = bool(os.environ.get("LIBCLANG_PATH"))
    have_libclang_path = bool(glob.glob("/usr/local/llvm*/lib/libclang.so"))
    if not have_libclang_var and not have_libclang_path:
        raise BuildError("Error: Prerequisite libclang not satisfied. Install llvm from pkg.")

def read_package_from_lockfile(package: str) -> dict:
    lock = tomllib.loads(Path(SCRIPT_DIR / "neovide/Cargo.lock").read_text())
    pkgs = [p for p in lock["package"] if p["name"] == package]
    if len(pkgs) != 1:
        raise BuildError(f"Expected to find exactly one package {package}, found {len(pkgs)}.")
    return pkgs[0]

def fetch_android_build():
    pkg: str = read_package_from_lockfile("android-build")
    url = f"https://static.crates.io/crates/android-build/android-build-{pkg["version"]}.crate"
    data = urllib.request.urlopen(url, timeout=30.0).read()
    crate = SCRIPT_DIR / f"android-build-{pkg["version"]}.crate"
    data_checksum = hashlib.sha256(data).hexdigest()
    pkg_checksum = pkg["checksum"]
    if data_checksum != pkg_checksum:
        warn_ask(f"Checksum of crate: {data_checksum}; Checksum of required by neovide: {pkg_checksum}; Doesn't match!")
    crate.write_bytes(data)
    with tarfile.open(crate) as tar:
        tar.extractall(SCRIPT_DIR, filter="data")


NEOVIDE_URL = "https://github.com/neovide/neovide.git"
NEOVIDE_VERSION = "0.17.5"
def clone_neovide():
    status = run(["git", "clone", "--depth", "1", "--branch", NEOVIDE_VERSION, NEOVIDE_URL])
    if status.returncode != 0:
        raise BuildError("Failed to clone neovide")

RUST_SKIA_URL = "https://github.com/rust-skia/rust-skia.git"
def clone_rust_skia():
    rust_skia_version: str = read_package_from_lockfile("skia-safe")["version"]
    status = run(["git", "clone", "--depth", "1", "--branch", rust_skia_version, RUST_SKIA_URL])
    if status.returncode != 0:
        raise BuildError("Failed to clone rust-skia")

PATCH_DIR = SCRIPT_DIR / "patches"
NEOVIDE_DIR = SCRIPT_DIR / "neovide"
RUST_SKIA_DIR = SCRIPT_DIR / "rust-skia"
SKIA_DIR = RUST_SKIA_DIR / "skia-bindings" / "skia"

def android_build_dir() -> Path:
    return SCRIPT_DIR / f"android-build-{read_package_from_lockfile('android-build')['version']}"


def apply_patches():
    check(run(["patch", "-p1", "-d", str(android_build_dir()),
               "-i", str(PATCH_DIR / "android-build-freebsd.patch")]),
          "patch android-build")
    check(run(["git", "apply", str(PATCH_DIR / "rust-skia-freebsd-platform.patch")],
              cwd=RUST_SKIA_DIR),
          "patch rust-skia")


LINUX_CFG = 'target_os = "linux"'
LINUX_OR_FREEBSD_CFG = 'any(target_os = "linux", target_os = "freebsd")'

# Neovide's developer forgot that FreeBSD exists, rookie mistake.
# Luckily we can pretend to be Linux, and all is good.
# This is easier to do from the script, in case neovide source changes in the future.
def patch_neovide_target_os():
    files = list((NEOVIDE_DIR / "src").rglob("*.rs")) + [NEOVIDE_DIR / "build.rs"]
    total = 0
    for path in files:
        if not path.exists():
            continue
        text = path.read_text()
        new = (text.replace(LINUX_OR_FREEBSD_CFG, "\0")
                   .replace(LINUX_CFG, LINUX_OR_FREEBSD_CFG)
                   .replace("\0", LINUX_OR_FREEBSD_CFG))
        if new != text:
            path.write_text(new)
        total += new.count(LINUX_OR_FREEBSD_CFG)
    if total == 0:
        warn_ask(f"Found no '{LINUX_CFG}' conditions in neovide, weird.")
    print(f"Patched linux neovide conditions")


# This is not a patchfile because we need to specify the version, which only this script knows. Sadge.
def add_cargo_patch_section():
    cargo_toml = NEOVIDE_DIR / "Cargo.toml"
    text = cargo_toml.read_text()
    if "[patch.crates-io]" in text:
        if "# Local FreeBSD fixes" in text:
            return  # Already added by an earlier run.
        raise BuildError("neovide's Cargo.toml already has a [patch.crates-io] section???")
    text += (
        "\n# Local FreeBSD fixes\n"
        "[patch.crates-io]\n"
        'skia-safe = { path = "../rust-skia/skia-safe" }\n'
        'skia-bindings = { path = "../rust-skia/skia-bindings" }\n'
        f'android-build = {{ path = "../{android_build_dir().name}" }}\n'
    )
    cargo_toml.write_text(text)
    check(run(["cargo", "update", "-p", "skia-safe", "-p", "skia-bindings", "-p", "android-build"],
              cwd=NEOVIDE_DIR),
          "update Cargo.lock for the patched crates")


def checkout_skia():
    check(run(["git", "submodule", "update", "--init", "--depth", "1", "skia-bindings/skia"],
              cwd=RUST_SKIA_DIR),
          "check out the Skia submodule")


def sync_skia_deps():
    check(run(["python3", str(SCRIPT_DIR / "sync_skia_deps.py"), str(SKIA_DIR)]),
          "synchronize Skia's dependencies")


def build_neovide():
    env = dict(os.environ)
    # With SKIA_SOURCE_DIR set, rust-skia builds offline: it skips git-sync-deps (and fetch-gn), which would fail on FreeBSD. We manually obtain the dependencies necessary for the build.
    env["SKIA_SOURCE_DIR"] = str(SKIA_DIR)
    env["SKIA_GN_COMMAND"] = shutil.which("gn")
    env["SKIA_NINJA_COMMAND"] = shutil.which("ninja")
    check(run(["cargo", "build", "--release"], cwd=NEOVIDE_DIR, env=env), "build neovide")
    print(f"Built {NEOVIDE_DIR / 'target' / 'release' / 'neovide'}")


def build_outputs() -> List[Path]:
    # Everything this script downloads or creates, and nothing else.
    outputs = [NEOVIDE_DIR, RUST_SKIA_DIR]
    # android-build is only fetched after neovide is cloned, and its version comes from
    # neovide's Cargo.lock. Without the lockfile, android-build was never fetched, so this is fine.
    if (NEOVIDE_DIR / "Cargo.lock").is_file():
        android_build = android_build_dir()
        outputs += [android_build, android_build.with_name(android_build.name + ".crate")]
    return [p for p in outputs if p.exists() or p.is_symlink()]


def clean():
    outputs = build_outputs()
    if not outputs:
        print("Nothing to clean.")
        return
    for path in outputs:
        # Never touch anything outside SCRIPT_DIR's top level.
        if path.parent != SCRIPT_DIR:
            raise BuildError(f"Refusing to delete {path}: not directly inside {SCRIPT_DIR}")
        print(f"Removing {path}")
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()


def build():
    if build_outputs():
        raise BuildError("Earlier downloads found, run `build.py rebuild` to start over.")
    check_prerequisites()
    clone_neovide()
    fetch_android_build()
    clone_rust_skia()
    apply_patches()
    patch_neovide_target_os()
    add_cargo_patch_section()
    checkout_skia()
    sync_skia_deps()
    build_neovide()


USAGE = "Usage: build.py [clean | rebuild]"

def main() -> int:
    args = sys.argv[1:]
    try:
        if args == []:
            build()
        elif args == ["clean"]:
            clean()
        elif args == ["rebuild"]:
            clean()
            build()
        else:
            print(USAGE, file=sys.stderr)
            return 2
        return 0
    except BuildError as e:
        print(e, file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
