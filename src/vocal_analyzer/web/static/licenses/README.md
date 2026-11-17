# Web application third-party licenses

These license texts ship with the web application because it bundles the
components below.

| File | Component | Used as | Source of the text |
| --- | --- | --- | --- |
| `ajv-LICENSE.txt` | [Ajv](https://github.com/ajv-validator/ajv) 8.20.0 (MIT) | Runtime code in the minified contract validators (`web/app/application/validators.js`) | `LICENSE` from the ajv 8.20.0 npm package, identical to the v8.20.0 tag |
| `onnxruntime-web-LICENSE.txt` | [ONNX Runtime Web](https://github.com/microsoft/onnxruntime/tree/v1.24.3/js/web) 1.24.3 (MIT) | Runtime code in the speaker-similarity worker (`assets/speaker.worker-*.js`), which runs the WebAssembly from the installed speaker package | [`LICENSE` at the v1.24.3 tag](https://github.com/microsoft/onnxruntime/blob/v1.24.3/LICENSE); the npm package ships no license file |
| `onnxruntime-ThirdPartyNotices.txt` | Libraries compiled into ONNX Runtime 1.24.3 (Eigen, Abseil, Protocol Buffers, ONNX, Emscripten and others) | The same speaker-similarity WebAssembly | [`ThirdPartyNotices.txt` at the v1.24.3 tag](https://github.com/microsoft/onnxruntime/blob/v1.24.3/ThirdPartyNotices.txt) |
| `Archivo-OFL.txt` | [Archivo](https://github.com/Omnibus-Type/Archivo) (SIL OFL 1.1) | `static/fonts/archivo-*.woff2` | [google/fonts `ofl/archivo/OFL.txt`](https://github.com/google/fonts/blob/e44c4b011a820c2cbe2fd2cfa8052037d7edb571/ofl/archivo/OFL.txt) |
| `Martian-Mono-OFL.txt` | [Martian Mono](https://github.com/evilmartians/mono) (SIL OFL 1.1) | `static/fonts/martian-mono-*.woff2` | [google/fonts `ofl/martianmono/OFL.txt`](https://github.com/google/fonts/blob/e44c4b011a820c2cbe2fd2cfa8052037d7edb571/ofl/martianmono/OFL.txt) |
| `Atkinson-Hyperlegible-Next-OFL.txt` | [Atkinson Hyperlegible Next](https://github.com/googlefonts/atkinson-hyperlegible-next) (SIL OFL 1.1) | `static/fonts/atkinson-hyperlegible-next-*.woff2` | `LICENSE` from the @fontsource-variable/atkinson-hyperlegible-next 5.3.0 npm package |
| `chartjs-LICENSE.txt` | [Chart.js](https://github.com/chartjs/Chart.js) 4.4.7 (MIT) | Runtime code in the benchmark charts chunk (`assets/chart-*.js`) | `LICENSE.md` from the chart.js 4.4.7 npm package |
| `cmu-arctic-COPYING.txt` | [CMU ARCTIC](http://festvox.org/cmu_arctic/) speaker slt, © 2003 Carnegie Mellon University (free for any use with this notice kept) | The sample recording (`web/app/sample/sample.wav`): utterances `arctic_a0001`, `arctic_a0002` and `arctic_a0003`, modified by joining them end to end; `web/app/sample/reading.json` is its analysis | [`COPYING` of `cmu_us_slt_arctic`](http://festvox.org/cmu_arctic/cmu_arctic/cmu_us_slt_arctic/COPYING) |
| `kurkle-color-LICENSE.txt` | [@kurkle/color](https://github.com/kurkle/color) 0.3.4 (MIT), a Chart.js dependency | The same benchmark charts chunk | `LICENSE.md` from the @kurkle/color 0.3.4 npm package |
