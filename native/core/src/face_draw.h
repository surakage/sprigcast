// Pictures drawn on a face, inside a source's draw list (sc_source_draws_faces, core/drawn.py): what both engines
// share. The Critter Faces plugin's face paint is a flat face map stretched over the 468 face mesh points; its
// fruit keeps the streamer's own eyes, brows and mouth, cut from the camera with soft edges; and the streamer under
// the fruit is covered with the room behind them. Here: the triangles, made on the processor (a few hundred small
// ones, about 20 us), and the numbers the shaders (shader_face.h) read.
#pragma once

#include "face_map.h"
#include "sprigcore.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>

namespace sc::face {

static_assert(SC_FACE_POINTS == MAP_POINTS, "one face map");

struct Vertex {
    float x, y;        // the list's pixels
    float u, v;        // on the face map; unused for the camera's own picture
    float cu, cv;      // on the camera's picture
    float edge, core;  // 0 at a soft edge to 1 inside; 1: the camera as it is, 0: the skin round it, tinted
};

struct Shape {
    std::vector<Vertex> vertices;
    std::vector<uint16_t> corners;
    void clear() {
        vertices.clear();
        corners.clear();
    }
};

// The shader's numbers, the same for Direct3D and OpenGL (shader_face.h `k`).
struct Numbers {
    float k[7][4] = {};
};
enum { DRAW_PAINT = 1, DRAW_PARTS = 2, DRAW_HIDE = 3, DRAW_ROOM = 4 };  // DRAW_ROOM: into the room's own picture

// The camera leaf's four corners on the camera's picture (its crop and flip): top left, top right, bottom left.
struct LeafSpot {
    float u[3] = {0, 1, 0}, v[3] = {0, 0, 1};
};

// List pixels -> the camera's u, v: a plain stretch, turn and shift, the best one for all the points together.
struct ToCamera {
    double a[6] = {0, 0, 0, 0, 0, 0};
    bool ok = false;
    void at(float x, float y, float &u, float &v) const {
        u = static_cast<float>(a[0] * x + a[1] * y + a[2]);
        v = static_cast<float>(a[3] * x + a[4] * y + a[5]);
    }
};

inline ToCamera to_camera(const sc_face_draw &f, const LeafSpot &leaf) {
    ToCamera out;
    double mx = 0, my = 0, mu = 0, mv = 0;
    const auto seen = [&](int i, double &u, double &v) {
        const double x = f.seen[i * 2], y = f.seen[i * 2 + 1];
        u = leaf.u[0] + x * (double(leaf.u[1]) - leaf.u[0]) + y * (double(leaf.u[2]) - leaf.u[0]);
        v = leaf.v[0] + x * (double(leaf.v[1]) - leaf.v[0]) + y * (double(leaf.v[2]) - leaf.v[0]);
    };
    for (int i = 0; i < MAP_POINTS; ++i) {
        double u, v;
        seen(i, u, v);
        mx += f.points[i * 3];
        my += f.points[i * 3 + 1];
        mu += u;
        mv += v;
    }
    mx /= MAP_POINTS, my /= MAP_POINTS, mu /= MAP_POINTS, mv /= MAP_POINTS;
    double xx = 0, xy = 0, yy = 0, xu = 0, yu = 0, xv = 0, yv = 0;
    for (int i = 0; i < MAP_POINTS; ++i) {
        double u, v;
        seen(i, u, v);
        const double x = f.points[i * 3] - mx, y = f.points[i * 3 + 1] - my;
        u -= mu, v -= mv;
        xx += x * x, xy += x * y, yy += y * y;
        xu += x * u, yu += y * u, xv += x * v, yv += y * v;
    }
    const double det = xx * yy - xy * xy;
    if (!(det > 1e-6)) return out;  // all on a line, or not a number
    out.a[0] = (xu * yy - yu * xy) / det;
    out.a[1] = (yu * xx - xu * xy) / det;
    out.a[2] = mu - out.a[0] * mx - out.a[1] * my;
    out.a[3] = (xv * yy - yv * xy) / det;
    out.a[4] = (yv * xx - xv * xy) / det;
    out.a[5] = mv - out.a[3] * mx - out.a[4] * my;
    out.ok = true;
    return out;
}

// The face map over the mesh. Triangles turned away are left out, and the rest go farthest first, so the nose
// covers the cheek behind it when the head turns: no depth buffer (4 MB for a canvas) for one small face.
inline void paint_shape(const sc_face_draw &f, const ToCamera &camera, Shape &out) {
    out.clear();
    out.vertices.resize(MAP_POINTS);
    for (int i = 0; i < MAP_POINTS; ++i) {
        Vertex &v = out.vertices[static_cast<size_t>(i)];
        v = {f.points[i * 3], f.points[i * 3 + 1], MAP_PLACES[i * 2], MAP_PLACES[i * 2 + 1], 0, 0, 1, 1};
        if (camera.ok) camera.at(v.x, v.y, v.cu, v.cv);
    }
    struct Far {
        float z;
        uint16_t triangle;
    };
    std::vector<Far> order;
    order.reserve(MAP_TRIANGLES);
    for (int t = 0; t < MAP_TRIANGLES; ++t) {
        const float *a = f.points + MAP_CORNERS[t * 3] * 3, *b = f.points + MAP_CORNERS[t * 3 + 1] * 3,
                    *c = f.points + MAP_CORNERS[t * 3 + 2] * 3;
        const float turn = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
        if (!(turn < 0)) continue;  // facing away (the model winds this way when it faces the camera)
        order.push_back({a[2] + b[2] + c[2], static_cast<uint16_t>(t)});
    }
    std::sort(order.begin(), order.end(), [](const Far &a, const Far &b) {
        return a.z != b.z ? a.z > b.z : a.triangle < b.triangle;  // toward the camera is less
    });
    out.corners.reserve(order.size() * 3);
    for (const Far &far_one : order)
        for (int n = 0; n < 3; ++n) out.corners.push_back(MAP_CORNERS[far_one.triangle * 3 + n]);
}

struct Spot {
    float x, y;
};

// The smallest shape with no dents round the points.
inline std::vector<Spot> round_them(std::vector<Spot> p) {
    std::sort(p.begin(), p.end(), [](const Spot &a, const Spot &b) { return a.x != b.x ? a.x < b.x : a.y < b.y; });
    std::vector<Spot> hull;
    for (int side = 0; side < 2; ++side) {
        const size_t from = hull.size();
        for (const Spot &at : p) {
            while (hull.size() >= from + 2) {
                const Spot &a = hull[hull.size() - 2], &b = hull.back();
                if ((b.x - a.x) * (at.y - a.y) - (b.y - a.y) * (at.x - a.x) > 0) break;
                hull.pop_back();
            }
            hull.push_back(at);
        }
        hull.pop_back();  // the other side starts with it
        std::reverse(p.begin(), p.end());
    }
    return hull;
}

// A dentless shape filled, its edge softened over `soft` pixels (half in, half out).
inline void soft_shape(const std::vector<Spot> &ring, float soft, float core, const ToCamera &camera, Shape &out) {
    const size_t n = ring.size();
    if (n < 3 || out.vertices.size() + n * 2 + 1 > 65000) return;
    Spot middle{0, 0};
    const auto share = static_cast<float>(1.0 / static_cast<double>(n));
    for (const Spot &p : ring) middle.x += p.x * share, middle.y += p.y * share;
    const auto first = static_cast<uint16_t>(out.vertices.size());
    const auto add = [&](float x, float y, float edge) {
        Vertex v{x, y, 0, 0, 0, 0, edge, core};
        camera.at(x, y, v.cu, v.cv);
        out.vertices.push_back(v);
    };
    add(middle.x, middle.y, 1);
    for (const Spot &p : ring) {  // out from the middle: in and out of the edge
        const float dx = p.x - middle.x, dy = p.y - middle.y, d = std::max(1e-3f, std::hypot(dx, dy));
        const float in = std::max(0.0f, d - soft / 2) / d, over = (d + soft / 2) / d;
        add(middle.x + dx * in, middle.y + dy * in, 1);
        add(middle.x + dx * over, middle.y + dy * over, 0);
    }
    for (size_t i = 0; i < n; ++i) {
        const auto a = static_cast<uint16_t>(first + 1 + i * 2), b = static_cast<uint16_t>(first + 1 + (i + 1) % n * 2);
        const auto a_out = static_cast<uint16_t>(a + 1), b_out = static_cast<uint16_t>(b + 1);
        for (uint16_t corner : {first, a, b, a, a_out, b, b, a_out, b_out}) out.corners.push_back(corner);
    }
}

// The eyes with their brows, and the lips: first the skin round them (tinted), then themselves on top.
inline void parts_shape(const sc_face_draw &f, const ToCamera &camera, Shape &out) {
    static constexpr int EYES[2][16] = {
        {33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246},
        {263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466}};
    static constexpr int BROWS[2][10] = {{70, 63, 105, 66, 107, 55, 65, 52, 53, 46},
                                         {300, 293, 334, 296, 336, 285, 295, 282, 283, 276}};
    static constexpr int LIPS[20] = {61, 146, 91, 181, 84, 17, 314, 405, 321, 375,
                                     291, 409, 270, 269, 267, 0, 37, 39, 40, 185};
    out.clear();
    if (!camera.ok) return;
    const auto middle_of = [&](const int *ids, int n) {
        Spot m{0, 0};
        const float share = 1.0f / static_cast<float>(n);
        for (int i = 0; i < n; ++i) m.x += f.points[ids[i] * 3] * share, m.y += f.points[ids[i] * 3 + 1] * share;
        return m;
    };
    const auto grown = [&](const int *ids, int n, float by, Spot from, std::vector<Spot> &to) {
        for (int i = 0; i < n; ++i)
            to.push_back({from.x + (f.points[ids[i] * 3] - from.x) * by,
                          from.y + (f.points[ids[i] * 3 + 1] - from.y) * by});
    };
    const Spot eye[2] = {middle_of(EYES[0], 16), middle_of(EYES[1], 16)};
    const Spot lips = middle_of(LIPS, 20);
    const float gap = std::hypot(eye[1].x - eye[0].x, eye[1].y - eye[0].y);
    if (!(gap > 1.0f)) return;
    const float soft = std::clamp(f.soft, 0.0f, 1.0f) * gap * 2, fine = gap * 0.05f;
    std::vector<Spot> ring;
    for (int side = 0; side < 2; ++side) {
        ring.clear();
        grown(EYES[side], 16, 1.5f, eye[side], ring);
        grown(BROWS[side], 10, 1.15f, eye[side], ring);
        soft_shape(round_them(ring), soft, 0, camera, out);
    }
    ring.clear();
    grown(LIPS, 20, 1.3f, lips, ring);
    soft_shape(round_them(ring), soft, 0, camera, out);
    for (int side = 0; side < 2; ++side) {
        ring.clear();
        grown(EYES[side], 16, 1.1f, eye[side], ring);
        soft_shape(round_them(ring), fine, 1, camera, out);
        ring.clear();
        grown(BROWS[side], 10, 1.05f, middle_of(BROWS[side], 10), ring);
        soft_shape(round_them(ring), fine, 1, camera, out);
    }
    ring.clear();
    grown(LIPS, 20, 1.02f, lips, ring);
    soft_shape(round_them(ring), fine, 1, camera, out);
}

// The camera leaf's whole box (points[0..3]: its corners), for the room drawn over the person.
inline void leaf_shape(const sc_face_draw &f, const LeafSpot &leaf, Shape &out) {
    out.clear();
    for (int i = 0; i < 4; ++i) {
        const float x = static_cast<float>(i & 1), y = static_cast<float>(i >> 1);
        out.vertices.push_back({f.points[i * 3], f.points[i * 3 + 1], x, y,
                                leaf.u[0] + x * (leaf.u[1] - leaf.u[0]) + y * (leaf.u[2] - leaf.u[0]),
                                leaf.v[0] + x * (leaf.v[1] - leaf.v[0]) + y * (leaf.v[2] - leaf.v[0]), 1, 1});
    }
    out.corners = {0, 1, 2, 2, 1, 3};
}

// The camera's whole picture over the whole target (the room's own picture).
inline void whole_shape(float width, float height, Shape &out) {
    out.clear();
    for (int i = 0; i < 4; ++i) {
        const float x = static_cast<float>(i & 1), y = static_cast<float>(i >> 1);
        out.vertices.push_back({x * width, y * height, x, y, x, y, 1, 1});
    }
    out.corners = {0, 1, 2, 2, 1, 3};
}

inline Numbers numbers_for(const sc_face_draw &f, int draws, float width, float height) {
    Numbers n;
    const auto share = [](float v) { return std::isfinite(v) ? std::clamp(v, 0.0f, 1.0f) : 0.0f; };
    const float first[4] = {width, height, static_cast<float>(draws), share(f.opacity)};
    const float second[4] = {std::isfinite(f.light) ? std::clamp(f.light, 0.0f, 2.0f) : 0.0f, share(f.skin),
                             share(f.amount), 0};
    const float third[4] = {share(f.tint[0]), share(f.tint[1]), share(f.tint[2]), 0};
    std::memcpy(n.k[0], first, sizeof first);
    std::memcpy(n.k[1], second, sizeof second);
    std::memcpy(n.k[2], third, sizeof third);
    return n;
}

// Whether a list with this in it is drawn again with each new picture of its camera.
inline bool follows_camera(const sc_face_draw &f) { return f.kind == SC_FACE_PARTS || f.kind == SC_FACE_HIDE; }

constexpr float ROOM_STEADY = 0.3f;   // the Backdrop filter's own default
constexpr int ROOM_SIDE = 960;        // the room's picture: its long side at most
constexpr double ROOM_KEPT_S = 10.0;  // a room's picture not used this long goes

}  // namespace sc::face
