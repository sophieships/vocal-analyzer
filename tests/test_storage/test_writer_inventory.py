"""Every filesystem write outside ``storage/`` is inventoried (ADR 0003 point 2).

ADR 0003 makes ``storage/`` the only owner of the bytes under the data and config
directories. Import contracts cannot enforce that, because any module can open a
file, so this test lists every module outside ``storage/`` that writes to the
filesystem and fails when the code and the lists below disagree.

Detection: a static scan with ``ast`` of every ``.py`` file under
``src/vocal_analyzer`` except ``storage/``. A *write site* is one call of a
filesystem-changing operation, keyed by module, enclosing function (qualified
name) and operation; calls of one operation in one function are counted. The
operations are the storage helpers (``atomic_write_text``, ``locked_file``,
``mkdir_durable``, ``move_aside_unparseable``), ``open``/``os.fdopen``/``wave.open``
and the other module openers with a mode containing ``w``, ``a``, ``x`` or ``+``,
the ``Path`` methods ``write_text``, ``write_bytes``, ``mkdir``, ``touch``,
``rename``, ``unlink``, ``rmdir``, ``symlink_to``, ``hardlink_to`` and ``replace``
with one argument (``str.replace`` takes two), and ``os.replace``, ``os.rename``,
``os.remove``, ``os.unlink``, ``os.makedirs``, ``os.mkdir``, ``os.rmdir``,
``shutil.move``, ``shutil.copy``, ``shutil.copy2``, ``shutil.copyfile``,
``shutil.copytree`` and ``shutil.rmtree``.

Whether a site's path lies under the data or config directory cannot be read
from the syntax (a path often arrives as a parameter), so each site is
classified by hand into one of two lists: ``WRITERS_UNDER_DATA_DIR``, each with
its planned move into ``storage/``, and ``WRITES_ELSEWHERE``, each with where it
writes. The test fails on a site in neither list (classify it; a new writer under
the data directory belongs in ``storage/`` instead) and on a listed site the scan
no longer finds (delete the entry), so ``WRITERS_UNDER_DATA_DIR`` only shrinks.
"""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

PACKAGE = Path(__file__).parents[2] / "src" / "vocal_analyzer"

# (module, function, operation) -> (count, planned move into storage/)
WRITERS_UNDER_DATA_DIR: dict[tuple[str, str, str], tuple[int, str]] = {
    ("web/practice_records.py", "_locked", "locked_file"): (
        1,
        "practice records move to the #958 practice.db store",
    ),
    ("web/practice_records.py", "_persist_entries", "atomic_write_text"): (
        1,
        "practice records move to the #958 practice.db store",
    ),
    ("web/practice_records.py", "delete_practice_record", "atomic_write_text"): (
        1,
        "practice records move to the #958 practice.db store",
    ),
    ("web/preferences.py", "save_preferences", "atomic_write_text"): (
        1,
        "the preferences writer moves into storage/",
    ),
    ("web/preferences_patch.py", "persist_preferences_patch", "locked_file"): (
        1,
        "the preferences writer moves into storage/",
    ),
    ("web/preferences_patch.py", "persist_preferences_patch", "move_aside_unparseable"): (
        1,
        "the preferences writer moves into storage/",
    ),
    ("config.py", "save_config", "atomic_write_text"): (
        1,
        "config.py (was cli/config.py until #1044): the config writer moves into storage/",
    ),
    ("config.py", "save_config", "mkdir"): (
        1,
        "config.py (was cli/config.py until #1044): the config writer moves into storage/",
    ),
    ("config.py", "persist_config_update", "locked_file"): (
        1,
        "config.py (was cli/config.py until #1044): the config writer moves into storage/",
    ),
    ("goal_settlement.py", "settle_unchosen_goal_profile", "locked_file"): (
        1,
        "the one-time goal settlement writes config.toml; it moves into storage/ with save_config",
    ),
    ("cli/migrate_cmd.py", "migrate_storage", "mkdir"): (
        1,
        "migrate moves into storage/legacy_history.py",
    ),
    ("cli/migrate_cmd.py", "migrate_storage", "write_text"): (
        2,
        "migrate moves into storage/legacy_history.py",
    ),
    ("cli/migrate_cmd.py", "migrate_storage", "replace"): (
        3,
        "migrate moves into storage/legacy_history.py",
    ),
    ("cli/migrate_cmd.py", "migrate_storage", "shutil.rmtree"): (
        3,
        "migrate moves into storage/legacy_history.py",
    ),
    ("cli/migrate_cmd.py", "_unlink_job_db_files", "unlink"): (
        1,
        "migrate moves into storage/legacy_history.py",
    ),
    ("cli/migrate_cmd.py", "_backup_job_db_files", "unlink"): (
        1,
        "migrate moves into storage/legacy_history.py",
    ),
    ("cli/migrate_cmd.py", "_backup_job_db_files", "replace"): (
        1,
        "migrate moves into storage/legacy_history.py",
    ),
    ("cli/migrate_cmd.py", "_restore_job_db_files", "unlink"): (
        1,
        "migrate moves into storage/legacy_history.py",
    ),
    ("cli/migrate_cmd.py", "_restore_job_db_files", "replace"): (
        1,
        "migrate moves into storage/legacy_history.py",
    ),
    ("cli/migrate_cmd.py", "_drop_job_db_backups", "unlink"): (
        1,
        "migrate moves into storage/legacy_history.py",
    ),
    ("web/uploads.py", "save_bounded_upload", "open"): (
        1,
        "uploads write into the job store's staging path (jobs_api passes a job's audio path)",
    ),
    ("web/sessions_api.py", "rerun_session", "shutil.copy2"): (
        1,
        "copying a session's audio into a rerun job moves into the job store",
    ),
    ("web/analysis_runtime.py", "submit_analysis_job_from_audio", "locked_file"): (
        1,
        "the take-finalization lock under the data root moves into the job store",
    ),
    ("web/analysis_runtime.py", "submit_analysis_job_from_audio", "shutil.move"): (
        1,
        "moving a finished take into its job directory moves into the job store",
    ),
    ("web/analysis_runtime.py", "submit_analysis_job_from_audio", "shutil.copy2"): (
        1,
        "copying a finished take into its job directory moves into the job store",
    ),
    ("cli/analyze_cmd.py", "analyze", "shutil.copyfile"): (
        1,
        "copying the analysed audio into its job directory moves into the job store",
    ),
}

