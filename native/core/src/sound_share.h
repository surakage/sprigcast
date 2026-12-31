#pragma once
// Sound encoded once for every output that carries it (writer.cpp encode_sound).
//
// Each recording, stream and clips encoder has its own sound tracks, and each track had an AAC encoder of its own. A
// stream with a recording and clips on two canvases encoded the same mix up to eight times, sixteen after going live
// a second time: two thirds of what those threads cost, about 40% of a core on a fast PC (Dew, 0.7 build 14).
//
// The mixer hands every output the same blocks of BLOCK samples, which is also one AAC frame. So encoders are kept
// apart from the tracks (Chain): the first track to bring a block has it encoded, and the others that bring the same
// block take what came out. Tracks are matched by the sound itself, sample for sample, never by name: a track that
// starts to differ from the chain it follows goes on with another chain that has its sound, or with an encoder of its
// own, which is given the last blocks again first, so what comes out joins up. How finely a block comes out depends a
// little on what the encoder had before (FFmpeg's spends what it saved): that was so between two outputs' own encoders.
// SPRIGCAST_OWN_SOUND_ENCODERS=1: each track its own encoder, as before.
#include "ffmpeg.h"

#include <algorithm>
#include <condition_variable>
#include <cstdint>
#include <cstring>
#include <deque>
#include <functional>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <vector>

namespace sc {

class SoundShare {
  public:
    static constexpr int BLOCK = 1024;           // samples in an AAC frame
    static constexpr size_t KEPT = 64;           // blocks a chain remembers (1.4 s): how far apart its tracks may be
    static constexpr size_t PAST = 8;            // blocks a track remembers, to join up with another encoder
    using Give = std::function<void(AVPacket *)>;  // pts and dts in samples; the bytes are the callee's to copy

    struct Block {
        std::vector<float> stereo;  // interleaved
        uint64_t hash = 1469598103934665603ull;
        bool silent = true;
        explicit Block(const float *from) : stereo(from, from + BLOCK * 2) {
            for (size_t i = 0; i < stereo.size(); i += 2) {
                uint64_t two;
                std::memcpy(&two, &stereo[i], sizeof two);
                hash = (hash ^ two) * 1099511628211ull;
                hash ^= hash >> 32;
                silent = silent && stereo[i] == 0.0f && stereo[i + 1] == 0.0f;
            }
        }
        bool same(const Block &o) const {
            return hash == o.hash && std::memcmp(stereo.data(), o.stereo.data(), stereo.size() * sizeof(float)) == 0;
        }
    };
    using BlockPtr = std::shared_ptr<const Block>;

  private:
    struct Out {
        std::vector<uint8_t> data;  // with FFmpeg's padding after `size` bytes
        int size = 0, flags = 0;
        int64_t pts = 0, dts = 0, duration = 0;
    };
    struct Frame {
        BlockPtr block;
        std::vector<Out> outs;  // what came out when it went in, on the chain's clock
    };
    using FramePtr = std::shared_ptr<const Frame>;

  public:
    // One encoder and the last blocks that went through it. All but `enc` under SoundShare's lock; `enc` belongs to
    // whoever set `coming`.
    struct Chain {
        int kbps = 0;
        bool global = false, broken = false;
        AVCodecContext *enc = nullptr;
        int64_t first = 0;            // the number of frames.front()
        int64_t begun = 0;            // the first number after the lead-in, whose blocks have nothing to hand on
        std::deque<FramePtr> frames;
        BlockPtr coming;              // being encoded now, on a thread that lets the lock go meanwhile
        int64_t next() const { return first + static_cast<int64_t>(frames.size()); }
        ~Chain() {
            if (enc) ffm::ff.avcodec_free_context(&enc);
        }
    };

    // One sound track of one output. Used by its writer's thread only.
    class Track {
      public:
        void setup(int kbps, bool global) {
            kbps_ = kbps;
            global_ = global;
        }
        // Encodes BLOCK samples that begin at `pts` (in samples), or takes them from whoever did.
        void encode(const float *stereo, int64_t pts, const Give &give) {
            auto block = std::make_shared<const Block>(stereo);
            bool shared = false;
            const FramePtr frame = SoundShare::get().take(*this, block, shared);
            ++blocks_;
            if (shared) ++shared_;
            offset_ = pts - at_ * BLOCK;
            hand_on(frame->outs, give);
            past_.push_back(std::move(block));
            if (past_.size() > PAST) past_.pop_front();
        }
        // The last of it: what an encoder still holds when nothing more comes. An encoder of this track's own gives
        // it, since the shared one goes on for the others.
        void finish(const Give &give) {
            if (past_.empty()) return;
            const int64_t end = offset_ + (at_ + 1) * BLOCK;
            Chain own;
            own.enc = open(kbps_, global_);
            std::vector<Out> outs;
            for (const auto &b : past_) feed(own, b.get(), outs);
            feed(own, nullptr, outs);
            offset_ = end - own.first * BLOCK;
            hand_on(outs, give);
            past_.clear();
            chain_.reset();
        }
        uint64_t blocks() const { return blocks_; }
        uint64_t shared() const { return shared_; }

