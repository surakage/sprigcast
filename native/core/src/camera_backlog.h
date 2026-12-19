// A camera read through FFmpeg's input whose pictures waited in the device's buffer (dshow's rtbufsize holds
// several) while the reading thread was busy: read one by one after that, every picture stayed as far behind its
// sound as the buffer was full, for as long as reading only kept pace (Mikedog151's VOD, build 19, E2-7110 at 100%
// CPU: "sometimes the sound is ahead of the video"). Each picture's own time (pts) says when the device took it; one
// that comes more than a few frames later than the steadiest pictures did is skipped, so the newer one behind it is
// shown and the picture is back with its sound. Only for pictures that stand alone (MJPEG, raw): nothing after them
// needs them. Off switch: SPRIGCAST_NO_CAMERA_CATCH_UP=1 (media.cpp).
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>

namespace sc {

class CameraBacklog {
public:
    // frame_s: the time between two pictures (0 or less: 1/30 s).
    explicit CameraBacklog(double frame_s) : frame_s_(frame_s > 0 ? frame_s : 1.0 / 30.0) {}

    // How late a picture may come next to the steadiest ones before it counts as waited in the buffer.
    double allowed() const { return std::max(3.0 * frame_s_, 0.1); }

    // now: this machine's clock (s), pts_s: the picture's own time (s). true: skip it.
    bool stale(double now, double pts_s) {
        if (!started_) return start(now, pts_s);
        const double late = (now - first_now_) - (pts_s - first_pts_);
        // The camera's clock jumped (a restart, a pause, a wrapped count): start over from this picture.
        if (std::fabs(late - base_) > JUMP_S) return start(now, pts_s);
        if (late <= base_) {
            base_ = late;
            return finish();
        }
        // The two clocks drift apart a little: the steadiest lateness may creep up (2 ms a second at 30 a second).
        base_ += CREEP * frame_s_;
        const double behind = late - base_;
        if (behind <= allowed()) return finish();
        // Pictures that keep coming that late for 2 s aren't a backlog that reading catches up on (skipping costs
        // nothing, so a real one is gone within a few pictures): that lateness is the new steady one.
        if (++in_row_ > static_cast<int>(2.0 / frame_s_)) {
            base_ = late;
            in_row_ = 0;
            return finish();
        }
        ++run_;
        ++skipped_;
        worst_s_ = std::max(worst_s_, behind);
        return true;
    }

    // After a run of skipped pictures ended: how many and the furthest behind (s); clears them. false: none.
    bool take_run(uint64_t &count, double &worst_s) {
        if (!done_) return false;
        count = done_count_;
        worst_s = done_worst_;
        done_ = false;
        done_count_ = 0;
        done_worst_ = 0;
        return true;
    }

    uint64_t skipped() const { return skipped_; }

private:
    static constexpr double JUMP_S = 5.0;
    static constexpr double CREEP = 0.002;

    bool start(double now, double pts_s) {
        started_ = true;
        first_now_ = now;
        first_pts_ = pts_s;
        base_ = 0;
        in_row_ = 0;
        return finish();
    }

    bool finish() {
        in_row_ = 0;
        if (run_) {
            done_ = true;
            done_count_ += run_;
            done_worst_ = std::max(done_worst_, worst_s_);
            run_ = 0;
            worst_s_ = 0;
        }
        return false;
    }

    double frame_s_;
    bool started_ = false;
    double first_now_ = 0, first_pts_ = 0, base_ = 0;
    int in_row_ = 0;
    uint64_t run_ = 0, skipped_ = 0;
    double worst_s_ = 0;
    bool done_ = false;
    uint64_t done_count_ = 0;
    double done_worst_ = 0;
};

}  // namespace sc
