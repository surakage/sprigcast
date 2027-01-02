// Go Live's Face tab on the iPhone (Camera): beauty and face paint on the camera's picture, drawn by the same code as
// Android's (android/app/src/main/cpp/facefx.h: the PC's own face finder and face drawing). This file only brings the
// camera's picture in and the finished one out, on the graphics chip. Plain C, so Swift can call it.
//
// iOS closes an app that draws with OpenGL while it's off the screen, so sc_faces_rest must come before that: it lets
// go of everything on the graphics chip, and nothing is drawn until sc_faces_rest(f, 0).
#pragma once

#include <CoreVideo/CoreVideo.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct sc_faces sc_faces;

/// Can this phone draw it (OpenGL ES 3)? 1 yes.
int sc_faces_can(void);
/// Where the lines for the phone's log go. Set once, before the first sc_faces_new.
void sc_faces_log_to(void (*line)(const char *words));

sc_faces *sc_faces_new(void);
void sc_faces_free(sc_faces *f);

/// The touch-up, 0 to 1 each. Any thread, as the ones below.
void sc_faces_touch(sc_faces *f, float smooth, float eyes, float under, float glow);
/// How strong the makeup and the filter's paint are (0 to 1), and how much the paint takes the face's own light (0 to 2).
void sc_faces_strength(sc_faces *f, float makeup, float paint, float light);
/// A picture on the face: slot 0 the makeup, 1 the filter. `deep`: its copy for deep skin. Premultiplied RGBA with its
/// top row first, or NULL for none.
void sc_faces_picture(sc_faces *f, int slot, int deep, const uint8_t *rgba, int width, int height);

/// A fruit to become, in place of all the above (facefx::Fruit). `about`: box w, h, fit, tall, face x, y, body, skin r,
/// g, b (0 to 1), degrees it turns at most. Then each of its pictures: the turn and nod it was drawn at, and its own
/// edges at the face's height (-1: not known). `use` 1 puts it on, 0 takes any fruit off.
void sc_faces_fruit(sc_faces *f, const float about[11]);
void sc_faces_fruit_picture(sc_faces *f, const uint8_t *rgba, int width, int height, int yaw, int nod, float left,
                            float right);
void sc_faces_fruit_use(sc_faces *f, int use);

/// A critter's ears and mane, drawn under the filter's paint (facefx::Critter): how far the ears swing (degrees) and
/// whether they flick. Then each ear, `about`: its w, h, where it grows from x, y, box h, side, size, spread, lift; and
/// a mane, `about`: its w, h, the eyes' middle x, y, the gap between them, snug. `use` 1 puts it on, 0 takes it off.
void sc_faces_critter(sc_faces *f, float bounce, int flick);
void sc_faces_critter_ear(sc_faces *f, const uint8_t *rgba, int width, int height, const float about[9]);
void sc_faces_critter_mane(sc_faces *f, const uint8_t *rgba, int width, int height, const float about[6]);
void sc_faces_critter_use(sc_faces *f, int use);

/// Told, from inside sc_faces_frame, when a face is found (1), or has been lost for 0.4 s (0).
void sc_faces_on_seen(sc_faces *f, void (*seen)(void *with, int found), void *with);

void sc_faces_rest(sc_faces *f, int on);

/// Another camera, or the phone turned: none of the pictures kept so far is shown, and the face is looked for again.
void sc_faces_fresh(sc_faces *f);

/// None of the pictures kept so far is shown (the stream gets the camera again after Stand By or a Privacy Lock).
void sc_faces_forget(sc_faces *f);

/// What sc_faces_frame did.
enum {
    SC_FACES_NONE = 0,  // no look is on, or it can't be drawn: show the camera's own picture
    SC_FACES_DONE = 1,  // `out` is the picture to show, taken at `at`
    SC_FACES_WAIT = 2,  // the first few pictures are still being kept: show and send nothing for this one
};

/// The camera's picture (upright, 32BGRA), taken at `time` (seconds on any clock that goes up). What comes back is the
/// one from a moment before, with its own time: its face has been looked at by then, so the filter sits on the face as it
/// is in that very picture. Times handed back only go up. One thread at a time.
int sc_faces_frame(sc_faces *f, CVPixelBufferRef camera, double time, CF_RETURNS_RETAINED CVPixelBufferRef *out,
                   double *at);

#ifdef __cplusplus
}
#endif