      private:
        friend class SoundShare;
        void hand_on(const std::vector<Out> &outs, const Give &give) {
            for (const Out &o : outs) {
                const int64_t pts = o.pts + offset_;
                // A track that joined a running encoder starts where one of its own would have (one block of
                // lead-in), and one that changed encoders gets no block twice.
                if (given_ ? pts <= last_ : pts < first_pts()) continue;
                given_ = true;
                last_ = pts;
                AVPacket *p = ffm::ff.av_packet_alloc();
                if (!p) throw std::bad_alloc();
                p->data = const_cast<uint8_t *>(o.data.data());
                p->size = o.size;
                p->pts = pts;
                p->dts = o.dts + offset_;
                p->duration = o.duration;
                p->flags = o.flags;
                struct Free {
                    AVPacket *p;
                    ~Free() { ffm::ff.av_packet_free(&p); }
                } free{p};
                give(p);
            }
        }
        int64_t first_pts() const { return begin_ - BLOCK; }

        int kbps_ = 0;
        bool global_ = false, given_ = false, begun_ = false;
        std::shared_ptr<Chain> chain_;
        int64_t at_ = -1;             // the number, in its chain, of the last block taken
        int64_t offset_ = 0;          // from the chain's clock to the track's
        int64_t begin_ = 0, last_ = 0;
        uint64_t blocks_ = 0, shared_ = 0;
        std::deque<BlockPtr> past_;

      public:
        // Where the track's first block goes (once).
        void begin(int64_t pts) {
            if (!begun_) begin_ = pts;
            begun_ = true;
        }
    };

    // Never taken down: a writer's thread may outlive the statics of a process that is closing.
    static SoundShare &get() {
        static SoundShare *one = new SoundShare;
        return *one;
    }

  private:
    std::mutex lock_;
    std::condition_variable done_;
    std::vector<std::weak_ptr<Chain>> chains_;

    static void check(int code, const char *what) {
        if (code < 0) throw std::runtime_error(std::string(what) + ": " + ffm::av_text(code));
    }

    static AVCodecContext *open(int kbps, bool global) {
        const AVCodec *aac = ffm::ff.avcodec_find_encoder(AV_CODEC_ID_AAC);
        if (!aac) throw std::runtime_error("no AAC encoder");
        AVCodecContext *enc = ffm::ff.avcodec_alloc_context3(aac);
        if (!enc) throw std::bad_alloc();
        enc->sample_fmt = AV_SAMPLE_FMT_FLTP;
        enc->sample_rate = 48000;
        ffm::ff.av_channel_layout_default(&enc->ch_layout, 2);
        enc->bit_rate = static_cast<int64_t>(kbps) * 1000;
        enc->time_base = AVRational{1, 48000};
        if (global) enc->flags |= AV_CODEC_FLAG_GLOBAL_HEADER;
        const int r = ffm::ff.avcodec_open2(enc, aac, nullptr);
        if (r < 0 || enc->frame_size != BLOCK) {
            ffm::ff.avcodec_free_context(&enc);
            check(r, "the sound encoder");
            throw std::runtime_error("the sound encoder takes another frame size");
        }
        return enc;
    }

    // One block into a chain's encoder (none: the end), and what comes out. Without a `number`, `first` counts them.
    static void feed(Chain &c, const Block *b, std::vector<Out> &outs, int64_t number = -1) {
        auto &ff = ffm::ff;
        if (b) {
            AVFrame *f = ff.av_frame_alloc();
            if (!f) throw std::bad_alloc();
            struct Free {
                AVFrame *f;
                ~Free() { ff_free(f); }
                static void ff_free(AVFrame *f) { ffm::ff.av_frame_free(&f); }
            } free{f};
            f->format = AV_SAMPLE_FMT_FLTP;
            f->sample_rate = 48000;
            ff.av_channel_layout_default(&f->ch_layout, 2);
            f->nb_samples = BLOCK;
            check(ff.av_frame_get_buffer(f, 0), "a sound frame");
            auto *left = reinterpret_cast<float *>(f->data[0]);
            auto *right = reinterpret_cast<float *>(f->data[1]);
            for (size_t i = 0; i < BLOCK; ++i) {
                left[i] = b->stereo[2 * i];
                right[i] = b->stereo[2 * i + 1];
            }
            f->pts = (number >= 0 ? number : c.first++) * BLOCK;
            check(ff.avcodec_send_frame(c.enc, f), "encoding sound");
        } else {
            check(ff.avcodec_send_frame(c.enc, nullptr), "finishing the sound");
        }
        AVPacket *p = ff.av_packet_alloc();
        if (!p) throw std::bad_alloc();
        struct Free {
            AVPacket *p;
            ~Free() { ffm::ff.av_packet_free(&p); }
        } free{p};
        for (;;) {
            const int r = ff.avcodec_receive_packet(c.enc, p);
            if (r == AVERROR(EAGAIN) || r == AVERROR_EOF) return;
            check(r, "encoding sound");
            Out o;
            o.data.assign(static_cast<size_t>(p->size) + AV_INPUT_BUFFER_PADDING_SIZE, 0);
            if (p->size > 0) std::memcpy(o.data.data(), p->data, static_cast<size_t>(p->size));
            o.size = p->size;
            o.flags = p->flags;
            o.pts = p->pts;
            o.dts = p->dts;
            o.duration = p->duration;
            outs.push_back(std::move(o));
            ff.av_packet_unref(p);
        }
    }

