// SprigCastCaptions: turns speech into words with whisper.cpp, in a program of its own (store/live_captions.py).
//
//   SprigCastCaptions --model <ggml model file> [--language en] [--threads 2] [--flash 1] [--prompt "Names."]
//
// Talks over its standard input and output, so a crash or a hang takes only this program down:
//   out, once:   {"ready": true, "load_ms": 180, "system": "..."}   or   {"error": "..."} and it ends
//   in, each:    "SCAU", then a 32-bit little-endian count, then that many 32-bit floats: 16 kHz mono speech
//   out, each:   {"text": "...", "ms": 420, "no_speech": 0.03}
//   in:          a count of 0, or the input closing (SprigCast ended): it ends
// It runs below normal priority, so the stream and SprigCast always come first.

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <chrono>
#include <string>
#include <vector>

#include "ggml-backend.h"
#include "whisper.h"

#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#include <windows.h>
#else
#include <unistd.h>
#include <sys/resource.h>
#endif

namespace {

const uint32_t MOST_SAMPLES = 16000 * 30;  // whisper hears 30 seconds at most

std::string json_text(const std::string &text) {
    std::string out = "\"";
    for (unsigned char c : text) {
        switch (c) {
        case '"': out += "\\\""; break;
        case '\\': out += "\\\\"; break;
        case '\n': out += "\\n"; break;
        case '\r': out += "\\r"; break;
        case '\t': out += "\\t"; break;
        default:
            if (c < 0x20) {
                char buf[8];
                std::snprintf(buf, sizeof buf, "\\u%04x", c);
                out += buf;
            } else {
                out += static_cast<char>(c);  // UTF-8 passes through as it is
            }
        }
    }
    return out + "\"";
}

void say(const std::string &line) {
    std::fwrite(line.data(), 1, line.size(), stdout);
    std::fputc('\n', stdout);
    std::fflush(stdout);
}

bool read_all(void *into, size_t bytes) {
    auto *p = static_cast<unsigned char *>(into);
    while (bytes) {
        size_t got = std::fread(p, 1, bytes, stdin);
        if (got == 0) return false;
        p += got;
        bytes -= got;
    }
    return true;
}

void quietly(enum ggml_log_level, const char *, void *) {}  // whisper's own chatter stays out of the pipe

void lower_priority() {
#ifdef _WIN32
    SetPriorityClass(GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS);
#else
    (void)setpriority(PRIO_PROCESS, 0, 10);
#endif
}

// The model is read through our own file handle, so a path with any letters in it (a Windows user name in another
// alphabet) opens on every system.
FILE *open_file(const std::string &path) {
#ifdef _WIN32
    int n = MultiByteToWideChar(CP_UTF8, 0, path.c_str(), -1, nullptr, 0);
    std::wstring w(n > 0 ? n - 1 : 0, L'\0');
    MultiByteToWideChar(CP_UTF8, 0, path.c_str(), -1, w.data(), n);
    return _wfopen(w.c_str(), L"rb");
#else
    return std::fopen(path.c_str(), "rb");
#endif
}

size_t file_read(void *ctx, void *out, size_t bytes) { return std::fread(out, 1, bytes, static_cast<FILE *>(ctx)); }
bool file_eof(void *ctx) { return std::feof(static_cast<FILE *>(ctx)) != 0; }
void file_close(void *ctx) { std::fclose(static_cast<FILE *>(ctx)); }

#ifdef SPRIGCAST_CPU_VARIANTS
std::string own_folder(const char *argv0) {
#ifdef _WIN32
    (void)argv0;
    wchar_t path[MAX_PATH * 4];
    DWORD n = GetModuleFileNameW(nullptr, path, MAX_PATH * 4);
    std::wstring w(path, n);
    w = w.substr(0, w.find_last_of(L"\\/"));
    int bytes = WideCharToMultiByte(CP_UTF8, 0, w.c_str(), -1, nullptr, 0, nullptr, nullptr);
    std::string out(bytes > 0 ? bytes - 1 : 0, '\0');
    WideCharToMultiByte(CP_UTF8, 0, w.c_str(), -1, out.data(), bytes, nullptr, nullptr);
    return out;
#else
    std::string s(argv0);
    size_t cut = s.find_last_of('/');
    return cut == std::string::npos ? std::string(".") : s.substr(0, cut);
#endif
}
#endif

int run(int argc, char **argv) {
    std::string model, language = "en";
    int threads = 2;
    // Flash attention: the attention is worked out in pieces, never as a whole 1500 x 1500 table per head, so the
    // memory set aside for a line is far smaller (build 47 on Windows: 647 MB set aside, ~100 MB used).
    bool flash = true;
    // The streamer's own names (Words To Know): told to the model before each line, so it spells them as written.
    std::string prompt;
    for (int i = 1; i + 1 < argc; i += 2) {
        std::string key = argv[i];
        if (key == "--model") model = argv[i + 1];
        else if (key == "--language") language = argv[i + 1];
        else if (key == "--threads") threads = std::max(1, std::min(8, std::atoi(argv[i + 1])));
        else if (key == "--flash") flash = std::atoi(argv[i + 1]) != 0;
        else if (key == "--prompt") prompt = std::string(argv[i + 1]).substr(0, 400);
    }
#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    lower_priority();
    if (model.empty()) {
        say("{\"error\": \"no model given\"}");
        return 2;
    }
    whisper_log_set(quietly, nullptr);
#ifdef SPRIGCAST_CPU_VARIANTS
    ggml_backend_load_all_from_path(own_folder(argv[0]).c_str());  // the best processor code this PC can run
#else
    ggml_backend_load_all();
#endif

    auto started = std::chrono::steady_clock::now();
    whisper_context_params cparams = whisper_context_default_params();
    cparams.use_gpu = false;
    cparams.flash_attn = flash;
    FILE *file = open_file(model);
    if (!file) {
        say("{\"error\": \"the speech model file isn't there\"}");
        return 3;
    }
    whisper_model_loader loader = {file, file_read, file_eof, file_close};
    whisper_context *ctx = whisper_init_with_params(&loader, cparams);
    if (!ctx) {
        say("{\"error\": \"the speech model couldn't load\"}");
        return 3;
    }
    if (language != "auto" && whisper_lang_id(language.c_str()) < 0) language = "en";
    auto load_ms = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - started);
    say("{\"ready\": true, \"load_ms\": " + std::to_string(load_ms.count()) + ", \"system\": " +
        json_text(whisper_print_system_info()) + "}");

