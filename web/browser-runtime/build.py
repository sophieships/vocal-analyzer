"""Build the pinned headless acoustic runtime and its static distribution."""

import argparse
import gzip
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOCK = json.loads((HERE / "runtime.lock.json").read_text())
EPOCH = LOCK["build"]["source_date_epoch"]
LICENSE_NAME = re.compile(r"licen[cs]e|copying|copyright|notice", re.IGNORECASE)
# Source files such as getcopyright.c match the name pattern but are not notices.
CODE_SUFFIXES = {".c", ".cc", ".cpp", ".h", ".hpp", ".py", ".js", ".ts", ".html", ".png"}


def run(*command, cwd=None, env=None):
    subprocess.run(command, cwd=cwd, env=env, check=True)


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def verify(path, expected):
    if sha256(path) != expected:
        raise ValueError(f"SHA-256 mismatch: {path}")


def fetch(spec, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        with urllib.request.urlopen(spec["url"]) as response, destination.open("wb") as output:
            shutil.copyfileobj(response, output)
    verify(destination, spec["sha256"])
    return destination


def extract(archive, destination):
    destination.mkdir(parents=True)
    with tarfile.open(archive) as source:
        source.extractall(destination, filter="data")
    return next(destination.iterdir())


def download(work):
    sources = work / "downloads"
    for name, spec in LOCK["sources"].items():
        if "url" in spec:
            fetch(spec, sources / f"{name}.tar")
    return sources


def prepare(work):
    sources = download(work)
    source = extract(sources / "parselmouth.tar", work / "source")
    binding = extract(sources / "pybind11.tar", work / "binding")
    shutil.rmtree(source / "pybind11")
    shutil.copytree(binding, source / "pybind11")
    for patch in LOCK["build"]["patches"]:
        path = HERE / patch["path"]
        verify(path, patch["sha256"])
        run("patch", "-p1", "--input", str(path), cwd=source)
    return source


def generated_flags(build_ninja, required):
    """Return the compile and link flags CMake generated, requiring flags on every compile.

    Pyodide-build rewrites CFLAGS/CXXFLAGS/LDFLAGS, so the requested values are not
    evidence of what the compiler received; the generated commands are.
    """
    lines = [line.strip() for line in build_ninja.splitlines()]
    compile_flags = sorted(
        {line.removeprefix("FLAGS = ") for line in lines if line.startswith("FLAGS = ")}
    )
    if not compile_flags:
        raise ValueError("Generated compiler command inventory has no FLAGS lines")
    for flags in compile_flags:
        missing = [flag for flag in required if flag not in flags]
        if missing:
            raise ValueError(f"Generated compiler commands lost required flags: {missing}")
    link_flags = sorted(
        {line.removeprefix("LINK_FLAGS = ") for line in lines if line.startswith("LINK_FLAGS = ")}
    )
    return compile_flags, link_flags


def host_platform():
    """Return the host OS, architecture and C library that the build depends on.

    The kernel release in platform.platform() is left out: it changes with system
    updates, is not a build input, and would make the build record differ between
    builds that compiled_key() treats as equal.
    """
    return [platform.system(), platform.machine(), *platform.libc_ver()]


def portable_record(record, work):
    """Serialize the build record with the work directory written as /build.

    The flags contain the work directory, both directly and inside the name that
    pyodide-build derives from the xbuildenv download URL. Publishing them would name
    the build machine's user and runner directories and make the runtime manifest hash
    depend on where the build ran. The wheel maps the same directory to /build through
    -ffile-prefix-map, so the record uses the same prefix. The xbuildenv directory is
    written under the name that installing the locked Pyodide version would give it.
    """
    text = json.dumps(record, indent=2) + "\n"
    installed = (work / "xbuildenv/xbuildenv").resolve().name
    replacements = {}
    for root in {work, work.resolve()}:
        replacements[str(root / "xbuildenv" / installed)] = (
            f"/build/xbuildenv/{LOCK['versions']['pyodide']}"
        )
        replacements[str(root)] = "/build"
    for machine_specific in sorted(replacements, key=len, reverse=True):
        text = text.replace(machine_specific, replacements[machine_specific])
    return text


def build(work, source):
    verify(HERE / LOCK["build"]["requirements"], LOCK["build"]["requirements_sha256"])
    for line in (HERE / LOCK["build"]["requirements"]).read_text().splitlines():
        if not line or line[0].isspace():
            continue
        requirement = line.removesuffix("\\").strip()
        name, version = requirement.split("==")
        if importlib.metadata.version(name) != version:
            raise ValueError(f"Install the locked build requirements: {requirement}")
    env = os.environ | {"PYODIDE_XBUILDENV_PATH": str(work / "xbuildenv")}
    run(
        "pyodide",
        "xbuildenv",
        "install",
        "--url",
        (work / "downloads/xbuildenv.tar").as_uri(),
        env=env,
    )
    sdk = extract(work / "downloads/emsdk.tar", work / "sdk")
    version = LOCK["versions"]["emscripten"]
    run(str(sdk / "emsdk"), "install", version)
    pyodide_root = next((work / "xbuildenv").glob("*/xbuildenv/pyodide-root"))
    for patch in sorted((pyodide_root / "emsdk/patches").glob("*.patch")):
        run("patch", "-p1", "--input", str(patch), cwd=sdk / "upstream/emscripten")
    run(str(sdk / "emsdk"), "activate", "--embedded", version)
    # Emsdk supplies platform-specific PATH and its Python/Node executables.
    activation = subprocess.check_output(
        ["bash", "-c", 'source "$1/emsdk_env.sh" >/dev/null 2>&1 && env -0', "bash", str(sdk)]
    )
    env.update(dict(entry.decode().split("=", 1) for entry in activation.split(b"\0") if entry))
    prefix_flags = shlex.join(
        f"-ffile-prefix-map={prefix}=/build" for prefix in sorted({str(work), str(work.resolve())})
    )
    release_flags = {
        language: LOCK["build"][key] + " -DNDEBUG " + prefix_flags
        for language, key in (("C", "cflags"), ("CXX", "cxxflags"))
    }
    cmake_args = [
        argument
        for argument in LOCK["build"]["cmake_args"]
        if not argument.startswith(("-DCMAKE_C_FLAGS_RELEASE=", "-DCMAKE_CXX_FLAGS_RELEASE="))
    ]
    cmake_args.extend(
        f"-DCMAKE_{language}_FLAGS_RELEASE={flags}" for language, flags in release_flags.items()
    )
    env.update(
        {
            "PYODIDE_XBUILDENV_PATH": str(work / "xbuildenv"),
            "SOURCE_DATE_EPOCH": str(EPOCH),
            "CFLAGS": LOCK["build"]["cflags"] + " " + prefix_flags,
            "CXXFLAGS": LOCK["build"]["cxxflags"] + " " + prefix_flags,
            "LDFLAGS": LOCK["build"]["ldflags"],
            "PARSELMOUTH_EXTRA_CMAKE_ARGS": shlex.join(cmake_args),
        }
    )
    run(
        "pyodide",
        "build",
        str(source),
        "--no-isolation",
        "--skip-emscripten-install",
        "--outdir",
        str(work / "wheel"),
        env=env,
    )
    ninja_files = list((source / "_skbuild").glob("*/cmake-build/build.ninja"))
    if len(ninja_files) != 1:
        raise ValueError("Expected one generated compiler command inventory")
    compile_flags, link_flags = generated_flags(
        ninja_files[0].read_text(), ("-fno-fast-math", "-ffp-contract=off", prefix_flags)
    )
    record = {
        "compile_flags": compile_flags,
        "link_flags": link_flags,
        "host": "-".join(host_platform()),
        "host_python": platform.python_version(),
        "compiler": subprocess.check_output(["emcc", "--version"], env=env, text=True),
        "build_environment": {
            key: env[key] for key in ("SOURCE_DATE_EPOCH", "PARSELMOUTH_EXTRA_CMAKE_ARGS")
        },
        "lock_sha256": sha256(HERE / "runtime.lock.json"),
        "wheel_sha256": sha256(next((work / "wheel").glob("*.whl"))),
    }
    (work / "build-record.json").write_text(portable_record(record, work))
    emscripten = sdk / "upstream/emscripten"
    for path in emscripten_licenses(emscripten):
        target = work / "emscripten-licenses" / path.relative_to(emscripten)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)


