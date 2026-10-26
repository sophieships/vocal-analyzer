"""Studio's transport when a recording has no playable audio (web/app/studio/app.ts)."""

from __future__ import annotations

import json
import subprocess
import textwrap
from pathlib import Path

import pytest

from tests.test_web.ts_source import extract_function_source, javascript_source

APP_JS_PATH = Path("web/app/studio/app.ts")


@pytest.mark.requires_node
def test_transport_disables_honestly_when_audio_is_unavailable() -> None:
    """setTransportAudio must disable play/speed/scrub and label the bar.

    Guards the F2/N4 review fix: a recording without playable audio renders
    a visibly disabled transport with a "playback unavailable" note rather
    than a full-featured player that silently does nothing.
    """
    source = javascript_source(APP_JS_PATH)
    set_play_icon = extract_function_source(source, "function setPlayIcon(playing)")
    set_transport = extract_function_source(source, "function setTransportAudio(available, note)")
    update_scrub = extract_function_source(source, "function updateScrub()")
    update_time = extract_function_source(source, "function updateTimeDisplay()")
    clock_text = extract_function_source(
        javascript_source(Path("web/app/studio/scrub-logic.ts")), "function clockText(seconds)"
    )

    script = textwrap.dedent(
        f"""
        function stubEl() {{
          return {{
            disabled: false,
            textContent: '',
            attrs: {{}},
            classes: new Set(),
            classList: {{
              toggle(name, force) {{
                if (force) this._owner.classes.add(name);
                else this._owner.classes.delete(name);
              }},
            }},
            setAttribute(k, v) {{ this.attrs[k] = v; }},
            style: {{}},
          }};
        }}
        const playBtn = stubEl(); playBtn.classList._owner = playBtn;
        const speedBtn = stubEl(); speedBtn.classList._owner = speedBtn;
        const scrubEl = stubEl(); scrubEl.classList._owner = scrubEl;
        const scrubFill = stubEl();
        const scrubHead = stubEl();
        const timeDisplay = stubEl();
        const transportMeta = stubEl();
        transportMeta.textContent = '5:12 · loaded from history';
        const audio = {{ currentTime: 0, duration: 329 }};
        let transportAudioAvailable = true;

        {clock_text}
        const scrubLogic = {{ clockText }};
        {set_play_icon}
        {update_scrub}
        {update_time}
        {set_transport}

        setTransportAudio(false, 'playback unavailable for this recording');
        // Re-applying must not duplicate the note.
        setTransportAudio(false, 'playback unavailable for this recording');
        const disabledState = {{
          playDisabled: playBtn.disabled,
          speedDisabled: speedBtn.disabled,
          scrubAriaDisabled: scrubEl.attrs['aria-disabled'],
          scrubHasDisabledClass: scrubEl.classes.has('disabled'),
          time: timeDisplay.textContent,
          meta: transportMeta.textContent,
          playTitle: playBtn.title,
          playAria: playBtn.attrs['aria-label'],
          available: transportAudioAvailable,
        }};

        setTransportAudio(true);
        const enabledState = {{
          playDisabled: playBtn.disabled,
          speedDisabled: speedBtn.disabled,
          scrubAriaDisabled: scrubEl.attrs['aria-disabled'],
          scrubHasDisabledClass: scrubEl.classes.has('disabled'),
          time: timeDisplay.textContent,
          ariaMax: scrubEl.attrs['aria-valuemax'],
          available: transportAudioAvailable,
        }};

        console.log(JSON.stringify({{ disabledState, enabledState }}));
        """
    )

    completed = subprocess.run(
        ["node", "-e", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=Path.cwd(),
    )
    result = json.loads(completed.stdout.strip())

    disabled = result["disabledState"]
    assert disabled["playDisabled"] is True
    assert disabled["speedDisabled"] is True
    assert disabled["scrubAriaDisabled"] == "true"
    assert disabled["scrubHasDisabledClass"] is True
    # Quiet no-audio state: the time slot says so; the note moves to the
    # disabled play control (title + aria) instead of polluting the meta line.
    assert disabled["time"] == "no audio"
    assert disabled["available"] is False
    assert disabled["meta"] == "5:12 · loaded from history"
    assert disabled["playTitle"] == "playback unavailable for this recording"
    assert disabled["playAria"] == "playback unavailable for this recording"

    enabled = result["enabledState"]
    assert enabled["playDisabled"] is False
    assert enabled["speedDisabled"] is False
    assert enabled["scrubAriaDisabled"] == "false"
    assert enabled["scrubHasDisabledClass"] is False
    assert enabled["time"] == "00:00 / 05:29"
    assert enabled["ariaMax"] == "329"
    assert enabled["available"] is True
