// Recordings written in big steps (N20): kinder to a hard disk than FFmpeg's 32 KB writes.
//
// big_open puts a plain file behind an AVIOContext with a 4 MB buffer, so the disk sees few large writes instead of
// many small ones, and reserves room ahead in 64 MB steps (without growing the file's size), so a long recording
// lands in few pieces on the disk. Reserving is best effort: where the system can't, the file is written as usual.
// Anything that isn't a plain path (a URL), or SPRIGCAST_NO_BIG_WRITES=1, uses avio_open2 as before.
//
// close_output closes either kind: call it wherever ff.avio_closep closed a file the writer opened.
#pragma once

#include "ffmpeg.h"

#include <cerrno>
#include <cstdint>
#include <cstring>
#include <string>

#ifdef _WIN32
#  ifndef WIN32_LEAN_AND_MEAN
#    define WIN32_LEAN_AND_MEAN
#  endif
#  include <windows.h>
#  include <fcntl.h>
#  include <io.h>
#  include <share.h>
#  include <sys/stat.h>
#else
#  include <fcntl.h>
#  include <sys/stat.h>
#  include <unistd.h>
#endif

namespace sc {
using ffm::ff;

constexpr int BIG_BUFFER = 4 << 20;            // bytes held before one write
constexpr int64_t BIG_RESERVE = 64ll << 20;    // room reserved ahead, in steps this big

struct BigFile {
    int fd = -1;
    int64_t at = 0;        // where the next write goes
    int64_t end = 0;       // the file's size (what's been written)
    int64_t reserved = 0;  // room reserved on the disk so far
    bool reserving = true;
};

inline bool big_wanted(const std::string &path) {
    return !path.empty() && path.find("://") == std::string::npos && path.rfind("pipe:", 0) != 0;
}

// Room on the disk up to `upto` bytes, the file's size unchanged. False where the system can't (then not again).
inline bool big_reserve(BigFile &f, int64_t upto) {
#if defined(_WIN32)
    FILE_ALLOCATION_INFO room{};
    room.AllocationSize.QuadPart = upto;
    const HANDLE h = reinterpret_cast<HANDLE>(_get_osfhandle(f.fd));
    return h != INVALID_HANDLE_VALUE && SetFileInformationByHandle(h, FileAllocationInfo, &room, sizeof room);
#elif defined(__APPLE__)
    fstore_t room{};
    room.fst_flags = F_ALLOCATECONTIG | F_ALLOCATEALL;
    room.fst_posmode = F_PEOFPOSMODE;
    room.fst_offset = 0;
    room.fst_length = upto - f.reserved;
    if (fcntl(f.fd, F_PREALLOCATE, &room) == -1) {
        room.fst_flags = F_ALLOCATEALL;  // not in one piece, then: still fewer pieces
        if (fcntl(f.fd, F_PREALLOCATE, &room) == -1) return false;
    }
    return true;
#elif defined(__linux__)
    return fallocate(f.fd, FALLOC_FL_KEEP_SIZE, f.reserved, upto - f.reserved) == 0;
#else
    (void)f;
    (void)upto;
    return false;
#endif
}

#if LIBAVFORMAT_VERSION_MAJOR >= 61
inline int big_write(void *opaque, const uint8_t *data, int size) {
#else
inline int big_write(void *opaque, uint8_t *data, int size) {
#endif
    auto &f = *static_cast<BigFile *>(opaque);
    if (f.reserving && f.at + size > f.reserved) {
        const int64_t upto = ((f.at + size) / BIG_RESERVE + 1) * BIG_RESERVE;
        if (big_reserve(f, upto))
            f.reserved = upto;
        else
            f.reserving = false;
    }
    int done = 0;
    while (done < size) {
#ifdef _WIN32
        const int n = _write(f.fd, data + done, static_cast<unsigned>(size - done));
#else
        const ssize_t n = ::write(f.fd, data + done, static_cast<size_t>(size - done));
#endif
        if (n < 0) {
            if (errno == EINTR) continue;
            return AVERROR(errno ? errno : EIO);
        }
        if (n == 0) return AVERROR(ENOSPC);
        done += static_cast<int>(n);
    }
    f.at += size;
    if (f.at > f.end) f.end = f.at;
    return size;
}

inline int64_t big_seek(void *opaque, int64_t offset, int whence) {
    auto &f = *static_cast<BigFile *>(opaque);
    if (whence & AVSEEK_SIZE) return f.end;
    whence &= ~AVSEEK_FORCE;
    int64_t to = offset;
    if (whence == SEEK_CUR) to = f.at + offset;
    else if (whence == SEEK_END) to = f.end + offset;  // the written size: reserved room isn't the file
    else if (whence != SEEK_SET) return AVERROR(EINVAL);
    if (to < 0) return AVERROR(EINVAL);
#ifdef _WIN32
    if (_lseeki64(f.fd, to, SEEK_SET) < 0) return AVERROR(errno);
#else
    if (::lseek(f.fd, static_cast<off_t>(to), SEEK_SET) < 0) return AVERROR(errno);
#endif
    f.at = to;
    return to;
}

// A file for writing behind a big buffer, or nullptr (and `why`) when it can't be opened.
inline AVIOContext *big_open(const std::string &path, std::string &why) {
    auto *f = new BigFile;
#ifdef _WIN32
    const int n = MultiByteToWideChar(CP_UTF8, 0, path.c_str(), -1, nullptr, 0);
    std::wstring wide(n > 0 ? static_cast<size_t>(n) : 1, L'\0');
    if (n > 0) MultiByteToWideChar(CP_UTF8, 0, path.c_str(), -1, wide.data(), n);
    if (_wsopen_s(&f->fd, wide.c_str(), _O_WRONLY | _O_CREAT | _O_TRUNC | _O_BINARY, _SH_DENYNO,
                  _S_IREAD | _S_IWRITE) != 0)
        f->fd = -1;  // (shared like FFmpeg's own: MP4 faststart reads the file again while it's open)
#else
    f->fd = ::open(path.c_str(), O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0666);
#endif
    if (f->fd < 0) {
        why = "error " + std::to_string(errno);
        delete f;
        return nullptr;
    }
    auto *buffer = static_cast<unsigned char *>(ff.av_malloc(BIG_BUFFER));
    AVIOContext *pb = buffer ? ff.avio_alloc_context(buffer, BIG_BUFFER, 1, f, nullptr, big_write, big_seek) : nullptr;
    if (!pb) {
        if (buffer) ff.av_free(buffer);
#ifdef _WIN32
        _close(f->fd);
#else
        ::close(f->fd);
#endif
        delete f;
        why = "no memory for the write buffer";
        return nullptr;
    }
    return pb;
}

inline bool is_big(const AVIOContext *pb) { return pb && pb->write_packet == big_write; }

// Closes a file from big_open or avio_open2; flushes what's held first. Reserved room past the end is given back when
// the file closes (Windows, macOS) or by trimming it to its size (Linux).
inline int close_output(AVIOContext **pb) {
    if (!pb || !*pb) return 0;
    if (!is_big(*pb)) return ff.avio_closep(pb);
    AVIOContext *s = *pb;
    ff.avio_flush(s);
    const int failed = s->error;
    auto *f = static_cast<BigFile *>(s->opaque);
    ff.av_free(s->buffer);
    s->buffer = nullptr;
    ff.avio_context_free(pb);
    int closed = 0;
    if (f) {
#ifdef _WIN32
        closed = _close(f->fd);
#else
        if (f->reserved > f->end && ::ftruncate(f->fd, static_cast<off_t>(f->end)) != 0) {
        }  // gives reserved blocks past the end back where the file system keeps them
        closed = ::close(f->fd);
#endif
        delete f;
    }
    if (failed < 0) return failed;
    return closed < 0 ? AVERROR(EIO) : 0;
}

// Opens `path` for the muxer: big writes where they apply, else avio_open2 as before.
// `big` false: SPRIGCAST_NO_BIG_WRITES=1 (read by the caller, which sees Python's variables on Windows).
inline int open_output(AVIOContext **pb, const std::string &path, const AVIOInterruptCB *stop, bool big) {
    if (big && big_wanted(path)) {
        std::string why;
        if ((*pb = big_open(path, why))) return 0;
    }
    return ff.avio_open2(pb, path.c_str(), AVIO_FLAG_WRITE, stop, nullptr);
}

}  // namespace sc