    std::vector<float> audio;
    for (;;) {
        char magic[4];
        uint32_t count = 0;
        if (!read_all(magic, 4) || std::memcmp(magic, "SCAU", 4) != 0 || !read_all(&count, 4)) break;
        if (count == 0) break;
        if (count > MOST_SAMPLES * 2) break;  // not SprigCast talking: stop rather than guess
        audio.resize(count);
        if (!read_all(audio.data(), count * sizeof(float))) break;
        if (count > MOST_SAMPLES) audio.erase(audio.begin(), audio.end() - MOST_SAMPLES);

        auto t0 = std::chrono::steady_clock::now();
        whisper_full_params params = whisper_full_default_params(WHISPER_SAMPLING_GREEDY);
        params.n_threads = threads;
        params.language = language.c_str();
        params.translate = false;
        params.no_context = true;        // each piece on its own: no repeats carried over
        params.no_timestamps = true;
        params.single_segment = true;
        params.print_progress = false;
        params.print_realtime = false;
        params.print_special = false;
        params.print_timestamps = false;
        params.suppress_blank = true;
        params.suppress_nst = true;      // no "[music]" or "(laughs)"
        params.temperature_inc = 0.0f;   // one pass: never a slow retry while live
        if (!prompt.empty()) params.initial_prompt = prompt.c_str();
        // About as many words as fit in what was said (a few a second): a model stuck repeating itself stops there.
        params.max_tokens = std::min(96, static_cast<int>(audio.size() / 16000.0 * 5.0) + 10);
        // Only as much of the 30-second window as was said (50 steps a second, a little extra): a short line costs
        // a fraction of a full window.
        int ctx_steps = static_cast<int>(std::ceil(audio.size() / 320.0)) + 64;
        params.audio_ctx = std::min(1500, std::max(384, ctx_steps));
        std::string text;
        float no_speech = 0.0f;
        if (whisper_full(ctx, params, audio.data(), static_cast<int>(audio.size())) == 0) {
            int n = whisper_full_n_segments(ctx);
            for (int i = 0; i < n; ++i) {
                text += whisper_full_get_segment_text(ctx, i);
                no_speech = std::max(no_speech, whisper_full_get_segment_no_speech_prob(ctx, i));
            }
        }
        auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - t0);
        char tail[96];
        std::snprintf(tail, sizeof tail, ", \"ms\": %lld, \"no_speech\": %.3f}", static_cast<long long>(ms.count()),
                      static_cast<double>(no_speech));
        say("{\"text\": " + json_text(text) + tail);
    }
    whisper_free(ctx);
    return 0;
}

}  // namespace

#ifdef _WIN32
int wmain(int argc, wchar_t **wargv) {
    std::vector<std::string> args;
    std::vector<char *> argv;
    for (int i = 0; i < argc; ++i) {
        int bytes = WideCharToMultiByte(CP_UTF8, 0, wargv[i], -1, nullptr, 0, nullptr, nullptr);
        std::string s(bytes > 0 ? bytes - 1 : 0, '\0');
        WideCharToMultiByte(CP_UTF8, 0, wargv[i], -1, s.data(), bytes, nullptr, nullptr);
        args.push_back(s);
    }
    for (auto &s : args) argv.push_back(s.data());
    return run(argc, argv.data());
}
#else
int main(int argc, char **argv) { return run(argc, argv); }
#endif