# Build outputs that depend only on compiled_key() inputs, relative to the work directory.
COMPILED = ("wheel", "build-record.json", "emscripten-licenses")


def compiled_key(work):
    """Hash every input of the COMPILED outputs.

    The lock pins every downloaded archive by SHA-256, and the compiler receives the
    work directory in -ffile-prefix-map and include paths, so the key covers the lock,
    the build tool pins, the patches, this script, the host and the work path.
    build-record.json writes the work directory as /build; the hash of this script
    in the key keeps a cache built by an earlier recording from being reused.
    """
    files = [HERE / "build.py", HERE / "runtime.lock.json", HERE / LOCK["build"]["requirements"]]
    files.extend(HERE / patch["path"] for patch in LOCK["build"]["patches"])
    inputs = {
        "files": {path.relative_to(HERE).as_posix(): sha256(path) for path in files},
        "host": host_platform(),
        "host_python": platform.python_version(),
        "work": str(work),
    }
    return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()


def compiled_files(root):
    return sorted(
        path.relative_to(root).as_posix()
        for name in COMPILED
        for path in ([root / name] if (root / name).is_file() else (root / name).rglob("*"))
        if path.is_file()
    )


def restore_compiled(work, cache, key):
    """Copy cached COMPILED outputs into work if the cache records this key.

    Returns False when the cache is empty or was built from other inputs. A file that
    differs from its recorded hash raises, since the cache content is then corrupt.
    """
    record_path = cache / "compiled-record.json"
    if not record_path.is_file():
        print(f"No compiled runtime in {cache}; building from source")
        return False
    record = json.loads(record_path.read_text())
    if record["key"] != key:
        print(
            f"Compiled runtime in {cache} has key {record['key']}, not {key}; building from source"
        )
        return False
    for name, digest in record["files"].items():
        verify(cache / name, digest)
    for name in record["files"]:
        (work / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cache / name, work / name)
    print(f"Restored compiled runtime {key} from {cache}")
    return True