    // Whether the blocks before number `n` of the chain are the track's own last ones, as many as it remembers. Then
    // an encoder's state is as good as one that had the track's sound all along, and changing over isn't heard.
    static bool joins_up(const Chain &c, int64_t n, const Track &t) {
        const auto past = static_cast<int64_t>(t.past_.size());
        if (n - past < c.first) return false;
        for (int64_t i = 1; i <= past; ++i)
            if (!t.past_[static_cast<size_t>(past - i)]->same(*c.frames[static_cast<size_t>(n - i - c.first)]->block))
                return false;
        return true;
    }

    // Another place this block is, or is being made, that the track can go on from.
    std::shared_ptr<Chain> find(const Track &t, const Block &b, int64_t &at) {
        for (auto &w : chains_) {
            auto c = w.lock();
            if (!c || c->broken || c->kbps != t.kbps_ || c->global != t.global_) continue;
            for (int64_t n = c->next() - (c->coming ? 0 : 1); n >= std::max(c->first, c->begun); --n) {
                const Block &have = n == c->next() ? *c->coming : *c->frames[static_cast<size_t>(n - c->first)]->block;
                if (!have.same(b) || !joins_up(*c, n, t)) continue;
                at = n;
                return c;
            }
        }
        return nullptr;
    }

    FramePtr take(Track &t, const BlockPtr &block, bool &shared) {
        std::unique_lock<std::mutex> hold(lock_);
        for (;;) {
            std::shared_ptr<Chain> c = t.chain_;
            const int64_t n = t.at_ + 1;
            if (c && !c->broken && n >= c->first && n < c->next()) {
                const FramePtr f = c->frames[static_cast<size_t>(n - c->first)];
                if (f->block->same(*block)) {
                    t.at_ = n;
                    shared = true;
                    return f;
                }
            } else if (c && !c->broken && n == c->next() && c->coming && c->coming->same(*block)) {
                done_.wait(hold);
                continue;
            }
            // Not made yet by the chain it follows, or that one went another way: somewhere else?
            const bool can_go_on = c && !c->broken && n == c->next() && !c->coming;
            int64_t at = 0;
            if (auto other = find(t, *block, at)) {
                if (at == other->next()) {  // being made: once it's there
                    done_.wait(hold);
                    continue;
                }
                t.chain_ = other;
                t.at_ = at;
                shared = true;
                return other->frames[static_cast<size_t>(at - other->first)];
            }
            if (!can_go_on) {  // an encoder of its own, which others may follow
                c = std::make_shared<Chain>();
                c->kbps = t.kbps_;
                c->global = t.global_;
                chains_.erase(std::remove_if(chains_.begin(), chains_.end(), [](const auto &w) { return w.expired(); }),
                              chains_.end());
                chains_.push_back(c);
            }
            return make(t, c, block, hold, !can_go_on);
        }
    }

    // The next block of a chain, encoded with the lock let go: others that want it wait, all the rest go on.
    FramePtr make(Track &t, const std::shared_ptr<Chain> &c, const BlockPtr &block, std::unique_lock<std::mutex> &hold,
                  bool fresh) {
        c->coming = block;
        if (fresh) {
            // (in the list at once, so a second track with this sound finds it while it's made)
            for (const auto &b : t.past_) {
                auto f = std::make_shared<Frame>();
                f->block = b;
                c->frames.push_back(f);
            }
            c->begun = c->next();
        }
        const int64_t n = c->next();
        const std::vector<FramePtr> before(fresh ? c->frames.begin() : c->frames.end(), c->frames.end());
        hold.unlock();
        auto made = std::make_shared<Frame>();
        made->block = block;
        try {
            if (fresh) {
                c->enc = open(c->kbps, c->global);
                int64_t i = 0;
                std::vector<Out> outs;
                for (const auto &f : before) feed(*c, f->block.get(), outs, i++);
                made->outs = std::move(outs);  // (what was given before is left out by each track)
            }
            feed(*c, block.get(), made->outs, n);
        } catch (...) {
            hold.lock();
            c->broken = true;
            c->coming.reset();
            done_.notify_all();
            throw;
        }
        hold.lock();
        c->coming.reset();
        c->frames.push_back(made);
        while (c->frames.size() > KEPT) {
            c->frames.pop_front();
            ++c->first;
        }
        t.chain_ = c;
        t.at_ = n;
        done_.notify_all();
        return made;
    }
};

}  // namespace sc
