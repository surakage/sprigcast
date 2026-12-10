// Next-level item 12 (instant start): compiled shaders kept on disk between runs, so a look (an item's own shader,
// the Prism plugin) compiled once isn't compiled again at every start. The folder comes from
// SPRIGCAST_SHADER_CACHE (sprigcore.py sets it to the app's "Shader cache" folder); none set, nothing is kept.
// Each file holds the text it was made from (key) and the compiled code: a file for other text, from another
// compiler, or cut short is never used. Off: SPRIGCAST_NO_SHADER_CACHE=1.
#pragma once

#include <cstdint>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <string>
#include <system_error>
#include <vector>

#if defined(_WIN32)
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#else
#include <cstdlib>
#endif

namespace sc::shader_cache {

constexpr size_t MAX_FILES = 256;  // more than this: the folder is emptied and fills again with what is used
constexpr char MAGIC[8] = {'S', 'C', 'S', 'H', 'A', 'D', 'E', '1'};

inline std::string env(const char *name) {
#if defined(_WIN32)
    char value[1024];  // the process's own block: Python's os.environ sets it there
    const DWORD n = GetEnvironmentVariableA(name, value, sizeof value);
    return n > 0 && n < sizeof value ? std::string(value, n) : std::string();
#else
    const char *value = std::getenv(name);
    return value ? std::string(value) : std::string();
#endif
}

inline bool on() {
    const std::string off = env("SPRIGCAST_NO_SHADER_CACHE");
    return off.empty() || off == "0";
}

inline std::filesystem::path folder() {
    const std::string utf8 = env("SPRIGCAST_SHADER_CACHE");
    if (utf8.empty() || !on()) return {};
    return std::filesystem::path(std::u8string(utf8.begin(), utf8.end()));
}

inline uint64_t fnv1a(const std::string &text) {
    uint64_t h = 1469598103934665603ull;
    for (unsigned char c : text) {
        h ^= c;
        h *= 1099511628211ull;
    }
    return h;
}

inline std::filesystem::path file_for(const std::filesystem::path &dir, const std::string &key) {
    char name[32];
    std::snprintf(name, sizeof name, "%016llx.shader", static_cast<unsigned long long>(fnv1a(key)));
    return dir / name;
}

// The code kept for `key` (the shader's text with what it was compiled as and by): false when there is none.
inline bool load(const std::string &key, std::vector<uint8_t> &code) {
    const std::filesystem::path dir = folder();
    if (dir.empty()) return false;
    std::ifstream in(file_for(dir, key), std::ios::binary);
    if (!in) return false;
    char magic[8] = {};
    uint64_t key_size = 0, code_size = 0;
    in.read(magic, sizeof magic);
    in.read(reinterpret_cast<char *>(&key_size), sizeof key_size);
    if (!in || std::memcmp(magic, MAGIC, sizeof magic) != 0 || key_size != key.size()) return false;
    std::string stored(key.size(), '\0');
    in.read(stored.data(), static_cast<std::streamsize>(stored.size()));
    if (!in || stored != key) return false;  // another shader with the same hash
    in.read(reinterpret_cast<char *>(&code_size), sizeof code_size);
    if (!in || code_size == 0 || code_size > (64u << 20)) return false;
    code.resize(static_cast<size_t>(code_size));
    in.read(reinterpret_cast<char *>(code.data()), static_cast<std::streamsize>(code.size()));
    if (!in || in.gcount() != static_cast<std::streamsize>(code.size())) {
        code.clear();
        return false;
    }
    return true;
}

// Keeps `code` for `key`: written to a file of its own first and then put in place, so a run stopped halfway
// leaves no half file. Never fails loudly: a cache that can't be written is only slower.
inline void save(const std::string &key, const uint8_t *code, size_t size) {
    const std::filesystem::path dir = folder();
    if (dir.empty() || !code || size == 0) return;
    static std::mutex lock;
    std::lock_guard<std::mutex> hold(lock);
    std::error_code ec;
    std::filesystem::create_directories(dir, ec);
    size_t files = 0;
    for (std::filesystem::directory_iterator it(dir, ec), end; !ec && it != end; it.increment(ec))
        if (it->path().extension() == ".shader") ++files;
    if (files >= MAX_FILES) {
        for (std::filesystem::directory_iterator it(dir, ec), end; !ec && it != end; it.increment(ec)) {
            std::error_code gone;
            if (it->path().extension() == ".shader") std::filesystem::remove(it->path(), gone);
        }
    }
    const std::filesystem::path path = file_for(dir, key);
    std::filesystem::path part = path;
    part += ".part";
    {
        std::ofstream out(part, std::ios::binary | std::ios::trunc);
        if (!out) return;
        const uint64_t key_size = key.size(), code_size = size;
        out.write(MAGIC, sizeof MAGIC);
        out.write(reinterpret_cast<const char *>(&key_size), sizeof key_size);
        out.write(key.data(), static_cast<std::streamsize>(key.size()));
        out.write(reinterpret_cast<const char *>(&code_size), sizeof code_size);
        out.write(reinterpret_cast<const char *>(code), static_cast<std::streamsize>(size));
        if (!out) {
            out.close();
            std::filesystem::remove(part, ec);
            return;
        }
    }
    std::filesystem::rename(part, path, ec);
    if (ec) std::filesystem::remove(part, ec);
}

}  // namespace sc::shader_cache
