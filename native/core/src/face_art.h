// What the Direct3D engine draws on faces with (face_draw.h): the shaders, their buffers and each camera's room.
#pragma once

#include "face_draw.h"
#include "internal.h"

namespace sc {

struct FaceArt {
    ComPtr<ID3D11VertexShader> vs;
    ComPtr<ID3D11PixelShader> ps;
    ComPtr<ID3D11InputLayout> layout;
    ComPtr<ID3D11Buffer> constants, vertices, corners;
    UINT vertices_room = 0, corners_room = 0;  // bytes
    ComPtr<ID3D11SamplerState> clamp;
    bool failed = false;
    struct Room {
        Target target;       // what was seen behind the person: colours x how sure, how sure
        double used = 0;
        uint64_t frame = 0;  // the engine frame it was last added to
    };
    std::unordered_map<uint64_t, Room> rooms;  // by camera
    face::Shape shape;                         // kept: no allocation each frame
};

// Made on first use. False when the card refuses (said once in the log). The device's lock must be held, here and below.
bool face_art_ready(sc_device &dev);
// Draws `shape` onto the bound target with textures paint, camera, person, room (null: none). Leaves
// the shaders, buffers and samplers changed (the caller sets its own again) and no texture bound.
void face_art_draw(sc_device &dev, const face::Shape &shape, const face::Numbers &numbers,
                   ID3D11ShaderResourceView *const (&textures)[4]);
void face_art_rest(sc_device &dev, double now);  // rooms not used for a while go

}  // namespace sc
