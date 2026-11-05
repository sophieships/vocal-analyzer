// jsdom cases for what the page says about where audio goes (web/app/audio-privacy.ts): each
// build and page host, for live voice, for added files and for first run's Privacy step. The
// module is bundled per build and run on a page at the case's origin.
//
// Usage: node audio_privacy.mjs <case>   (prints "OK" on success)

import assert from "node:assert";

import { JSDOM } from "jsdom";

import { bundleModule } from "./module-entry.mjs";
import { runCase } from "./studio_app_harness.mjs";

async function load(mode, origin) {
  const script = await bundleModule("web/app/audio-privacy.ts", "vaPrivacy", { mode });
  const dom = new JSDOM("<!doctype html><body></body>", { url: origin + "/index.html", runScripts: "outside-only" });
  return dom.window.eval(script.toString() + "\nvaPrivacy;");
}

// First run's heading and facts, copied out of the page's realm so deepStrictEqual compares values.
function facts(privacy) {
  const { heading, facts: list } = privacy.privacyFacts();
  return JSON.parse(JSON.stringify({ heading, facts: list.map((fact) => [fact.label, fact.text]) }));
}

// The installed app opened on the computer that runs it says nothing leaves that computer.
async function installedHere() {
  for (const origin of ["http://localhost:8642", "http://127.0.0.1:8642"]) {
    const privacy = await load("http", origin);
    assert.strictEqual(privacy.whereAudioGoes("voice"),
      "Vocal Analyzer runs on this computer. It measures and saves your voice here and sends it nowhere else.");
    assert.strictEqual(privacy.whereAudioGoes("files"),
      "Vocal Analyzer runs on this computer. It measures and saves the files you add here and sends them nowhere else.");
    assert.deepStrictEqual(facts(privacy), { heading: "Your voice stays on your computer", facts: [
      ["Privacy", "Vocal Analyzer runs on this computer. It measures and saves your voice here and sends it nowhere else."],
      ["Kept", "On this computer, in Vocal Analyzer's data folder, for your history"],
    ] });
  }
}

// The installed app opened from another device names the computer the audio goes to.
async function installedElsewhere() {
  const privacy = await load("http", "https://studio-mac.tail1234.ts.net");
  const voice = "Vocal Analyzer runs on studio-mac.tail1234.ts.net. This browser sends your voice to that computer, "
    + "which measures and saves it. Until you save or discard a take, this browser also keeps a copy.";
  assert.strictEqual(privacy.whereAudioGoes("voice"), voice);
  assert.strictEqual(privacy.whereAudioGoes("files"),
    "Vocal Analyzer runs on studio-mac.tail1234.ts.net. This browser sends the files you add to that computer, which measures and saves them.");
  assert.deepStrictEqual(facts(privacy), { heading: "Your voice goes to the computer running Vocal Analyzer", facts: [
    ["Privacy", voice],
    ["Kept", "On that computer, in Vocal Analyzer's data folder, for your history"],
  ] });
}

// The browser version keeps everything on this device, whatever site serves it.
async function browserBuild() {
  const privacy = await load("browser", "https://vocal-analyzer.example.com");
  assert.strictEqual(privacy.whereAudioGoes("voice"),
    "Vocal Analyzer runs in this browser. It measures and saves your voice on this device and uploads nothing.");
  assert.strictEqual(privacy.whereAudioGoes("files"),
    "Vocal Analyzer runs in this browser. It measures and saves the files you add on this device and uploads none of them.");
  assert.deepStrictEqual(facts(privacy), { heading: "Your voice stays in this browser", facts: [
    ["Privacy", "Vocal Analyzer runs in this browser. It measures and saves your voice on this device and uploads nothing."],
    ["Kept", "In this browser, for later visits and offline use"],
  ] });
}

runCase({
  "installed-here": installedHere,
  "installed-elsewhere": installedElsewhere,
  "browser-build": browserBuild,
}, process.argv[2]);
