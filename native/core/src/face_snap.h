// The face finder's way in on Direct3D (face_finder.h): a wanted camera leaf, drawn small and upright into a target
// of its own as the compositor draws the live canvas, then copied back to the processor without waiting for the
// card (the copy is collected a frame or two later, never waited for on the frame thread). Nothing is made until
// a look is due, and everything is let go of 10 seconds after the last one.
#pragma once

#include "internal.h"

#include <array>
#include <functional>

namespace sc {

struct FaceSnaps;  // face_snap.cpp: each leaf's small target and its two copies

// Draws the leaf into `target` (width x height, cleared first) with the compositor's own drawing.
using FaceDraw = std::function<void(ID3D11RenderTargetView *target, int width, int height)>;

// While the compositor draws live bloom `scene`: the leaf showing `source`, `quad_w` x `quad_h` canvas pixels big,
// drawn into `parent`'s picture at `corners` (top left, top right, bottom left, bottom right; 0 to 1 of it), whose
// camera's picture is number `changed` and came in at `came` (0: not known, the look's own time is given). Draws and starts a copy only when the finder wants one and the
// camera has a new picture. The device's lock must be held; the render target is left unset.
void face_snap(sc_device &dev, uint64_t source, uint64_t scene, uint64_t parent, double quad_w, double quad_h,
               const std::array<float, 8> &corners, uint64_t changed, double came,
               const FaceDraw &draw);
// Once a frame, before drawing: hands every copy the card has finished to the finder, and lets go of all of it
// after 10 seconds with no look. The device's lock must be held.
void face_collect(sc_device &dev);

}  // namespace sc
