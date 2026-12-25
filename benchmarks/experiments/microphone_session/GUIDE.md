# Your microphone session

One sitting of about fifteen minutes answers one question: does any live resonance reading follow
how bright your voice is, and ignore everything else? You will not see a number at any point.

## Before you start

- Use the microphone and room you practice with. Turn off fans and music.
- Practice each change once without recording: darker and brighter, lower and higher pitch, lighter
  and heavier, clear and breathy. Every change has to be easy to hear and comfortable.
- Do it on a day when your voice feels fine. Stop if anything hurts. What you have read is kept.

Start it from the repository. The folder is yours to choose, and it must stay on this computer
because it holds your voice.

```sh
uv run python -m benchmarks.experiments.microphone_session.server ~/microphone-session
```

Open the address it prints. Nothing leaves the computer.

## Minute by minute

| Minute | What you do |
| --- | --- |
| 0–1 | Press **Start block 1**, allow the microphone and stay quiet for two seconds. Then read the ordinary sentence. If the page warns you about the sound, fix it and read it again. |
| 1–4 | Read ten cards. Each card first says how to read, then shows the text. Read it all, then press **Done** or the space bar. |
| 4–5 | Rest and drink some water. |
| 5–15 | Blocks 2, 3 and 4 in the same way, with a rest after each. |

- **You coughed, stumbled or stopped early:** press **Read this one again**.
- **You read the last card the wrong way:** press **Redo the last one**.
- **The page closed or froze:** open the same address again. It goes on where you were. If a pair
  was half done, you read both of its cards again.
- **The page says the program is not running:** start the same command again and press **Try
  again**. Sound waits in the page while it stays open.
- **Change only what the card names.** If your pitch or loudness rises with brightness, no reading
  can pass. This is the easiest way to lose the session, so practice bright and dark at one
  loudness first.

## Another day: listen

Listening opens when all forty cards are read. Wait at least a day, so you do not remember the
order. Start the same command, open `/listen` with
headphones and answer two questions about each of the twenty pairs. The page does not say what you
meant to change. A pair that does not sound as intended does not count.

## The result

```sh
uv run python -m benchmarks.experiments.microphone_session.scorer ~/microphone-session
```

Before the listening step every result is provisional, a FAIL too. A brightness change that you did
not make looks the same as a reading that missed it.

| Result for a reading | What it means for the app |
| --- | --- |
| **FAIL** | For your voice and microphone, this reading misses brightness or reacts as strongly to something else. It is evidence against showing it as brightness. |
| **PASS** | It followed brightness for you and moved at most half as much for anything else, and no fake reading passed. That justifies a test with other people. It does not approve the reading for them. |
| **CANNOT TELL** | The session does not decide. The reason beside it says what was missing. Keep the app as it is. |
| All three **FAIL** | None of them is ready to guide practice in resonance. |
| Any fake meter **PASS** | The session was too easy to fool, so no reading can pass. |

The gauge, the narrow filter and the scale are judged separately, and more than one can pass. The
[rules](RULES.md) were fixed before any recording.
