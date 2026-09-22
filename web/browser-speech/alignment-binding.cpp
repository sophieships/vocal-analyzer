#include <pocketsphinx.h>
#include <pocketsphinx/alignment.h>
#include <emscripten/bind.h>
#include <memory>
#include <stdexcept>
#include <vector>

using emscripten::val;

val align(const val & samples, const std::string & text) {
    auto audio = emscripten::convertJSArrayToNumberVector<float>(samples);
    if (audio.empty() || audio.size() > 30 * 16000 || text.empty())
        throw std::runtime_error("Expected <=30s mono 16000Hz speech and its transcript");
    std::vector<short> pcm;
    for (float value : audio) pcm.push_back(static_cast<short>(value * 32767));
    std::unique_ptr<ps_config_t, decltype(&ps_config_free)> config(ps_config_init(nullptr), ps_config_free);
    ps_config_set_str(config.get(), "hmm", "/model");
    ps_config_set_str(config.get(), "dict", "/dictionary.dict");
    ps_config_set_str(config.get(), "loglevel", "ERROR");
    ps_config_set_int(config.get(), "samprate", 16000);
    std::unique_ptr<ps_decoder_t, decltype(&ps_free)> decoder(ps_init(config.get()), ps_free);
    if (!decoder) throw std::runtime_error("PocketSphinx model load failed");
    if (ps_set_align_text(decoder.get(), text.c_str()) < 0)
        throw std::runtime_error("Transcript contains unsupported dictionary words");
    for (int pass = 0; pass < 2; ++pass) {
        if (pass == 1 && ps_set_alignment(decoder.get(), nullptr) < 0)
            throw std::runtime_error("Phone alignment initialization failed");
        if (ps_start_utt(decoder.get()) < 0 ||
            ps_process_raw(decoder.get(), pcm.data(), pcm.size(), false, true) < 0 ||
            ps_end_utt(decoder.get()) < 0)
            throw std::runtime_error("PocketSphinx alignment failed");
    }
    auto alignment = ps_get_alignment(decoder.get());
    if (!alignment) throw std::runtime_error("Phone alignment absent");
    auto phones = val::array();
    for (auto iterator = ps_alignment_phones(alignment); iterator;
         iterator = ps_alignment_iter_next(iterator)) {
        int start, duration;
        ps_alignment_iter_seg(iterator, &start, &duration);
        auto phone = val::object();
        phone.set("label", std::string(ps_alignment_iter_name(iterator)));
        phone.set("start", start / 100.0);
        phone.set("end", (start + duration) / 100.0);
        phones.call<void>("push", phone);
    }
    return phones;
}

EMSCRIPTEN_BINDINGS(browser_alignment) {
    emscripten::function("align", &align);
}
