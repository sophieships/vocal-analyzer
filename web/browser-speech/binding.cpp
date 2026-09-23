#include "whisper.h"
#include <emscripten/bind.h>
#include <stdexcept>
#include <vector>

using emscripten::val;
static whisper_context * context = nullptr;

void release() {
    if (context) whisper_free(context);
    context = nullptr;
}

bool load(const val & bytes) {
    release();
    auto model = emscripten::convertJSArrayToNumberVector<unsigned char>(bytes);
    auto params = whisper_context_default_params();
    params.use_gpu = false;
    context = whisper_init_from_buffer_with_params(model.data(), model.size(), params);
    return context != nullptr;
}

val transcribe(const val & samples) {
    if (!context) throw std::runtime_error("Model has not been loaded");
    auto audio = emscripten::convertJSArrayToNumberVector<float>(samples);
    if (audio.empty() || audio.size() > 30 * WHISPER_SAMPLE_RATE)
        throw std::runtime_error("Expected 0 < duration <= 30 seconds at 16000 Hz");
    auto params = whisper_full_default_params(WHISPER_SAMPLING_GREEDY);
    params.n_threads = 1;
    params.language = "en";
    params.translate = false;
    params.no_context = true;
    params.print_realtime = false;
    params.print_progress = false;
    params.print_timestamps = false;
    params.token_timestamps = true;
    params.split_on_word = true;
    params.max_len = 1;
    if (whisper_full(context, params, audio.data(), audio.size()) != 0)
        throw std::runtime_error("Whisper inference failed");
    auto result = val::object();
    auto words = val::array();
    std::string text;
    for (int i = 0; i < whisper_full_n_segments(context); ++i) {
        std::string token_text = whisper_full_get_segment_text(context, i);
        text += token_text;
        if (token_text.find_first_not_of(" \t\r\n") == std::string::npos) continue;
        auto word = val::object();
        word.set("text", token_text);
        word.set("start", whisper_full_get_segment_t0(context, i) / 100.0);
        word.set("end", whisper_full_get_segment_t1(context, i) / 100.0);
        word.set("confidence", val::null());
        words.call<void>("push", word);
    }
    result.set("text", text);
    result.set("words", words);
    result.set("language", "en");
    return result;
}

EMSCRIPTEN_BINDINGS(browser_speech) {
    emscripten::function("load", &load);
    emscripten::function("release", &release);
    emscripten::function("transcribe", &transcribe);
}
