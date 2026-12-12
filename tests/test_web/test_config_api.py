"""GET and PUT /api/v1/config: preferences, capabilities and saved analysis defaults."""

from __future__ import annotations

from unittest.mock import patch

from vocal_analyzer.config import UserConfig, load_config


def test_config_endpoint_returns_user_preferences(client):
    """`GET /api/v1/config` should expose the persisted whisper model and full list."""

    with patch(
        "vocal_analyzer.web.api.load_config",
        return_value=UserConfig(whisper_model="small", whisper_backend="mlx"),
    ):
        resp = client.get("/api/v1/config")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["whisper_model"] == "small"
    assert payload["whisper_backend"] == "mlx"
    assert "supported_models" in payload
    assert "small" in payload["supported_models"]
    assert "supported_backends" in payload
    assert "auto" in payload["supported_backends"]


def test_config_endpoint_reports_capabilities(client):
    """`GET /api/v1/config` includes a per-capability availability report."""
    resp = client.get("/api/v1/config")

    assert resp.status_code == 200
    caps = resp.json()["capabilities"]
    assert set(caps["transcription"]) == {"faster_whisper", "mlx"}
    assert set(caps["speaker_similarity"]) == {"onnxruntime", "model_present"}
    # Every capability value is a plain boolean (find_spec-derived).
    for group in caps.values():
        assert all(isinstance(v, bool) for v in group.values())


def test_config_reports_the_speaker_model_once_its_file_is_in_the_cache(
    client, tmp_path, monkeypatch
):
    cache = tmp_path / "model-cache"
    monkeypatch.setenv("VOCAL_ANALYZER_MODEL_CACHE", str(cache))

    def model_present() -> bool:
        return client.get("/api/v1/config").json()["capabilities"]["speaker_similarity"][
            "model_present"
        ]

    assert model_present() is False
    model = cache / "wespeaker_voxceleb_resnet34" / "LM" / "voxceleb_resnet34_LM.onnx"
    model.parent.mkdir(parents=True)
    model.write_bytes(b"")
    assert model_present() is True


def test_update_config_persists_partial_update(client, tmp_path, monkeypatch):
    config_path = tmp_path / "config.toml"
    monkeypatch.setattr(
        "vocal_analyzer.config.get_config_path",
        lambda: config_path,
    )

    resp = client.put("/api/v1/config", json={"goal_profile": "masculine_reference"})

    assert resp.status_code == 200
    assert resp.json()["goal_profile"] == "masculine_reference"
    assert load_config(config_path).goal_profile == "masculine_reference"


def test_goal_profile_stays_unchosen_until_a_save_names_one(client, tmp_path, monkeypatch):
    """Saving other settings must not record the default profile as the
    user's choice; only a save that names a profile does."""
    config_path = tmp_path / "config.toml"
    monkeypatch.setattr(
        "vocal_analyzer.config.get_config_path",
        lambda: config_path,
    )

    assert client.get("/api/v1/config").json()["goal_profile_chosen"] is False
    client.put("/api/v1/config", json={"show_classification": False})
    assert client.get("/api/v1/config").json()["goal_profile_chosen"] is False
    assert client.get("/api/v1/config").json()["analysis_settings"]["pitch_floor"] == 75
    response = client.put("/api/v1/config", json={"pitch_floor": 65})
    assert response.json()["analysis_settings"]["pitch_floor"] == 65
    assert client.get("/api/v1/config").json()["goal_profile_chosen"] is False

    resp = client.put("/api/v1/config", json={"goal_profile": "feminine_reference"})

    assert resp.json()["goal_profile_chosen"] is True
    assert client.get("/api/v1/config").json()["goal_profile_chosen"] is True


def test_update_config_toggles_show_classification(client, tmp_path, monkeypatch):
    config_path = tmp_path / "config.toml"
    monkeypatch.setattr(
        "vocal_analyzer.config.get_config_path",
        lambda: config_path,
    )

    resp = client.put("/api/v1/config", json={"show_classification": False})

    assert resp.status_code == 200
    assert resp.json()["show_classification"] is False
    assert load_config(config_path).show_classification is False


def test_update_config_refuses_values_of_the_wrong_type_and_keeps_the_saved_ones(
    client, tmp_path, monkeypatch
):
    config_path = tmp_path / "config.toml"
    monkeypatch.setattr(
        "vocal_analyzer.config.get_config_path",
        lambda: config_path,
    )
    client.put("/api/v1/config", json={"show_classification": True, "pitch_floor": 90})

    wrong_types = (
        {"show_classification": 0.0},
        {"show_classification": "false"},
        {"pitch_floor": "75"},
    )
    for body in wrong_types:
        assert client.put("/api/v1/config", json=body).status_code == 422

    saved = client.get("/api/v1/config").json()
    assert saved["show_classification"] is True
    assert saved["analysis_settings"]["pitch_floor"] == 90


def test_saved_analysis_defaults_reach_the_config_analysis_settings(client, tmp_path, monkeypatch):
    """Analysis defaults saved through PUT /config are what uploads submit."""
    config_path = tmp_path / "config.toml"
    monkeypatch.setattr(
        "vocal_analyzer.config.get_config_path",
        lambda: config_path,
    )

    resp = client.put(
        "/api/v1/config",
        json={
            "pitch_floor": 90,
            "pitch_ceiling": 450,
            "formant_mode": "whole",
            "sibilant_method": "off",
        },
    )

    assert resp.status_code == 200
    settings = client.get("/api/v1/config").json()["analysis_settings"]
    assert settings["pitch_floor"] == 90
    assert settings["pitch_ceiling"] == 450
    assert settings["formant_mode"] == "whole"
    assert settings["sibilant_method"] == "off"


def test_update_config_rejects_a_pitch_floor_above_the_saved_ceiling(client, tmp_path, monkeypatch):
    config_path = tmp_path / "config.toml"
    monkeypatch.setattr(
        "vocal_analyzer.config.get_config_path",
        lambda: config_path,
    )

    resp = client.put("/api/v1/config", json={"pitch_floor": 590, "pitch_ceiling": 500})

    assert resp.status_code == 422
    assert resp.json()["code"] == "config_validation"
    assert "pitch_ceiling" in resp.json()["message"]


def test_update_config_rejects_invalid_model(client, tmp_path, monkeypatch):
    config_path = tmp_path / "config.toml"
    monkeypatch.setattr(
        "vocal_analyzer.config.get_config_path",
        lambda: config_path,
    )

    resp = client.put("/api/v1/config", json={"whisper_model": "huge"})

    assert resp.status_code == 422
    assert resp.json()["code"] == "config_validation"


def test_update_config_rejects_invalid_backend(client, tmp_path, monkeypatch):
    config_path = tmp_path / "config.toml"
    monkeypatch.setattr(
        "vocal_analyzer.config.get_config_path",
        lambda: config_path,
    )

    resp = client.put("/api/v1/config", json={"whisper_backend": "banana"})

    assert resp.status_code == 422
    assert resp.json()["code"] == "config_validation"
