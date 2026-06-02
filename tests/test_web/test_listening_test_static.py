from __future__ import annotations

from pathlib import Path

INDEX_PATH = Path("src/vocal_analyzer/web/static/index.html")
API_CLIENT_PATH = Path("src/vocal_analyzer/web/static/api-client.js")
APP_JS_PATH = Path("src/vocal_analyzer/web/static/app.js")
LISTENING_JS_PATH = Path("src/vocal_analyzer/web/static/listening-test.js")
CSS_PATH = Path("src/vocal_analyzer/web/static/app.css")


def test_listening_test_tab_view_and_script_are_present() -> None:
    index_html = INDEX_PATH.read_text()

    assert 'id="tab-listening"' in index_html
    assert 'data-tab="listening"' in index_html
    assert 'id="listening-view"' in index_html
    assert 'id="listening-consent-form"' in index_html
    assert 'id="listening-community-task"' in index_html
    assert 'id="listening-rating-form"' in index_html
    assert index_html.index('src="listening-test.js"') < index_html.index('src="app.js"')


def test_listening_test_static_assets_are_wired_to_api_client() -> None:
    api_client = API_CLIENT_PATH.read_text()
    app_js = APP_JS_PATH.read_text()
    listening_js = LISTENING_JS_PATH.read_text()

    assert "listeningStimuli: () => url('/listening-tests/stimuli')" in api_client
    assert "createListeningSession: () => url('/listening-tests/sessions')" in api_client
    assert "communityListeningStatus" in api_client
    assert "createCommunityListeningSession" in api_client
    assert "createListeningRating" in api_client
    assert "const listeningView = document.getElementById('listening-view')" in app_js
    assert "window.ListeningTest.activate()" in app_js
    assert "window.apiClient.createListeningSession()" in listening_js
    assert "window.apiClient.createCommunityListeningSession()" in listening_js
    assert "vocalAnalyzer.communityListeningToken.v1" in listening_js
    assert "window.apiClient.createListeningRating" in listening_js
    assert "reaction_time_ms" in listening_js
    assert "listening_attention_check_failed" in listening_js
    assert "includes('attention check')" not in listening_js
    assert "attention_check_count" not in listening_js
    assert "Math.random" not in listening_js


def test_listening_test_css_defines_stable_choice_controls() -> None:
    css = CSS_PATH.read_text()

    assert ".listening-choice-set" in css
    assert "grid-template-columns: repeat(2, minmax(0, 1fr));" in css
    assert "min-height: 3rem;" in css
    assert ".listening-confidence" in css
