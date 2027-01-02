// FaceFx.kt's native half: one facefx::Fx per Go Live (LiveGl's), its handle a long.
#include "facefx.h"

#include <android/log.h>
#include <jni.h>

#include <string>

namespace sc {  // the engine's log lines (face_finder.cpp: a model it can't read) go to the phone's log
void log_line(int, const std::string &message) {
    __android_log_print(ANDROID_LOG_INFO, "SprigFaces", "%s", message.c_str());
}
}  // namespace sc

#define FX(name) Java_com_slothbloom_sprigcast_1companion_FaceFx_##name

namespace {
struct Handle {  // the handle FaceFx.kt keeps: the face drawing, and the fruit picked (if any)
    facefx::Fx fx;
    facefx::Fruit fruit;
    bool has_fruit = false;
    facefx::Critter critter;
    bool has_critter = false;
};
Handle &of(jlong h) { return *reinterpret_cast<Handle *>(h); }
}  // namespace

extern "C" {

JNIEXPORT jlong JNICALL FX(nativeNew)(JNIEnv *, jclass) { return reinterpret_cast<jlong>(new Handle()); }

JNIEXPORT void JNICALL FX(nativeFree)(JNIEnv *, jclass, jlong fx) { delete &of(fx); }

JNIEXPORT jboolean JNICALL FX(nativeDue)(JNIEnv *, jclass, jlong fx, jdouble time, jdouble rate) {
    return of(fx).fx.due(time, rate) ? JNI_TRUE : JNI_FALSE;
}

// rgba: a direct ByteBuffer, its first row the picture's top
JNIEXPORT void JNICALL FX(nativeOffer)(JNIEnv *env, jclass, jlong fx, jobject rgba, jint w, jint h, jdouble time) {
    auto *bytes = static_cast<const uint8_t *>(env->GetDirectBufferAddress(rgba));
    if (bytes) of(fx).fx.offer(bytes, w, h, w * 4, time);
}

JNIEXPORT jint JNICALL FX(nativeDraw)(JNIEnv *, jclass, jlong fx, jint camera, jint w, jint h, jdouble time,
                                      jfloat smooth, jfloat eyes, jfloat under, jfloat glow, jint makeup, jfloat makeupOpacity,
                                      jint paint, jfloat opacity, jfloat light) {
    facefx::Look look;
    look.smooth = smooth, look.eyes = eyes, look.under = under, look.glow = glow;
    look.makeup = static_cast<unsigned>(makeup);
    look.makeup_opacity = makeupOpacity;
    look.paint = static_cast<unsigned>(paint);
    look.premultiplied = true;  // (GLUtils uploads Android's bitmaps as they are: premultiplied)
    look.paint_opacity = opacity;
    look.light = light;
    if (of(fx).has_fruit) look.fruit = &of(fx).fruit;
    if (of(fx).has_critter) look.critter = &of(fx).critter;
    return of(fx).fx.draw(static_cast<unsigned>(camera), w, h, look, time);
}

// The fruit (textures: its pictures, uploaded; meta: box w, h, fit, tall, face x, y, body, skin r, g, b, turn most;
// each picture: yaw, nod, left, right), or none (textures empty).
JNIEXPORT void JNICALL FX(nativeFruit)(JNIEnv *env, jclass, jlong fx, jintArray textures, jfloatArray meta,
                                       jfloatArray pictures) {
    Handle &h = of(fx);
    const jsize n = textures ? env->GetArrayLength(textures) : 0;
    h.has_fruit = false;
    h.fruit = facefx::Fruit();
    if (n <= 0 || !meta || !pictures || env->GetArrayLength(meta) < 11 || env->GetArrayLength(pictures) < n * 4) return;
    jint *t = env->GetIntArrayElements(textures, nullptr);
    jfloat *m = env->GetFloatArrayElements(meta, nullptr);
    jfloat *p = env->GetFloatArrayElements(pictures, nullptr);
    facefx::Fruit &f = h.fruit;
    f.box_w = m[0], f.box_h = m[1], f.fit = m[2], f.tall = m[3], f.face_x = m[4], f.face_y = m[5], f.body = m[6];
    f.skin[0] = m[7], f.skin[1] = m[8], f.skin[2] = m[9];
    f.turn_most = static_cast<int>(m[10]);
    for (jsize i = 0; i < n; ++i) {
        facefx::Fruit::Picture pic;
        pic.texture = static_cast<unsigned>(t[i]);
        pic.yaw = static_cast<int>(p[i * 4]), pic.nod = static_cast<int>(p[i * 4 + 1]);
        pic.left = p[i * 4 + 2], pic.right = p[i * 4 + 3];
        f.pictures.push_back(pic);
    }
    env->ReleaseIntArrayElements(textures, t, JNI_ABORT);
    env->ReleaseFloatArrayElements(meta, m, JNI_ABORT);
    env->ReleaseFloatArrayElements(pictures, p, JNI_ABORT);
    h.has_fruit = true;
}

// The critter's ears and mane (ears: a texture and w, h, pivot x, y, box h, side, size, spread, lift each; mane: its
// texture or 0, and w, h, eye x, eye y, gap, snug; bounce in degrees, flick 0/1), or none (ears null and mane 0).
JNIEXPORT void JNICALL FX(nativeCritter)(JNIEnv *env, jclass, jlong fx, jintArray ears, jfloatArray earMeta, jint mane,
                                         jfloatArray maneMeta, jfloat bounce, jboolean flick) {
    Handle &h = of(fx);
    h.has_critter = false;
    h.critter = facefx::Critter();
    const jsize n = ears ? env->GetArrayLength(ears) : 0;
    if (n > 0 && earMeta && env->GetArrayLength(earMeta) >= n * 9) {
        jint *t = env->GetIntArrayElements(ears, nullptr);
        jfloat *m = env->GetFloatArrayElements(earMeta, nullptr);
        for (jsize i = 0; i < n; ++i) {
            facefx::Critter::Ear e;
            const jfloat *v = m + i * 9;
            e.texture = static_cast<unsigned>(t[i]);
            e.w = v[0], e.h = v[1], e.pivot_x = v[2], e.pivot_y = v[3], e.box_h = v[4];
            e.side = v[5], e.size = v[6], e.spread = v[7], e.lift = v[8];
            h.critter.ears.push_back(e);
        }
        env->ReleaseIntArrayElements(ears, t, JNI_ABORT);
        env->ReleaseFloatArrayElements(earMeta, m, JNI_ABORT);
    }
    if (mane && maneMeta && env->GetArrayLength(maneMeta) >= 6) {
        jfloat *m = env->GetFloatArrayElements(maneMeta, nullptr);
        facefx::Critter &c = h.critter;
        c.mane = static_cast<unsigned>(mane);
        c.mane_w = m[0], c.mane_h = m[1], c.mane_eye_x = m[2], c.mane_eye_y = m[3], c.mane_gap = m[4], c.mane_snug = m[5];
        env->ReleaseFloatArrayElements(maneMeta, m, JNI_ABORT);
    }
    h.critter.bounce = bounce;
    h.critter.flick = flick == JNI_TRUE;
    h.has_critter = !h.critter.ears.empty() || h.critter.mane != 0;
}

JNIEXPORT jfloat JNICALL FX(nativeSkin)(JNIEnv *, jclass, jlong fx) { return of(fx).fx.skin(); }
JNIEXPORT jfloat JNICALL FX(nativeDim)(JNIEnv *, jclass, jlong fx) { return of(fx).fx.dim(); }

JNIEXPORT jdouble JNICALL FX(nativeLookMs)(JNIEnv *, jclass, jlong fx) {
    return of(fx).fx.look_ms();
}

JNIEXPORT void JNICALL FX(nativeStartAgain)(JNIEnv *, jclass, jlong fx, jdouble time) { of(fx).fx.start_again(time); }

JNIEXPORT jint JNICALL FX(nativeHeld)(JNIEnv *, jclass, jlong fx, jdouble gap) { return of(fx).fx.held(gap); }

JNIEXPORT jboolean JNICALL FX(nativeSeen)(JNIEnv *, jclass, jlong fx, jdouble time) {
    return of(fx).fx.seen(time) ? JNI_TRUE : JNI_FALSE;
}

JNIEXPORT void JNICALL FX(nativeReleaseGl)(JNIEnv *, jclass, jlong fx) {
    of(fx).fx.release_gl();
}
}
