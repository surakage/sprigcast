// The voice changer on the iPhone (Go Live, Camera): the PC's own pitch and formant shift
// (native/core/src/voice_shift.h) and its effect blocks (src/sprigcast/core/voices.py), written out here because
// the PC runs those through FFmpeg, which the phone hasn't got. Plain C, so Swift can call it.
#pragma once

#ifdef __cplusplus
extern "C" {
#endif

typedef struct sc_voice sc_voice;

/// Can this phone run the block ("echo", "drive", ...)? 1 yes.
int sc_voice_knows(const char *block);

sc_voice *sc_voice_new(void);
void sc_voice_free(sc_voice *v);

/// A new recipe: begin, then each block with its settings, then use (it glides over from the old one). Numbers are
/// kept inside the PC's ranges, and a setting left out keeps the PC's default. Block returns 0 for one it can't run.
void sc_voice_begin(sc_voice *v, float pitch, float formant, float mix, float level);
int sc_voice_block(sc_voice *v, const char *name);
void sc_voice_number(sc_voice *v, const char *setting, int at, double value);  // at: place in a list, else 0
void sc_voice_word(sc_voice *v, const char *setting, const char *value);
void sc_voice_use(sc_voice *v);
/// Glides back to the plain voice, which is passed on untouched and at once.
void sc_voice_off(sc_voice *v);
/// Forgets the sound it holds (the mic was muted: nothing said before may come out after).
void sc_voice_forget(sc_voice *v);

/// `count` samples at 48 kHz, in place. A changed voice comes out the same on both sides.
void sc_voice_run(sc_voice *v, float *left, float *right, int count);

#ifdef __cplusplus
}
#endif
