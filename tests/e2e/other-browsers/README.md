# The ten main tasks outside Chrome

Pull requests test the browser release in Chromium only. These tests run the ten tasks a person
most needs to finish in Chromium, Firefox and WebKit (Safari's engine), at a desktop and a phone
size:

```sh
node_modules/.bin/playwright test -c tests/e2e/other-browsers                             # all six
node_modules/.bin/playwright test -c tests/e2e/other-browsers --project=webkit-phone
```

Firefox needs a sound server (PulseAudio on Linux, with a sink that discards the audio); without
one its audio clock stands still and no take starts.

- `tasks.e2e.mjs`: first run, a live take saved, a blocked microphone, a take recovered after a
  reload, adding and playing a WAV and an MP3, Compare, Progress, backup and restore, and practice
  with no connection.
- `defects.e2e.mjs`: what is wrong today. Each test states the right behavior and, in the engines
  that get it wrong, is marked as failing, so it reports a failure once the defect is fixed and the
  mark must go.
- `engines.mjs`: what lets the same test run in WebKit. The application keeps recordings in the
  origin private file system. WebKit refuses it in the ephemeral context Playwright makes by default
  and allows it in a persistent one, so each WebKit test gets a new persistent profile. WebKit has no
  fake microphone, so in every engine a synthetic voice replaces `getUserMedia`.

## What an emulated iPhone cannot show

`webkit-phone` is desktop WebKit with an iPhone's size, touch and user agent. It does not have:

- the iPhone's own microphone path: the permission prompt, gain control, Bluetooth, the audio
  session, or a call or Siri interrupting a take;
- the screen locking, the app going to the background, or the system closing the tab for memory;
- Safari's bars and the on-screen keyboard, which change the visible height, and its zoom on a text
  field smaller than 16 px;
- the file picker, the share sheet, saving a download to Files, or a Home Screen app's own storage;
- Safari deleting a site's data after seven days of browser use without a visit;
- Apple's audio decoders: WebKit on Linux decodes through GStreamer;
- the speed and heat of a phone.
