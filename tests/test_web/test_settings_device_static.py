"""Behavior coverage for the browser build's storage controls in Settings (settings-device.ts).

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
    # The same, where the preferences cannot be read after the restore.
    "browser_device_prefs_unreadable": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
        "device": {"grant": True, "prefs_read_fails": True},
    },
    # The same, with the release's speaker model installed beforehand.
    "browser_device_speaker_installed": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
        "device": {"grant": True, "speaker_installed": True},
    },
    # The same, where an analysis or the update at startup installs the runtime after its removal.
    "browser_device_download_elsewhere": {
        "environment": "browser",
        "capabilities": _TRANSCRIPTION_NONE,
        "whisper_backend": "auto",
        "device": {"grant": True, "download_elsewhere": True},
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


def test_browser_settings_exports_and_restores_backups(settings_device: dict[str, dict]) -> None:
    rendered = settings_device["browser_device"]
    downloads = rendered["device"]["exportDownloads"]
    assert len(downloads) == 1 and downloads[0].startswith("vocal-analyzer-backup-")
    assert downloads[0].endswith(".vab")
    assert rendered["device"]["exportStatus"].startswith("Backup downloaded (12 bytes).")
    assert rendered["deviceLog"]["imported"] == ["old-phone.vab"]
    assert rendered["device"]["importStatus"] == (
        "Restored 2 recordings and 1 practice record. "
        "Replaced your display choices and your pitch range."
    )


def test_browser_settings_names_what_a_restore_adds_and_replaces_before_it_writes(
    settings_device: dict[str, dict],
) -> None:
    """SETTINGS.md, "Confirm sheet, then undo": the sheet comes from a dry run, and Cancel
    restores nothing."""
    device = settings_device["browser_device"]["device"]
    sheet = {
        "title": "Restore this backup?",
        "body": "Adds 2 recordings and 1 practice record. "
        "Skips 1 recording already on this device or deleted here. "
        "Replaces these with the backup's: your display choices and your pitch range. "
        "Undo takes it back right after.",
        "buttons": ["Cancel", "Restore"],
        "focused": "Cancel",
    }
    assert device["restoreSheets"] == [sheet, sheet]
    assert device["statusUnderSheet"] == ""
    assert device["declinedStatus"] == "Nothing was restored."
    assert device["restoredAfterDeclining"] == []


def test_browser_settings_undoes_a_restore_from_the_undo_bar(
    settings_device: dict[str, dict],
) -> None:
    """Undo removes what the restore added, puts back the preferences, and names the
    setting it kept because it changed after the restore."""
    rendered = settings_device["browser_device"]
    device = rendered["device"]
    assert device["undoBar"] == "Restored old-phone.vab"
    assert rendered["deviceLog"]["undone"] == ["old-phone.vab"]
    assert device["undoStatus"] == (
        "Undid the restore. Removed 2 recordings and 1 practice record. "
        "Put back your display choices. Kept your pitch range, changed after the restore."
    )
    assert device["afterUndo"]["preferenceReads"] == 1
    assert device["afterUndo"]["sharedResonanceUnit"] == "dispersion_hz"
    assert device["afterUndo"]["shownResonanceUnit"] == "Hz"


def test_browser_settings_restores_a_backup_chosen_before_storage_opens(
    settings_device: dict[str, dict],
) -> None:
    """A backup chosen while storage is still opening is checked once it opens (#642)."""
    rendered = settings_device["browser_device_opens_late"]["device"]
    assert rendered["beforeOpen"] == {"status": "Checking old-phone.vab…", "imported": []}
    assert rendered["afterOpen"]["imported"] == ["old-phone.vab"]
    assert rendered["afterOpen"]["status"].startswith("Restored 2 recordings")


def test_browser_settings_shows_why_a_restore_failed(settings_device: dict[str, dict]) -> None:
    failed = settings_device["browser_device_import_fails"]
    assert failed["device"]["importStatus"] == "Restore failed: the file is not a backup"
    assert failed["device"]["restoreSheets"] == []
    assert failed["device"]["undoBar"] is None
    assert failed["deviceLog"]["imported"] == []
    unreadable = settings_device["browser_device_prefs_unreadable"]["device"]["importStatus"]
    assert unreadable.startswith("Restored 2 recordings")
    assert unreadable.endswith(
        "The restored preferences could not be read (preferences are locked); "
        "reload the page to apply them."
    )


def test_browser_settings_applies_restored_preferences_without_a_page_reload(
    settings_device: dict[str, dict],
) -> None:
    """The restore wrote a VTL resonance unit to storage. Settings reads preferences
    again through the shared store, so every surface and the Settings form show it."""
    rendered = settings_device["browser_device"]
    after_import = rendered["device"]["afterImport"]
    assert after_import["preferenceReads"] == 1
    assert after_import["sharedResonanceUnit"] == "vtl_cm"
    assert after_import["shownResonanceUnit"] == "cm"


def test_browser_settings_lists_packages_with_size_links_and_removal(
    settings_device: dict[str, dict],
) -> None:
    device = settings_device["browser_device"]["device"]
    initial = device["initial"]
    # The section's heading names the runtime, so only the other packages have their own.
    assert initial["packageTitles"] == [
        "Speaker similarity model",
        "Model speaker (version 2)",
    ]
    assert initial["packageStatus"][0] == (
        "Installed. 11 MB download, 25 MB on this device."
    )
    assert initial["runtimeHelp"].endswith(
        "Removing the analyzer frees 25 MB. "
        "It downloads again the next time you analyze a recording."
    )
    assert "frees 26 MB" in initial["modelHelp"]
    # Removal while an analysis or live recording holds the runtime says what is using it.
    assert device["inUseStatus"] == (
        "It is in use by an analysis, a live recording or a download in this tab "
        "or another Vocal Analyzer tab. Remove it after that finishes."
    )
    assert device["afterRemoval"]["runtimeHelp"].endswith(
        "It downloads the first time you analyze a recording."
    )
    assert device["afterRemoval"]["runtimeInstallVisible"] is True


def test_the_analyzer_section_shows_a_runtime_that_another_surface_installed(
    settings_device: dict[str, dict],
) -> None:
    device = settings_device["browser_device_download_elsewhere"]["device"]
    assert device["afterDownloadElsewhere"] == {
        "status": "Installed. 11 MB download, 25 MB on this device.",
        "removeVisible": True,
    }


def test_removing_the_current_runtime_asks_first_and_keep_it_leaves_it_installed(
    settings_device: dict[str, dict],
) -> None:
    device = settings_device["browser_device"]["device"]
    assert device["runtimeSheets"][:1] == [
        {
            "title": "Remove the analyzer?",
            "body": "It downloads again the next time you analyze a recording.",
            "buttons": ["Keep it", "Remove the analyzer"],
            "focused": "Keep it",
        }
    ]
    assert device["runtimeKept"] == {
        "removed": [],
        "status": "Installed. 11 MB download, 25 MB on this device.",
    }
    assert len(device["runtimeSheets"]) == 3


def test_removing_an_older_package_shows_the_undo_bar_and_removes_it_once_the_bar_ends(
    settings_device: dict[str, dict],
) -> None:
    rendered = settings_device["browser_device"]
    device = rendered["device"]
    # A model package this release does not publish can only be removed.
    assert device["modelButtons"] == ["Remove"]
    removed_runtime = ["runtime-1", "runtime-1"]
    assert device["modelPending"] == {
        "undoBar": "Removed Model speaker (version 2)",
        "entryShown": False,
        "removed": removed_runtime,
    }
    assert device["modelUndone"] == {
        "undoBar": None,
        "entryShown": True,
        "removed": removed_runtime,
    }
    assert device["modelEntryPresent"] is False
    assert rendered["deviceLog"]["removedPackages"] == [*removed_runtime, "speaker@2"]


def test_browser_settings_offers_the_releases_speaker_model_with_its_download_size(
    settings_device: dict[str, dict],
) -> None:
    initial = settings_device["browser_device"]["device"]["initial"]
    assert initial["speakerStatus"] == "Ready to install"
    assert initial["speakerButtons"] == ["Install"]
    assert initial["speakerHelp"] == (
        "Adds speaker similarity to each new analysis: how alike your voice sounds across "
        "recordings, to a speaker-recognition model. Installing it downloads 39 MB once."
    )


def test_browser_settings_removes_the_installed_speaker_model_through_speaker_inference(
    settings_device: dict[str, dict],
) -> None:
    rendered = settings_device["browser_device_speaker_installed"]
    device = rendered["device"]
    assert device["initial"]["speakerStatus"] == (
        "Installed. 39 MB download, 39 MB on this device."
    )
    assert device["initial"]["speakerButtons"] == ["Remove"]
    assert device["initial"]["speakerHelp"].endswith(
        "Removing it keeps your results and references; "
        "analyses go without it until you install it again."
    )
    # Speaker inference removes it, so a running inference stops before its files go.
    assert rendered["deviceLog"]["removedSpeakerModels"] == 1
    assert "wespeaker@3" not in rendered["deviceLog"]["removedPackages"]
    assert device["afterSpeakerRemoval"] == {
        "help": (
            "Adds speaker similarity to each new analysis: how alike your voice sounds across "
            "recordings, to a speaker-recognition model. Installing it downloads 39 MB once."
        ),
        "status": "Ready to install",
        "buttons": ["Install"],
    }


def test_browser_settings_downloads_stray_files_and_deletes_them_with_the_undo_bar(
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
    assert device["strayPending"] == {
        "sheet": False,
        "undoBar": "Deleted 2 stray files",
        "rowHidden": True,
        "removed": [],
    }
    assert device["strayUndone"] == {
        "sheet": False,
        "undoBar": None,
        "rowHidden": False,
        "removed": [],
    }
    assert rendered["deviceLog"]["removedFiles"] == ["file-a", "file-b"]
    assert device["unindexedHiddenAfterDelete"] is True
