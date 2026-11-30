// jsdom leaves HTMLMediaElement play() and pause() unimplemented and `paused` always true. These
// stubs keep `paused` per element and fire `play` and `pause` as a task, as a browser does. Each
// play() and pause() call is recorded with its element in the returned `media`; `media.answer`,
// when set, gives play()'s promise, and `media.setPaused` stands in for a pause or play the page
// did not make (media keys, a device change).
export function installMediaStubs(window) {
  const media = { played: [], paused: [], answer: null, setPaused: null };
  const paused = new WeakMap();
  Object.defineProperty(window.HTMLMediaElement.prototype, 'paused', {
    configurable: true,
    get() {
      return paused.get(this) ?? true;
    },
  });
  media.setPaused = (element, value) => {
    if (element.paused === value) return;
    paused.set(element, value);
    window.setTimeout(() => element.dispatchEvent(new window.Event(value ? 'pause' : 'play')), 0);
  };
  window.HTMLMediaElement.prototype.play = function () {
    media.played.push(this);
    media.setPaused(this, false);
    return media.answer ? media.answer(this) : Promise.resolve();
  };
  window.HTMLMediaElement.prototype.pause = function () {
    media.paused.push(this);
    media.setPaused(this, true);
  };
  return media;
}