def store_compiled(work, cache, key):
    shutil.rmtree(cache, ignore_errors=True)
    files = {}
    for name in compiled_files(work):
        (cache / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(work / name, cache / name)
        files[name] = sha256(cache / name)
    record = {"key": key, "files": files}
    (cache / "compiled-record.json").write_text(json.dumps(record, indent=2) + "\n")


def archive_sources(paths, destination):
    with (
        destination.open("wb") as output,
        gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=EPOCH) as compressed,
        tarfile.open(fileobj=compressed, mode="w") as archive,
    ):
        for path, name in sorted(paths, key=lambda pair: pair[1]):
            info = archive.gettarinfo(str(path), name)
            info.mtime = EPOCH
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mode = 0o644
            with path.open("rb") as file:
                archive.addfile(info, file)


def application_bundle(destination):
    # Shared scientific report import closure. Optional model weights live elsewhere.
    package = ROOT / "src/vocal_analyzer"
    paths = [package / "__init__.py", package / "pipeline.py"]
    for name in (
        "engine",
        "models",
        "summaries",
        "perception",
        "visualizations",
        "exercises",
        "realtime",
        "synthesis",
    ):
        paths.extend((package / name).rglob("*.py"))
        paths.extend((package / name).rglob("*.json"))
    native_adapters = {
        "native_inference.py",
        "_whisper_faster.py",
        "_whisper_mlx.py",
        "transcription.py",
    }
    paths = [
        path
        for path in paths
        if not (path.parent == package / "engine" and path.name in native_adapters)
    ]
    import platformdirs

    external = Path(platformdirs.__file__).parent
    entries = [
        (path, path.relative_to(package.parent).as_posix()) for path in paths if path.is_file()
    ]
    entries.extend(
        (path, path.relative_to(external.parent).as_posix()) for path in external.rglob("*.py")
    )
    entries.append((HERE / "browser_entry.py", "browser_entry.py"))
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, name in sorted(entries, key=lambda pair: pair[1]):
            info = zipfile.ZipInfo(name, (2025, 5, 29, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())


def is_license(name):
    path = PurePosixPath(name)
    return path.suffix.lower() not in CODE_SUFFIXES and LICENSE_NAME.search(path.name) is not None


def emscripten_licenses(emscripten):
    # Emscripten links musl, libc++ and compiler-rt from system/lib into the WASM.
    paths = [emscripten / "LICENSE"]
    paths.extend(
        p for p in (emscripten / "system/lib").rglob("*") if p.is_file() and is_license(p.name)
    )
    return paths


def collect_licenses(archives, emscripten, destination):
    """Copy license files from source archives, the Emscripten system libraries and
    the committed notices (libraries Pyodide links without a source archive, and
    Praat's bundled libraries whose notices live only in source headers)."""
    for source in archives:
        with tarfile.open(source) as archive:
            for entry in archive:
                if entry.isfile() and is_license(entry.name):
                    target = destination / source.stem / Path(*Path(entry.name).parts[1:])
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.extractfile(entry) as file:
                        target.write_bytes(file.read())
    for path in emscripten_licenses(emscripten):
        target = destination / "emscripten" / path.relative_to(emscripten)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    shutil.copytree(HERE / "licenses", destination, dirs_exist_ok=True)


def verify_notices(output):
    """Require a license file and a NOTICES.md reference for every shipped component."""
    build_tools = {
        line.split("==")[0].replace("-", "_")
        for line in (HERE / LOCK["build"]["requirements"]).read_text().splitlines()
    }
    uncovered = sorted(set(LOCK["versions"]) - set(LOCK["notices"]) - build_tools)
    if uncovered:
        raise ValueError(f"Components without license notices: {', '.join(uncovered)}")
    notices = (output / "NOTICES.md").read_text()
    for component, paths in LOCK["notices"].items():
        for path in paths:
            if not (output / "LICENSES" / path).is_file():
                raise ValueError(f"License file missing for {component}: LICENSES/{path}")
            if f"LICENSES/{path}" not in notices:
                raise ValueError(f"NOTICES.md does not reference LICENSES/{path}")


def metadata(path, base):
    result = {
        "path": path.relative_to(base).as_posix(),
        "sha256": sha256(path),
        "size_bytes": path.stat().st_size,
    }
    if path.suffix in {".whl", ".zip"}:
        with zipfile.ZipFile(path) as archive:
            result["uncompressed_size_bytes"] = sum(item.file_size for item in archive.infolist())
    return result


# The Pyodide core files a browser loads: pyodide.mjs imports pyodide.asm.js and
# fetches the rest. The release also contains the Node command-line launchers
# (python, python.bat, python.exe, python_cli_entry.mjs), TypeScript declarations,
# package.json and the classic-script loader pyodide.js, which no page loads.
PYODIDE_FILES = (
    "pyodide.mjs",
    "pyodide.asm.js",
    "pyodide.asm.wasm",
    "python_stdlib.zip",
    "pyodide-lock.json",
)


def copy_pyodide(runtime, destination):
    missing = [name for name in PYODIDE_FILES if not (runtime / name).is_file()]
    if missing:
        raise ValueError(f"Pyodide core release is missing {', '.join(missing)}")
    destination.mkdir(parents=True)
    for name in PYODIDE_FILES:
        shutil.copyfile(runtime / name, destination / name)


def synthesis_wheel(destination):
    """Copy the pinned NumPy-only klattwerk render wheel, which the worker installs on the
    first synthesis request. The wheel is vendored because its release is private (D-056)."""
    spec = LOCK["synthesis"]
    source = HERE / spec["path"]
    verify(source, spec["sha256"])
    destination.mkdir(parents=True)
    shutil.copyfile(source, destination / source.name)
    return destination / source.name


def package(work, wheel, output):
    record = json.loads((work / "build-record.json").read_text())
    verify(wheel, record["wheel_sha256"])
    output.mkdir(parents=True)
    copy_pyodide(extract(work / "downloads/pyodide_core.tar", work / "runtime"), output / "pyodide")
    runtime_lock = json.loads((output / "pyodide/pyodide-lock.json").read_text())
    numpy = LOCK["sources"]["numpy"]
    if runtime_lock["packages"]["numpy"] != numpy:
        raise ValueError("Pyodide NumPy lock differs from runtime.lock.json")
    fetch(
        numpy
        | {
            "url": f"https://cdn.jsdelivr.net/pyodide/v{LOCK['versions']['pyodide']}/full/{numpy['file_name']}"
        },
        output / "pyodide" / numpy["file_name"],
    )
    if not wheel.name.endswith(LOCK["abi"] + ".whl"):
        raise ValueError(f"Wheel has the wrong ABI: {wheel.name}")
    with (
        zipfile.ZipFile(wheel) as original,
        zipfile.ZipFile(output / wheel.name, "w") as normalized,
    ):
        for entry in sorted(original.infolist(), key=lambda item: item.filename):
            entry.date_time = (2025, 5, 29, 0, 0, 0)
            entry.compress_type = zipfile.ZIP_DEFLATED
            normalized.writestr(entry, original.read(entry.filename), compresslevel=9)
    application_bundle(output / "application.zip")
    synthesis = synthesis_wheel(output / "synthesis")
    sources = [
        (p, "upstream/" + p.name)
        for p in (work / "downloads").iterdir()
        if p.is_file() and p.stem not in {"pyodide_core", "xbuildenv"}
    ]
    sources.extend(
        (p, "recipe/" + p.relative_to(HERE).as_posix())
        for p in HERE.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    )
    sources.extend(
        (p, "application/" + p.relative_to(ROOT).as_posix())
        for p in (ROOT / "src/vocal_analyzer").rglob("*")
        if p.is_file() and p.suffix in {".py", ".json"}
    )
    sources.append((ROOT / "pyproject.toml", "application/pyproject.toml"))
    archive_sources(sources, output / "corresponding-source.tar.gz")
    shutil.copyfile(HERE / "NOTICES.md", output / "NOTICES.md")
    shutil.copyfile(HERE / "runtime.lock.json", output / "runtime.lock.json")
    shutil.copyfile(work / "build-record.json", output / "build-record.json")
    collect_licenses(
        sorted((work / "downloads").glob("*.tar")),
        work / "emscripten-licenses",
        output / "LICENSES",
    )
    verify_notices(output)
    manifest = {
        "schema_version": 1,
        "runtime_id": LOCK["runtime_id"],
        "versions": LOCK["versions"],
        "pyodide": {
            "index_url": "pyodide/",
            "files": [
                metadata(p, output) for p in sorted((output / "pyodide").rglob("*")) if p.is_file()
            ],
        },
        "parselmouth": metadata(output / wheel.name, output),
        "application": metadata(output / "application.zip", output)
        | {
            "worker_protocol_version": 1,
            "source_revision": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
            ).strip(),
        },
        "synthesis": metadata(synthesis, output),
        "source": metadata(output / "corresponding-source.tar.gz", output),
        "build_record": metadata(output / "build-record.json", output),
        "required_capabilities": ["webassembly", "worker"],
        "licenses": [
            {
                "title": "Combined runtime: GNU GPL-3.0-or-later",
                "url": "https://www.gnu.org/licenses/gpl-3.0.html",
            },
            {
                "title": "Praat: GNU GPL-2.0-or-later",
                "url": "https://www.gnu.org/licenses/old-licenses/gpl-2.0.html",
            },
            {
                "title": "Pyodide: MPL-2.0",
                "url": "https://github.com/pyodide/pyodide/blob/0.29.5/LICENSE",
            },
            {
                "title": "CPython: PSF License",
                "url": "https://github.com/python/cpython/blob/v3.13.2/LICENSE",
            },
            {
                "title": "NumPy: BSD-3-Clause",
                "url": "https://github.com/numpy/numpy/blob/v2.2.5/LICENSE.txt",
            },
            {
                "title": "klattwerk: MIT",
                "url": "https://opensource.org/license/mit",
            },
            {
                "title": "Emscripten: MIT or NCSA",
                "url": "https://github.com/emscripten-core/emscripten/blob/4.0.9/LICENSE",
            },
        ],
    }
    package_hash = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
    manifest["runtime_id"] = f"{LOCK['runtime_id']}-{package_hash}"
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    records = [metadata(path, output) for path in sorted(output.rglob("*")) if path.is_file()]
    (output / "SHA256SUMS").write_text("".join(f"{r['sha256']}  {r['path']}\n" for r in records))


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("work", type=Path, help="New build directory outside the checkout")
    parser.add_argument(
        "--package-wheel",
        type=Path,
        help="Package a wheel from an earlier build in this work directory",
    )
    parser.add_argument(
        "--compiled-cache",
        type=Path,
        help="Reuse the compiled runtime from this directory when its key matches, "
        "otherwise build from source and store the compiled runtime there",
    )
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Build from source even when --compiled-cache matches, then replace the cache",
    )
    parser.add_argument(
        "--print-compiled-key",
        action="store_true",
        help="Print the key of the compiled runtime for this work directory and exit",
    )
    args = parser.parse_args()
    work = args.work.absolute()
    if args.print_compiled_key:
        print(compiled_key(work))
        return
    if args.package_wheel:
        wheel = args.package_wheel.resolve()
    else:
        cache = args.compiled_cache and args.compiled_cache.absolute()
        key = compiled_key(work)
        if cache and not args.clean and restore_compiled(work, cache, key):
            download(work)
        else:
            source = prepare(work)
            build(work, source)
            if cache:
                store_compiled(work, cache, key)
        (wheel,) = (work / "wheel").glob("*.whl")
    package(work, wheel, work / "distribution")


if __name__ == "__main__":
    main()
