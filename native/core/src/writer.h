// What the engine's frame thread needs of a writer (writer.cpp) to hand it frames itself (an output linked to it,
// sc_engine_output_link): a share of the writer's insides that outlives sc_writer_destroy, so a link left behind
// is never a dangling pointer (a writer that is finished or given up just refuses what it is handed).
#pragma once

#include "sprigcore.h"

#include <cstdint>
#include <functional>
#include <memory>

namespace sc {

std::shared_ptr<void> writer_share(sc_writer *w);
// A picture of exactly the writer's size (NV12, rows `width` bytes) for frames first .. last: SC_OK, or one of
// SC_WRITER_DROPPED / SC_WRITER_REFUSED / SC_WRITER_LATE, or SC_ERR_ARGUMENT for a picture of another size.
// May throw (out of memory): the caller is inside a guard.
int writer_feed(const std::shared_ptr<void> &shared, const uint8_t *nv12, int width, int height, int64_t first,
                int64_t last);
// An NV12 texture (ID3D11Texture2D*) of the writer's device and size, for a writer opened with frames on the card:
// SC_OK and `done` is called (on any thread) once the encoder is finished with it; anything else and it wasn't
// taken. SC_ERR_ARGUMENT: not this writer's device or size, or the writer doesn't take frames on the card.
int writer_feed_texture(const std::shared_ptr<void> &shared, void *texture, int64_t first, int64_t last,
                        std::function<void()> done);
// What moved in the next picture handed over (writer_feed / writer_feed_texture), called just before it: count
// boxes (x0, y0, x1, y1) as shares 0..1 of the picture; 0 = nothing known. The encoder spends its bits there
// (x264, x265, NVENC, Quick Sync; others ignore it). Boxes covering most of the picture give no hint.
void writer_regions(const std::shared_ptr<void> &shared, const float *boxes, int count);
bool writer_on_card(const std::shared_ptr<void> &shared);
int64_t writer_last(const std::shared_ptr<void> &shared);  // the newest frame number taken (-1: none)
bool writer_size(const std::shared_ptr<void> &shared, int *width, int *height);
// The engine lets go of this ID3D11Device (it rebuilds its own): every writer whose encoder is on it moves to
// memory at its next step (the file goes on), so nothing keeps the old device alive until the recording ends.
void writers_leave_device(void *device);

}  // namespace sc
