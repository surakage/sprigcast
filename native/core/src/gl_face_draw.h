// What the OpenGL engine draws on faces with (face_draw.h): the program, its buffers and each camera's room.
#pragma once

#include "face_draw.h"
#include "gl_internal.h"

namespace sc::gl {

struct FaceArt {
    Program program;
    GLuint corners = 0;     // the index buffer (program.vbo holds the vertices)
    bool failed = false;
    struct Room {
        Target target;      // what was seen behind the person: colours x how sure, how sure
        double used = 0;
        uint64_t frame = 0;  // the engine frame it was last added to
    };
    std::unordered_map<uint64_t, Room> rooms;  // by camera
    sc::face::Shape shape;                     // kept: no allocation each frame
};

// Made on first use. False when the driver refuses the program (said once in the log).
bool face_art_ready(sc_device &dev);
// Draws `shape` onto the bound framebuffer with textures paint, camera, person, room (0: none).
// Leaves the program, the buffers and units 0 to 3 changed: the caller sets its own again.
void face_art_draw(sc_device &dev, const sc::face::Shape &shape, const sc::face::Numbers &numbers,
                   const GLuint (&textures)[4]);
// Rooms not used for a while go. The context must be current.
void face_art_rest(sc_device &dev, double now);
void face_art_release(sc_device &dev);

}  // namespace sc::gl