# (module, function, operation) -> (count, where it writes)
WRITES_ELSEWHERE: dict[tuple[str, str, str], tuple[int, str]] = {
    ("cli/analyze_cmd.py", "analyze", "write_text"): (
        2,
        "the Markdown or HTML report at --output or beside the input audio",
    ),
    ("engine/alignment.py", "MontrealForcedAlignerBackend.align", "mkdir"): (
        2,
        "the MFA corpus inside a TemporaryDirectory",
    ),
    ("engine/alignment.py", "MontrealForcedAlignerBackend.align", "shutil.copy2"): (
        1,
        "the MFA corpus inside a TemporaryDirectory",
    ),
    ("engine/alignment.py", "MontrealForcedAlignerBackend.align", "write_text"): (
        1,
        "the MFA corpus inside a TemporaryDirectory",
    ),
    ("realtime/recorder.py", "PcmRecorder.__init__", "mkdir"): (
        1,
        "the recorder's temporary directory",
    ),
    ("realtime/recorder.py", "PcmRecorder.__init__", "open"): (
        1,
        "the raw PCM file from tempfile.mkstemp",
    ),
    ("realtime/recorder.py", "PcmRecorder.finalize_wav", "mkdir"): (
        1,
        "the finished WAV beside the raw PCM file (realtime_api passes no destination)",
    ),
    ("realtime/recorder.py", "PcmRecorder.finalize_wav", "open"): (
        1,
        "the finished WAV beside the raw PCM file (realtime_api passes no destination)",
    ),
    ("realtime/recorder.py", "PcmRecorder._safe_unlink", "unlink"): (
        1,
        "the recorder's own temporary files",
    ),
    ("web/references_api.py", "create_reference", "rmdir"): (
        1,
        "the per-upload directory under the temporary upload directory",
    ),
    ("web/uploads.py", "remove_upload_dir", "rmdir"): (
        1,
        "the temporary upload directory from tempfile.mkdtemp",
    ),
    ("web/uploads.py", "safe_unlink", "unlink"): (
        1,
        "files in the temporary upload directory",
    ),
}

_STORAGE_HELPERS = {"atomic_write_text", "locked_file", "mkdir_durable", "move_aside_unparseable"}
_PATH_METHODS = {
    "write_text",
    "write_bytes",
    "mkdir",
    "touch",
    "rename",
    "unlink",
    "rmdir",
    "symlink_to",
    "hardlink_to",
}
_MODULE_FUNCTIONS = {
    "os": {"replace", "rename", "remove", "unlink", "makedirs", "mkdir", "rmdir"},
    "shutil": {"move", "copy", "copy2", "copyfile", "copytree", "rmtree"},
}
# Modules whose open() takes the path first and the mode second.
_MODULE_OPENERS = {"builtins", "bz2", "codecs", "gzip", "io", "lzma", "wave"}
_WRITE_MODE_CHARACTERS = set("wax+")


def _opens_for_writing(call: ast.Call, mode_position: int) -> bool:
    mode: object = "r"
    if len(call.args) > mode_position and isinstance(call.args[mode_position], ast.Constant):
        mode = call.args[mode_position].value
    for keyword in call.keywords:
        if keyword.arg == "mode" and isinstance(keyword.value, ast.Constant):
            mode = keyword.value.value
    return isinstance(mode, str) and bool(_WRITE_MODE_CHARACTERS & set(mode))


