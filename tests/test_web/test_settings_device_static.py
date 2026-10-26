"""Behaviour coverage for the browser build's storage controls in Settings (settings-device.ts).

These tests boot settings.ts under jsdom with a stubbed application and its
browser storage operations, click every storage, backup, package and
stray-file control, then read the resulting controls and status lines.
"""

from __future__ import annotations

import pytest

from tests.test_web.settings_harness import render_settings

pytestmark = pytest.mark.xdist_group(name="settings_dom")

_TRANSCRIPTION_NONE = {"transcription": {"faster_whisper": False, "mlx": False}}

_DOM_SCENARIOS = {
    "native": {
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
    },
    # Browser build with its storage operations: every storage, backup and
    # package control is clicked; the browser grants persistent storage.
    "browser_device": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
        "device": {"grant": True},
    },
    # The same, with an unsaved Settings edit (full timeline zoom) when the backup is imported.
    "browser_device_import_dirty": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
        "device": {"grant": True, "edit_before_import": True},
    },
    # The same, with a backup chosen while this browser's storage is still opening.
    "browser_device_opens_late": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
        "device": {"grant": True, "opens_late": True},
    },
    # The same, with a file that is not a backup.
    "browser_device_import_fails": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
        "device": {"grant": True, "import_fails": True},
    },
    # The same, where the preferences cannot be read after the import.
    "browser_device_prefs_unreadable": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
        "device": {"grant": True, "prefs_read_fails": True},
    },
    # The same, but the browser refuses persistent storage.
    "browser_device_denied": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
        "device": {"grant": False},
    },
}


@pytest.fixture(scope="module")
def settings_device() -> dict[str, dict]:
    """Render every storage scenario in one node process, keyed by name."""
    return render_settings(_DOM_SCENARIOS)


def test_native_settings_hides_browser_storage_controls(settings_device: dict[str, dict]) -> None:
    assert settings_device["native"]["browserSectionsHidden"] is True
    assert settings_device["browser_device"]["browserSectionsHidden"] is False
    assert settings_device["browser_device"]["nativeSectionsHidden"] is True


def test_browser_settings_reports_storage_use_and_the_persistence_answer(
    settings_device: dict[str, dict],
) -> None:
    granted = settings_device["browser_device"]
    initial = granted["device"]["initial"]
    assert initial["usage"] == "Using 42 MB of the 1.2 GB this browser allows for this site."
    assert "not persistent yet" in initial["persistence"]
    assert "will not delete your recordings" in granted["device"]["persistence"]
    assert granted["device"]["persistButtonHidden"] is True
    assert granted["deviceLog"]["usageRequests"][:2] == [False, True]
    denied = settings_device["browser_device_denied"]["device"]
    assert "did not grant persistent storage" in denied["persistence"]
    assert denied["persistButtonHidden"] is False


def test_browser_settings_exports_and_imports_backups(settings_device: dict[str, dict]) -> None:
    rendered = settings_device["browser_device"]
    downloads = rendered["device"]["exportDownloads"]
    assert len(downloads) == 1 and downloads[0].startswith("vocal-analyzer-backup-")
    assert downloads[0].endswith(".vab")
    assert rendered["device"]["exportStatus"].startswith("Backup downloaded (12 bytes).")
    assert rendered["deviceLog"]["imported"] == ["old-phone.vab"]
    assert rendered["device"]["importStatus"].startswith(
        "Imported 2 recordings. Skipped 1 recording already on this device or deleted here"
    )


def test_browser_settings_imports_a_backup_chosen_before_storage_opens(
    settings_device: dict[str, dict],
) -> None:
    """A backup chosen while storage is still opening is imported once it opens (#642)."""
    rendered = settings_device["browser_device_opens_late"]["device"]
    assert rendered["beforeOpen"] == {"status": "Importing old-phone.vab…", "imported": []}
    assert rendered["afterOpen"]["imported"] == ["old-phone.vab"]
    assert rendered["afterOpen"]["status"].startswith("Imported 2 recordings.")


def test_browser_settings_shows_why_an_import_failed(settings_device: dict[str, dict]) -> None:
    failed = settings_device["browser_device_import_fails"]
    assert failed["device"]["importStatus"] == "Import failed: the file is not a backup"
    assert failed["deviceLog"]["imported"] == []
    unreadable = settings_device["browser_device_prefs_unreadable"]["device"]["importStatus"]
    assert unreadable.startswith("Imported 2 recordings.")
    assert unreadable.endswith(
        "The imported preferences could not be read (preferences are locked); "
        "reload the page to apply them."
    )


