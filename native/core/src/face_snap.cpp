// A camera leaf's small copies for the face finder (face_snap.h).
#include "face_snap.h"

#include "face_finder.h"

#include <algorithm>
#include <cmath>
#include <map>

namespace sc {

struct FaceSnaps {
    struct Copy {
        ComPtr<ID3D11Texture2D> staging;
        bool busy = false;  // a copy started and not collected yet
        uint64_t scene = 0, source = 0, parent = 0;
        std::array<float, 8> corners{};
        double time = 0;
    };
    struct Leaf {
        Target target;
        Copy copies[2];
        int next = 0;
        uint64_t changed = 0;  // the camera's frame last drawn here
        double used = 0;
    };
    std::map<std::pair<uint64_t, uint64_t>, Leaf> leaves;  // source, scene
    double used = 0;
};

namespace {

void hand_over(sc_device &dev, FaceSnaps::Copy &copy, int width, int height) {
    D3D11_MAPPED_SUBRESOURCE mapped;
    HRESULT hr = dev.context->Map(copy.staging.Get(), 0, D3D11_MAP_READ, D3D11_MAP_FLAG_DO_NOT_WAIT, &mapped);
    if (hr == DXGI_ERROR_WAS_STILL_DRAWING) return;  // next frame
    copy.busy = false;
    if (FAILED(hr)) return;
    face::faces_offer(copy.source, copy.scene, copy.parent, static_cast<const uint8_t *>(mapped.pData), width, height,
                      static_cast<int>(mapped.RowPitch), copy.corners, copy.time);
    dev.context->Unmap(copy.staging.Get(), 0);
}

}  // namespace

void face_collect(sc_device &dev) {
    if (!dev.face_snaps) return;
    FaceSnaps &f = *dev.face_snaps;
    const double now = face::now_seconds();
    for (auto &[key, leaf] : f.leaves) {
        for (auto &copy : leaf.copies) {
            if (copy.busy) hand_over(dev, copy, leaf.target.width, leaf.target.height);
        }
    }
    for (auto it = f.leaves.begin(); it != f.leaves.end();) {
        it = now - it->second.used > 10.0 ? f.leaves.erase(it) : std::next(it);
    }
    if (f.leaves.empty() && now - f.used > 10.0) dev.face_snaps.reset();
}

void face_snap(sc_device &dev, uint64_t source, uint64_t scene, uint64_t parent, double quad_w, double quad_h,
               const std::array<float, 8> &corners, uint64_t changed, double came,
               const FaceDraw &draw) {
    const int side = face::faces_due(source, scene);
    if (side <= 0 || quad_w < 16 || quad_h < 16) return;
    if (!dev.face_snaps) dev.face_snaps = std::make_shared<FaceSnaps>();
    FaceSnaps &f = *dev.face_snaps;
    FaceSnaps::Leaf &leaf = f.leaves[{source, scene}];
    const double now = face::now_seconds();
    leaf.used = f.used = now;
    if (changed && changed == leaf.changed) return;  // the camera has no new picture
    FaceSnaps::Copy &copy = leaf.copies[leaf.next];
    if (copy.busy) return;  // the card hasn't finished the copy before it: skip this look
    // Never larger than the leaf is drawn, the long side `side` at most.
    const double scale = std::min(1.0, side / std::max(quad_w, quad_h));
    const int width = std::max(16, static_cast<int>(std::lround(quad_w * scale)));
    const int height = std::max(16, static_cast<int>(std::lround(quad_h * scale)));
    if (leaf.target.width != width || leaf.target.height != height) {
        if (make_target(dev.device.Get(), width, height, leaf.target) != SC_OK) return;
        for (auto &c : leaf.copies) c = FaceSnaps::Copy();
    }
    if (!copy.staging && make_staging(dev.device.Get(), leaf.target.texture.Get(), copy.staging) != SC_OK) return;
    const float clear[4] = {0, 0, 0, 1};
    dev.context->ClearRenderTargetView(leaf.target.target.Get(), clear);
    draw(leaf.target.target.Get(), width, height);
    dev.context->CopyResource(copy.staging.Get(), leaf.target.texture.Get());
    copy.busy = true;
    copy.source = source;
    copy.scene = scene;
    copy.parent = parent;
    copy.corners = corners;
    copy.time = came > 0 ? came : now;
    leaf.changed = changed;
    leaf.next ^= 1;
}

}  // namespace sc