def _operation(call: ast.Call) -> str | None:
    """Name the filesystem write ``call`` performs, or None when it performs none."""
    function = call.func
    if isinstance(function, ast.Name):
        if function.id in _STORAGE_HELPERS:
            return function.id
        if function.id == "open" and _opens_for_writing(call, 1):
            return "open"
        return None
    if not isinstance(function, ast.Attribute):
        return None
    owner = function.value.id if isinstance(function.value, ast.Name) else None
    name = function.attr
    if name in _STORAGE_HELPERS:
        return name
    if owner in _MODULE_FUNCTIONS:
        if name in _MODULE_FUNCTIONS[owner]:
            return f"{owner}.{name}"
        if owner == "os" and name == "fdopen" and _opens_for_writing(call, 1):
            return "open"
        return None
    if name == "open":
        mode_position = 1 if owner in _MODULE_OPENERS else 0
        return "open" if _opens_for_writing(call, mode_position) else None
    if name in _PATH_METHODS:
        return name
    if name == "replace" and len(call.args) == 1 and not call.keywords:
        return "replace"
    return None


class _WriteSites(ast.NodeVisitor):
    def __init__(self, module: str) -> None:
        self.module = module
        self.scope: list[str] = []
        self.sites: Counter[tuple[str, str, str]] = Counter()

    def _visit_scope(self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> None:
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_scope(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_scope(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._visit_scope(node)

    def visit_Call(self, node: ast.Call) -> None:
        operation = _operation(node)
        if operation is not None:
            self.sites[(self.module, ".".join(self.scope) or "<module>", operation)] += 1
        self.generic_visit(node)


def _write_sites(module: str, source: str) -> Counter[tuple[str, str, str]]:
    visitor = _WriteSites(module)
    visitor.visit(ast.parse(source))
    return visitor.sites


def _package_write_sites() -> Counter[tuple[str, str, str]]:
    sites: Counter[tuple[str, str, str]] = Counter()
    for path in sorted(PACKAGE.rglob("*.py")):
        module = path.relative_to(PACKAGE).as_posix()
        if module.startswith("storage/"):
            continue
        sites.update(_write_sites(module, path.read_text()))
    return sites


def _listed(*tables: dict[tuple[str, str, str], tuple[int, str]]) -> Counter[tuple[str, str, str]]:
    return Counter({site: count for table in tables for site, (count, _) in table.items()})


def test_no_write_site_outside_storage_is_unclassified() -> None:
    unclassified = _package_write_sites() - _listed(WRITERS_UNDER_DATA_DIR, WRITES_ELSEWHERE)

    assert unclassified == Counter(), (
        "New filesystem writes outside storage/. A write under the data or config "
        "directory belongs in storage/ (ADR 0003 point 2); a write elsewhere goes in "
        "WRITES_ELSEWHERE with where it writes."
    )


def test_every_listed_write_site_still_exists() -> None:
    stale = _listed(WRITERS_UNDER_DATA_DIR, WRITES_ELSEWHERE) - _package_write_sites()

    assert stale == Counter(), "Listed write sites the scan no longer finds; delete them."


def test_the_lists_do_not_overlap() -> None:
    assert set(WRITERS_UNDER_DATA_DIR) & set(WRITES_ELSEWHERE) == set()


def test_the_scan_recognises_each_write_operation() -> None:
    source = """
import os, shutil, wave
from vocal_analyzer.storage.atomic import atomic_write_text, locked_file

def writes(path, text):
    atomic_write_text(path, text)
    with locked_file(path):
        pass
    open(path, "w")
    open(path, mode="ab")
    path.open("x")
    wave.open(str(path), "wb")
    os.fdopen(3, "r+b")
    path.write_text(text)
    path.mkdir(parents=True)
    path.rename(path)
    path.replace(path)
    path.unlink()
    os.replace(path, path)
    shutil.copy2(path, path)
    shutil.rmtree(path)

class Reader:
    def reads(self, path, text):
        open(path)
        path.open("rb")
        wave.open(str(path), "rb")
        text.replace("a", "b")
        os.path.join(path, text)
        shutil.which("mfa")
"""

    assert _write_sites("example.py", source) == Counter(
        {
            ("example.py", "writes", "atomic_write_text"): 1,
            ("example.py", "writes", "locked_file"): 1,
            ("example.py", "writes", "open"): 5,
            ("example.py", "writes", "write_text"): 1,
            ("example.py", "writes", "mkdir"): 1,
            ("example.py", "writes", "rename"): 1,
            ("example.py", "writes", "replace"): 1,
            ("example.py", "writes", "unlink"): 1,
            ("example.py", "writes", "os.replace"): 1,
            ("example.py", "writes", "shutil.copy2"): 1,
            ("example.py", "writes", "shutil.rmtree"): 1,
        }
    )