def test_browser_settings_applies_imported_preferences_without_a_page_reload(
    settings_device: dict[str, dict],
) -> None:
    """The backup import wrote a VTL resonance unit to storage. Settings reads preferences
    again through the shared store, so every surface and the Settings form show it."""
    rendered = settings_device["browser_device"]
    after_import = rendered["device"]["afterImport"]
    assert after_import["preferenceReads"] == 1
    assert after_import["sharedResonanceUnit"] == "vtl_cm"
    assert after_import["shownResonanceUnit"] == "vtl_cm"
    assert "Unsaved Settings changes" not in rendered["device"]["importStatus"]


def test_browser_settings_applies_imported_gender_coding_without_a_page_reload(
    settings_device: dict[str, dict],
) -> None:
    """The backup import turned gender coding off in the stored config. The shared
    gender-coding resolver, which other surfaces read, and the Settings switch follow it."""
    after_import = settings_device["browser_device"]["device"]["afterImport"]
    assert after_import["sharedGenderDefault"] is False
    assert after_import["genderSwitch"] == "false"


def test_browser_settings_import_replaces_unsaved_edits_and_says_so(
    settings_device: dict[str, dict],
) -> None:
    """An unsaved edit (full timeline zoom) is replaced by the preferences after the import,
    the import status says so, and a Save afterwards does not write the old edit back."""
    rendered = settings_device["browser_device_import_dirty"]
    after_import = rendered["device"]["afterImport"]
    assert after_import["shownResonanceUnit"] == "vtl_cm"
    assert after_import["shownTimelineZoom"] == "phrase"
    assert rendered["device"]["importStatus"].endswith(
        "Unsaved Settings changes were replaced by the preferences on this device after the import."
    )
    assert all(
        patch.get("display", {}).get("default_timeline_zoom") != "full"
        for patch in after_import["patchesFromSave"]
    )
    assert rendered["saveDisabled"] is True


def test_browser_settings_lists_packages_with_size_links_and_removal(
    settings_device: dict[str, dict],
) -> None:
    device = settings_device["browser_device"]["device"]
    initial = device["initial"]
    assert initial["packageTitles"] == ["Analysis runtime", "Model package speaker (version 2)"]
    assert initial["packageStatus"][0] == (
        "Installed · 11 MB download · 25 MB of files on this device"
    )
    assert initial["runtimeHelp"].endswith(
        "Removing the analysis runtime frees 25 MB. "
        "It downloads again the next time you analyze a recording."
    )
    assert "frees 26 MB" in initial["modelHelp"]
    assert initial["runtimeLinks"] == [
        ["Source code and licenses", "http://localhost/sources.html"],
        ["Notices", "http://localhost/runtime/NOTICES.md"],
    ]
    # Removal while an analysis or live recording holds the runtime says what is using it.
    assert device["inUseStatus"] == (
        "This package is in use by an analysis, a live recording or a download in this tab "
        "or another Vocal Analyzer tab. Remove it after that finishes."
    )
    assert "It is not downloaded yet" in device["afterRemoval"]["runtimeHelp"]
    assert device["afterRemoval"]["runtimeInstallVisible"] is True
    # This release publishes no model packages, so an installed one can only be removed.
    assert device["modelButtons"] == ["Remove package"]
    assert device["modelEntryPresent"] is False
    assert settings_device["browser_device"]["deviceLog"]["removedPackages"] == [
        "runtime-1",
        "runtime-1",
        "speaker@2",
    ]


def test_browser_settings_downloads_unindexed_files_and_deletes_only_after_confirmation(
    settings_device: dict[str, dict],
) -> None:
    rendered = settings_device["browser_device"]
    device = rendered["device"]
    assert device["initial"]["unindexedHidden"] is False
    assert device["initial"]["unindexedText"].startswith("2 stored files have no entry")
    assert device["unindexedDownloads"] == [
        "vocal-analyzer-file-file-a.wav",
        "vocal-analyzer-file-file-b.ogg",
    ]
    assert device["unindexedStatus"] == "Downloaded 2 files."
    assert device["confirms"][0] == {
        "title": "Delete 2 stored files?",
        "body": "Files you have not downloaded cannot be recovered.",
        "buttons": ["Keep it", "Delete 2 stored files"],
        "focused": "Keep it",
    }
    assert device["removedAfterDeclining"] == []
    assert rendered["deviceLog"]["removedFiles"] == ["file-a", "file-b"]
    assert device["unindexedHiddenAfterDelete"] is True
