// facefx.h: the phone's face finder thread, how a face is followed between looks, and the drawing.
#include "facefx.h"

#include "face_draw.h"
#include "face_finder.h"
#include "shader_face.h"

#if defined(__APPLE__)
#include <OpenGLES/ES3/gl.h>
#else
#include <GLES3/gl3.h>
#endif

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstring>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#if defined(__linux__)
#include <sys/resource.h>
#include <sys/syscall.h>
#include <unistd.h>
#endif

namespace sc {  // what face_finder.cpp takes from the engine's base.cpp
void name_thread(const wchar_t *) {}
void set_last_error(const std::string &) {}
int fail(int code, const std::string &) { return code; }
void log_line(int level, const std::string &message);  // facefx_jni.cpp (the phone's log), or the tool's own
}

namespace facefx {
namespace {

constexpr int POINTS = SC_FACE_POINTS;
// The PC's Critter Faces (store/critter_faces.py), so a filter sits on the face the same way on both:
// One Euro over the mesh (slowest cut-off in Hz, how much faster it lets go as the face speeds up, the speed's own)
constexpr double MIN_CUT = 3.0, BETA = 0.08, D_CUT = 8.0;
// The picture drawn on is held a moment (held()), so its face was mostly looked at already: between two looks the face
// is between them. Only past the newest look is it led on, as one solid piece that moves and turns (the PC's _led): at
// most LEAD_MOST seconds, LEAD_FAR of its width and LEAD_TURN radians, less below LEAD_FROM widths or SPIN_FROM radians
// a second. A look SNAP widths away, or ODD times bigger or smaller, starts again from there.
constexpr double LEAD_MOST = 0.1, LEAD_FAR = 0.3, GONE_S = 0.2, LEAD_FROM = 0.3, SNAP = 0.6, ODD = 1.35;
constexpr double LEAD_TURN = 0.25, SPIN_FROM = 0.5;
constexpr size_t LOOKS_KEPT = 4;
// A head held still is looked at less (the looks are most of what a filter costs): CALM_S after it last moved faster
// than STIR of its width a second, or the mouth did, at CALM of the usual rate.
constexpr double STIR = 0.25, CALM_S = 0.6, CALM = 0.5;
constexpr double MISSING_S = 2, MISSING = 0.34;  // and with no face for a while, a third of it
constexpr double HOLD_S = 0.1, FADE_S = 0.12, FADE_IN_S = 0.25;  // a lost face stays one missed look, then fades
constexpr int LEFT_SIDE = 234, RIGHT_SIDE = 454, TOP = 10, CHIN = 152;
constexpr int LEFT_EYE[16] = {33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246};
constexpr int RIGHT_EYE[16] = {263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466};
constexpr int LIPS[20] = {61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291, 409, 270, 269, 267, 0, 37, 39, 40, 185};
constexpr int BROWS[20] = {70, 63, 105, 66, 107, 55, 65, 52, 53, 46, 300, 293, 334, 296, 336, 285, 295, 282, 283, 276};
constexpr double LEVEL = 9.0;  // a level head: its forehead this many degrees nearer than its chin

// A picture or a plain colour on a quad (the fruit and what's behind it), premultiplied
const char *FLAT_VERTEX = R"(#version 300 es
layout(location = 0) in vec2 at;
layout(location = 1) in vec2 uv;
out vec2 v_uv;
void main() { v_uv = uv; gl_Position = vec4(at, 0.0, 1.0); }
)";
const char *FLAT_FRAGMENT = R"(#version 300 es
precision mediump float;
in vec2 v_uv;
uniform sampler2D picture;
uniform vec4 colour;   // the colour (premultiplied), or with use > 0 how much of the picture
uniform float use;
uniform float dim;     // how bright the picture is drawn, for the room
out vec4 out_colour;
void main() { out_colour = use > 0.5 ? texture(picture, v_uv) * vec4(vec3(dim), 1.0) * colour.a : colour; }
)";
// The engine's fragment shader, with the paint drawn as dim as the room
std::string dimming(std::string s) {
    const auto put = [&](const std::string &from, const std::string &to) {
        const auto at = s.find(from);
        if (at != std::string::npos) s.replace(at, from.size(), to);
    };
    put("color = vec4(clamp(rgb, 0.0, 1.0), c.a * k[0].w);", "color = vec4(clamp(rgb, 0.0, 1.0) * dim, c.a * k[0].w);");
    put("out vec4 color;", "out vec4 color;\nuniform float dim;");
    return s;
}

constexpr double IDLE_S = 10;  // nothing offered this long: the models are let go

double steady() {
    using namespace std::chrono;
    return duration<double>(steady_clock::now().time_since_epoch()).count();
}

std::string es3(const char *source) {  // the engine's GLSL 3.30, for OpenGL ES 3.0
    std::string s = source;
    const std::string from = "#version 330";
    const auto at = s.find(from);
    if (at != std::string::npos)
        s.replace(at, from.size(), "#version 300 es\nprecision highp float;\nprecision highp int;");
    return s;
}

GLuint compile(GLenum type, const std::string &source) {
    const GLuint sh = glCreateShader(type);
    const char *text = source.c_str();
    glShaderSource(sh, 1, &text, nullptr);
    glCompileShader(sh);
    GLint ok = 0;
    glGetShaderiv(sh, GL_COMPILE_STATUS, &ok);
    if (!ok) {
        glDeleteShader(sh);
        return 0;
    }
    return sh;
}

constexpr int HEAD_AT[38] = {10,  151, 9,   8,   168, 6,   197, 195, 5,   4,   33,  133, 362, 263, 70,  105, 107, 336, 334,
                             300, 234, 454, 127, 356, 93,  323, 116, 345, 50,  280, 67,  297, 109, 338, 21,  251, 162, 389};
constexpr double HEAD_IS[38][3] = {
    {0.00, -8.26, -4.48},  {0.00, -6.55, -5.03},  {0.00, -4.89, -5.39},  {0.00, -4.02, -5.28},  {0.00, -3.27, -5.24},
    {0.00, -2.47, -5.79},  {0.00, -1.73, -6.32},  {0.00, -1.06, -6.77},  {0.00, -0.37, -7.24},  {0.00, 0.46, -7.59},
    {-4.45, -2.66, -3.17}, {-1.86, -2.59, -3.76}, {1.86, -2.59, -3.76},  {4.45, -2.66, -3.17},  {-5.72, -4.25, -2.83},
    {-3.99, -5.11, -4.47}, {-1.40, -5.01, -5.32}, {1.40, -5.01, -5.32},  {3.99, -5.11, -4.47},  {5.72, -4.25, -2.83},
    {-7.66, -0.67, 2.44},  {7.66, -0.67, 2.44},   {-7.74, -2.36, 2.01},  {7.74, -2.36, 2.01},   {-7.54, 1.05, 2.43},
    {7.54, 1.05, 2.43},    {-6.47, -0.94, -1.69}, {6.47, -0.94, -1.69},  {-4.77, 0.70, -3.53},  {4.77, 0.70, -3.53},
    {-3.52, -8.01, -3.73}, {3.52, -8.01, -3.73},  {-1.89, -8.24, -4.27}, {1.89, -8.24, -4.27},  {-7.09, -5.43, -0.10},
    {7.09, -5.43, -0.10},  {-7.56, -4.11, 0.99},  {7.56, -4.11, 0.99}};
constexpr double HEAD_TOP[3] = {0.0, -8.26, 5.5};

// The PC's head_fit: the mesh's stiff points fitted to a level head as one turn, size and place (Horn's quaternion
// way, the same best fit as the PC's SVD). The head's tilt in the picture and the middle of its top; false when
// the points don't make a head.
struct Pose {  // where a spot of the level head (HEAD_IS's units) is in the picture (the PC's head_pose)
    double R[3][3], size = 0, pm[3], mm[3], flip = 1;
    void at(double x, double y, double z, double &out_x, double &out_y) const {
        const double d[3] = {x * flip - mm[0], y - mm[1], z - mm[2]};
        out_x = (size * (R[0][0] * d[0] + R[0][1] * d[1] + R[0][2] * d[2]) + pm[0]) * flip;
        out_y = size * (R[1][0] * d[0] + R[1][1] * d[1] + R[1][2] * d[2]) + pm[1];
    }
};

constexpr double MANE_Z = 1;  // how far back a mane goes round that head (its eyes are at -3.4)

// Where ears grow on that head's skull, from a faces.json ear's spread and lift: the PC's ear_spot. Set into the head, not
// on its outline, so a tilted or turned head shows no gap under them (user 2027-01-02: "the ears on mobile is not close").
void ear_spot(double side, double spread, double lift, double size, double broad, double &x, double &y, double &z) {
    constexpr double TALL = 17.3, MIDDLE = -3.5, ACROSS = 7.8, UP = 7.0, SINK = 0.42;
    const double lean = std::atan2(spread * TALL, MIDDLE - HEAD_TOP[1] + lift * TALL) * (broad > 0.85 ? 0.97 : 0.8);
    // (broad: its width to its height. A round ear sits out at the side of the head, a tall one nearer the top)
    // (a wide ear's foot is hollow, more the further down the side it grows: lower, so its corners touch the head too)
    x = side * ACROSS * std::sin(lean), z = 1.5;
    y = MIDDLE - UP * std::cos(lean) + size * broad * TALL * SINK * std::pow(std::sin(lean), 2);
}

bool head_fit(const float *mesh, double &tilt, double &mid_x, double &mid_y, Pose &pose) {
    double p[38][3], pm[3] = {0, 0, 0}, mm[3] = {0, 0, 0};
    const bool flip = mesh[454 * 3] < mesh[234 * 3];  // (a mirrored camera)
    for (int i = 0; i < 38; ++i)
        for (int a = 0; a < 3; ++a) {
            p[i][a] = mesh[HEAD_AT[i] * 3 + a] * (flip && a == 0 ? -1.0 : 1.0);
            pm[a] += p[i][a] / 38, mm[a] += HEAD_IS[i][a] / 38;
        }
    double S[3][3] = {}, var = 0;  // S[a][b] = sum model_a * points_b
    for (int i = 0; i < 38; ++i)
        for (int a = 0; a < 3; ++a) {
            var += (HEAD_IS[i][a] - mm[a]) * (HEAD_IS[i][a] - mm[a]);
            for (int b = 0; b < 3; ++b) S[a][b] += (HEAD_IS[i][a] - mm[a]) * (p[i][b] - pm[b]);
        }
    const double N[4][4] = {
        {S[0][0] + S[1][1] + S[2][2], S[1][2] - S[2][1], S[2][0] - S[0][2], S[0][1] - S[1][0]},
        {S[1][2] - S[2][1], S[0][0] - S[1][1] - S[2][2], S[0][1] + S[1][0], S[2][0] + S[0][2]},
        {S[2][0] - S[0][2], S[0][1] + S[1][0], -S[0][0] + S[1][1] - S[2][2], S[1][2] + S[2][1]},
        {S[0][1] - S[1][0], S[2][0] + S[0][2], S[1][2] + S[2][1], -S[0][0] - S[1][1] + S[2][2]}};
    double shift = 0;
    for (auto &r : N)
        for (double v : r) shift += std::abs(v);
    double q[4] = {1, 0, 0, 0};
    for (int it = 0; it < 200; ++it) {  // the largest eigenvector (N shifted to be positive)
        double n[4] = {};
        for (int a = 0; a < 4; ++a) {
            n[a] = shift * q[a];
            for (int b = 0; b < 4; ++b) n[a] += N[a][b] * q[b];
        }
        const double len = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2] + n[3] * n[3]);
        if (!(len > 0)) return false;
        for (int a = 0; a < 4; ++a) q[a] = n[a] / len;
    }
    const double w = q[0], x = q[1], y = q[2], z = q[3];
    const double R[3][3] = {{w * w + x * x - y * y - z * z, 2 * (x * y - w * z), 2 * (x * z + w * y)},
                            {2 * (x * y + w * z), w * w - x * x + y * y - z * z, 2 * (y * z - w * x)},
                            {2 * (x * z - w * y), 2 * (y * z + w * x), w * w - x * x - y * y + z * z}};
    double tr = 0;  // the size: how the model's spread matches the points' along the turn
    for (int a = 0; a < 3; ++a)
        for (int b = 0; b < 3; ++b) tr += R[b][a] * S[a][b];
    const double size = tr / std::max(1e-9, var);
    if (!std::isfinite(size) || size <= 0) return false;
    std::memcpy(pose.R, R, sizeof R);
    std::memcpy(pose.pm, pm, sizeof pm);
    std::memcpy(pose.mm, mm, sizeof mm);
    pose.size = size, pose.flip = flip ? -1 : 1;
    double across[3] = {R[0][0], R[1][0], R[2][0]}, middle[3];
    for (int a = 0; a < 3; ++a) {
        middle[a] = pm[a];
        for (int b = 0; b < 3; ++b) middle[a] += size * R[a][b] * (HEAD_TOP[b] - mm[b]);
    }
    if (flip) {
        across[0] = -across[0], middle[0] = -middle[0];
        for (double &v : across) v = -v;
    }
    tilt = std::atan2(across[1], across[0]);
    mid_x = middle[0], mid_y = middle[1];
    return true;
}

}  // namespace

struct Fx::State {
    // ---- the finder's thread
    std::mutex lock;
    std::condition_variable wake;
    std::vector<uint8_t> picture;
    int pw = 0, ph = 0;
    double ptime = 0;
    bool waiting = false;  // a copy not looked at yet
    bool stop = false;
    double offered = -1e9;    // the last picture offered: when the camera took it (its own clock)
    double offered_at = 0;    // and when it came (steady(): the two clocks are never compared)
    std::thread thread;
    // what the last look found (under lock)
    std::vector<float> found;  // 468 x (x, y 0..1, z a share of the width); empty: no face
    double found_time = 0;
    float found_skin = 0;
    uint64_t looks = 0;
    std::atomic<double> ms{0}, usual_ms{0};  // the last look's, and what they usually take

    // ---- the GL thread: the face as it is followed
    struct Seen {
        double at = 0;            // when the camera took the picture it was seen in
        bool jump = false;        // not a move from the look before it
        std::vector<double> x;    // where the face is, in the drawing's pixels, steadied
    };
    std::vector<Seen> past;       // the newest looks that found it, oldest first
    std::vector<double> last_raw;
    std::atomic<double> stirred{-1e9};  // when the head (or the mouth) last moved
    uint64_t taken = 0;           // the look last taken
    std::vector<double> x, dx;    // One Euro, in the drawing's pixels
    double t = 0;
    int width = 0, height = 0;
    double counts_from = -1e18;  // looks at pictures before this don't count (start_again)
    double seen = -1e9, started = 0;  // the newest look's picture that found it, and the first one's (the camera's time)
    float skin = 0.6f;
    std::vector<float> points;    // 468 x 3, the drawing's pixels, steadied and led
    GLuint program = 0, vao = 0, vbo = 0, ibo = 0;
    GLuint flat = 0, flat_vao = 0, flat_vbo = 0;
    GLint flat_colour = -1, flat_use = -1, flat_dim = -1, paint_dim = -1;
    std::atomic<float> room{-1};  // how light the camera's picture is...
    float dim = 1;                // ...and how bright what is drawn is for it: white ears in a dim room looked stuck on
    void dim_to_room(bool fruit) {  // (not a fruit: it covers the room, and its skin colour and background stay as they are)
        const float light = room;
        dim = light < 0 || fruit ? 1.0f : std::clamp(1.0f - (0.40f - light) * 1.8f, 0.58f, 1.0f);
    }
    double roll_was = 0, roll_time = -1e9, ear_lag = 0;  // the ears' swing
    // the fruit picture shown (held until the head is clearly nearer the next one)
    const Fruit *held_fruit = nullptr;
    int held_nod = 0, held_turn = 0;
    GLint k = -1;
    bool failed = false;
    sc::face::Shape shape;
    std::unique_ptr<sc_face_draw> face{new sc_face_draw()};

    void run() {
#if defined(__linux__)
        setpriority(PRIO_PROCESS, static_cast<id_t>(syscall(SYS_gettid)), 2);  // a little below the drawing
#endif
        std::unique_ptr<sc::face::Finder> finder;
        std::vector<uint8_t> mine;
        std::vector<sc::face::Found> out;
        std::unique_lock<std::mutex> hold(lock);
        for (;;) {
            wake.wait_for(hold, std::chrono::seconds(1), [&] { return stop || waiting; });
            if (stop) return;
            if (!waiting) {
                if (finder && steady() - offered_at > IDLE_S) finder.reset();  // let go of the models
                continue;
            }
            mine.swap(picture);
            const int w = pw, h = ph;
            const double time = ptime;
            waiting = false;
            hold.unlock();
            if (!finder) finder = std::make_unique<sc::face::Finder>();
            out.clear();
            const bool ok = finder->look(mine.data(), w, h, w * 4, time, true, 1, out);
            ms = finder->last_ms();
            usual_ms = usual_ms > 0 ? usual_ms + (ms - usual_ms) * 0.1 : double(ms);
            hold.lock();
            ++looks;
            found.clear();
            if (ok && !out.empty() && out[0].detail && out[0].mesh.size() == POINTS * 3) {
                found = out[0].mesh;
                found_skin = out[0].skin;
            }
            found_time = time;
        }
    }

    bool ready_gl() {
        if (program || failed) return !failed;
        const GLuint vs = compile(GL_VERTEX_SHADER, es3(FACE_GLSL_VERTEX));
        const GLuint fs = compile(GL_FRAGMENT_SHADER, dimming(es3(FACE_GLSL_FRAGMENT)));
        if (!vs || !fs) {
            failed = true;
            return false;
        }
        program = glCreateProgram();
        glAttachShader(program, vs);
        glAttachShader(program, fs);
        glBindAttribLocation(program, 0, "in_a");
        glBindAttribLocation(program, 1, "in_b");
        glLinkProgram(program);
        glDeleteShader(vs);
        glDeleteShader(fs);
        GLint ok = 0;
        glGetProgramiv(program, GL_LINK_STATUS, &ok);
        if (!ok) {
            glDeleteProgram(program);
            program = 0;
            failed = true;
            return false;
        }
        glUseProgram(program);
        const char *names[4] = {"paint", "camera", "person_mask", "room"};
        for (int i = 0; i < 4; ++i) glUniform1i(glGetUniformLocation(program, names[i]), i);
        k = glGetUniformLocation(program, "k");
        paint_dim = glGetUniformLocation(program, "dim");
        glGenVertexArrays(1, &vao);
        glGenBuffers(1, &vbo);
        glGenBuffers(1, &ibo);
        glBindVertexArray(vao);
        glBindBuffer(GL_ARRAY_BUFFER, vbo);
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, ibo);
        for (GLuint i = 0; i < 2; ++i) {
            glVertexAttribPointer(i, 4, GL_FLOAT, GL_FALSE, sizeof(sc::face::Vertex),
                                  reinterpret_cast<void *>(static_cast<uintptr_t>(i * 4 * sizeof(float))));
            glEnableVertexAttribArray(i);
        }
        glBindVertexArray(0);
        glBindBuffer(GL_ARRAY_BUFFER, 0);  // LiveGl's vertices come from the app's memory
        return true;
    }

    bool ready_flat() {
        if (flat) return true;
        const GLuint vs = compile(GL_VERTEX_SHADER, FLAT_VERTEX);
        const GLuint fs = compile(GL_FRAGMENT_SHADER, FLAT_FRAGMENT);
        if (!vs || !fs) return false;
        flat = glCreateProgram();
        glAttachShader(flat, vs);
        glAttachShader(flat, fs);
        glLinkProgram(flat);
        glDeleteShader(vs);
        glDeleteShader(fs);
        GLint ok = 0;
        glGetProgramiv(flat, GL_LINK_STATUS, &ok);
        if (!ok) {
            glDeleteProgram(flat);
            flat = 0;
            return false;
        }
        glUseProgram(flat);
        glUniform1i(glGetUniformLocation(flat, "picture"), 0);
        flat_colour = glGetUniformLocation(flat, "colour");
        flat_use = glGetUniformLocation(flat, "use");
        flat_dim = glGetUniformLocation(flat, "dim");
        glGenVertexArrays(1, &flat_vao);
        glGenBuffers(1, &flat_vbo);
        glBindVertexArray(flat_vao);
        glBindBuffer(GL_ARRAY_BUFFER, flat_vbo);
        glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 4 * sizeof(float), nullptr);
        glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, 4 * sizeof(float), reinterpret_cast<void *>(2 * sizeof(float)));
        glEnableVertexAttribArray(0);
        glEnableVertexAttribArray(1);
        glBindVertexArray(0);
        glBindBuffer(GL_ARRAY_BUFFER, 0);  // LiveGl's vertices come from the app's memory
        return true;
    }

    // A quad: corners in the drawing's pixels (first row the top), in the order top-left, top-right, bottom-left,
    // bottom-right; a picture (premultiplied) at `alpha`, or the colour.
    void quad(const float (&xy)[8], int w, int h, GLuint picture, const float (&colour)[4]) {
        const float uv[8] = {0, 0, 1, 0, 0, 1, 1, 1};
        float v[16];
        for (int i = 0; i < 4; ++i) {
            v[i * 4] = xy[i * 2] / static_cast<float>(w) * 2 - 1;
            v[i * 4 + 1] = xy[i * 2 + 1] / static_cast<float>(h) * 2 - 1;  // (row 0 at -1, as the face's own drawing)
            v[i * 4 + 2] = uv[i * 2], v[i * 4 + 3] = uv[i * 2 + 1];
        }
        glUseProgram(flat);
        glUniform4fv(flat_colour, 1, colour);
        glUniform1f(flat_use, picture ? 1.0f : 0.0f);
        glUniform1f(flat_dim, dim);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, picture);
        glBindVertexArray(flat_vao);
        glBindBuffer(GL_ARRAY_BUFFER, flat_vbo);
        glBufferData(GL_ARRAY_BUFFER, sizeof v, v, GL_STREAM_DRAW);
        glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        glBindVertexArray(0);
        glBindBuffer(GL_ARRAY_BUFFER, 0);  // LiveGl's vertices come from the app's memory
    }

    // A new look: steadied (One Euro, as the PC's Look.follow), or a fresh start when it jumped. `time`: when the camera
    // took its picture.
    void take(const std::vector<float> &mesh, double time, float face_skin) {
        const size_t n = mesh.size();
        std::vector<double> raw(n);
        for (int i = 0; i < POINTS; ++i) {
            raw[i * 3] = mesh[i * 3] * width;
            raw[i * 3 + 1] = mesh[i * 3 + 1] * height;
            raw[i * 3 + 2] = mesh[i * 3 + 2] * width;
        }
        const auto wide_of = [&](const std::vector<double> &m) {
            return std::hypot(m[RIGHT_SIDE * 3] - m[LEFT_SIDE * 3], m[RIGHT_SIDE * 3 + 1] - m[LEFT_SIDE * 3 + 1]);
        };
        const auto mid_of = [&](const std::vector<double> &m, int axis) {
            return (m[RIGHT_SIDE * 3 + axis] + m[LEFT_SIDE * 3 + axis]) / 2;
        };
        const bool fresh = x.size() != n || time - seen > HOLD_S + FADE_S || time < seen;
        bool restart = fresh;
        if (!fresh) {
            const double was = std::max(1.0, wide_of(x)), is = wide_of(raw);
            const double far = std::hypot(mid_of(raw, 0) - mid_of(x, 0), mid_of(raw, 1) - mid_of(x, 1));
            restart = far > SNAP * was || !(1 / ODD < is / was && is / was < ODD);
        }
        if (restart) {
            x = raw;
            dx.assign(n, 0);
            if (fresh) {
                started = time;
                past.clear();
            }
            stirred = time;
        } else {
            const double gap = std::max(1e-3, time - t);
            const auto a = [&](double cut) {
                const double r = 2 * M_PI * cut * gap;
                return r / (r + 1);
            };
            const double ad = a(D_CUT);
            for (size_t i = 0; i < n; ++i) {
                dx[i] += ad * ((raw[i] - last_raw[i]) / gap - dx[i]);  // (from look to look: from `x` it read too fast)
                const double r = 2 * M_PI * (MIN_CUT + BETA * std::abs(dx[i])) * gap;
                x[i] += (r / (r + 1)) * (raw[i] - x[i]);
            }
            const auto pace = [&](const int *ids, int count) {
                double sum = 0;
                for (int i = 0; i < count; ++i) sum += std::hypot(dx[ids[i] * 3], dx[ids[i] * 3 + 1]);
                return sum / count;
            };
            if (std::max(pace(HEAD_AT, 38), pace(LIPS, 20)) > STIR * std::max(1.0, wide_of(x))) stirred = time;
        }
        t = time;
        last_raw.swap(raw);
        if (past.size() >= LOOKS_KEPT) past.erase(past.begin());
        past.push_back({time, restart && !fresh, x});
        if (face_skin > 0) skin = skin + (face_skin - skin) * (restart ? 1.0f : 0.3f);
        seen = time;
    }

    // The newest look's points `lead` seconds on, as one solid piece: one move and one turn, from the speeds of the
    // head's stiff points (the PC's _led), so a talking mouth moves nothing else.
    void lead_on(double lead) {
        const double wide = std::max(1.0, std::hypot(x[RIGHT_SIDE * 3] - x[LEFT_SIDE * 3],
                                                     x[RIGHT_SIDE * 3 + 1] - x[LEFT_SIDE * 3 + 1]));
        double mid[3] = {}, v[3] = {};
        for (int i : HEAD_AT)
            for (int a = 0; a < 3; ++a) mid[a] += x[i * 3 + a] / 38, v[a] += dx[i * 3 + a] / 38;
        double I[3][3] = {}, L[3] = {};  // the turn: how hard it is to turn, and how much it is turning
        for (int i : HEAD_AT) {
            double r[3], s[3];
            for (int a = 0; a < 3; ++a) r[a] = x[i * 3 + a] - mid[a], s[a] = dx[i * 3 + a] - v[a];
            const double rr = r[0] * r[0] + r[1] * r[1] + r[2] * r[2];
            for (int a = 0; a < 3; ++a)
                for (int b = 0; b < 3; ++b) I[a][b] += (a == b ? rr : 0) - r[a] * r[b];
            L[0] += r[1] * s[2] - r[2] * s[1], L[1] += r[2] * s[0] - r[0] * s[2], L[2] += r[0] * s[1] - r[1] * s[0];
        }
        for (int a = 0; a < 3; ++a) I[a][a] += 1e-6 * wide * wide;
        const auto det = [](const double (&m)[3][3]) {
            return m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0]) +
                   m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]);
        };
        double spin[3] = {};
        const double whole = det(I);
        if (whole > 0)
            for (int c = 0; c < 3; ++c) {  // (Cramer's rule)
                double m[3][3];
                std::memcpy(m, I, sizeof m);
                for (int a = 0; a < 3; ++a) m[a][c] = L[a];
                spin[c] = det(m) / whole;
            }
        double k_ = lead * std::min(1.0, std::hypot(v[0], v[1]) / (LEAD_FROM * wide));
        const double far = std::hypot(v[0], v[1]) * k_;
        if (far > LEAD_FAR * wide) k_ *= LEAD_FAR * wide / far;
        const double rate = std::sqrt(spin[0] * spin[0] + spin[1] * spin[1] + spin[2] * spin[2]);
        const double angle = std::min(LEAD_TURN, rate * lead * std::min(1.0, rate / SPIN_FROM));
        const double c = std::cos(angle), s = std::sin(angle);
        const double ux = rate > 0 ? spin[0] / rate : 0, uy = rate > 0 ? spin[1] / rate : 0, uz = rate > 0 ? spin[2] / rate : 0;
        for (int i = 0; i < POINTS; ++i) {
            const double r[3] = {x[i * 3] - mid[0], x[i * 3 + 1] - mid[1], x[i * 3 + 2] - mid[2]};
            const double along = (ux * r[0] + uy * r[1] + uz * r[2]) * (1 - c);
            points[i * 3] = float(mid[0] + v[0] * k_ + r[0] * c + (uy * r[2] - uz * r[1]) * s + ux * along);
            points[i * 3 + 1] = float(mid[1] + v[1] * k_ + r[1] * c + (uz * r[0] - ux * r[2]) * s + uy * along);
            points[i * 3 + 2] = float(mid[2] + v[2] * k_ + r[2] * c + (ux * r[1] - uy * r[0]) * s + uz * along);
        }
    }

    // Where the face is in the picture the camera took at `time`: between the looks either side of it, or led on from
    // the newest.
    void place(double time) {
        points.resize(x.size());
        if (past.empty() || time >= past.back().at) {
            const double since = past.empty() ? 0 : time - past.back().at;
            lead_on(since > GONE_S ? 0.0 : std::min(since, LEAD_MOST));
            return;
        }
        size_t b = past.size() - 1;
        while (b > 0 && past[b - 1].at > time) --b;
        const Seen &to = past[b], &from = past[b > 0 ? b - 1 : 0];
        double w = b > 0 ? (time - from.at) / std::max(1e-6, to.at - from.at) : 1.0;
        if (b > 0 && to.jump) w = w < 0.5 ? 0 : 1;  // (not a move: nothing in between)
        for (size_t i = 0; i < points.size(); ++i) points[i] = float(from.x[i] + (to.x[i] - from.x[i]) * w);
    }

    double fade(double now) const {
        const double lost = now - seen;
        // (a still head, looked at less, doesn't blink out on one missed look)
        const double stays = seen - stirred > CALM_S ? HOLD_S * 1.7 : HOLD_S;
        if (lost <= stays) return std::clamp((now - started) / FADE_IN_S, 0.0, 1.0);
        return std::max(0.0, 1 - (lost - stays) / FADE_S);
    }

    void draw_shape(const sc::face::Numbers &n, GLuint paint, GLuint camera) {
        if (shape.corners.empty()) return;
        glUseProgram(program);
        glUniform4fv(k, 7, &n.k[0][0]);
        const GLuint textures[4] = {paint ? paint : camera, camera, camera, camera};
        for (int i = 3; i >= 0; --i) {
            glActiveTexture(static_cast<GLenum>(GL_TEXTURE0 + i));
            glBindTexture(GL_TEXTURE_2D, textures[i]);
        }
        glBindVertexArray(vao);
        glBindBuffer(GL_ARRAY_BUFFER, vbo);
        glBufferData(GL_ARRAY_BUFFER, static_cast<GLsizeiptr>(shape.vertices.size() * sizeof(sc::face::Vertex)),
                     shape.vertices.data(), GL_STREAM_DRAW);
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, ibo);
        glBufferData(GL_ELEMENT_ARRAY_BUFFER, static_cast<GLsizeiptr>(shape.corners.size() * sizeof(uint16_t)),
                     shape.corners.data(), GL_STREAM_DRAW);
        glDrawElements(GL_TRIANGLES, static_cast<GLsizei>(shape.corners.size()), GL_UNSIGNED_SHORT, nullptr);
        glBindVertexArray(0);
        glBindBuffer(GL_ARRAY_BUFFER, 0);  // LiveGl's vertices come from the app's memory
    }
};

Fx::Fx() : s_(new State()) {}

Fx::~Fx() {
    {
        std::lock_guard<std::mutex> hold(s_->lock);
        s_->stop = true;
    }
    s_->wake.notify_all();
    if (s_->thread.joinable()) s_->thread.join();
}

double Fx::now_seconds() { return steady(); }

bool Fx::due(double now, double rate) const {
    std::lock_guard<std::mutex> hold(s_->lock);
    if (now - s_->seen > MISSING_S || now < s_->seen - MISSING_S) rate *= MISSING;
    else if (now - s_->stirred > CALM_S) rate *= CALM;
    return !s_->waiting && now - s_->offered >= 1.0 / rate - 0.01;  // (a camera's pictures don't come quite evenly)
}

int Fx::held(double gap) const {
    const double wait = std::max(HELD_S, 0.045 + s_->usual_ms / 1000);  // (a slower phone's looks come later)
    return std::clamp(static_cast<int>(std::ceil(wait / std::max(1e-3, gap) - 0.2)), 1, HELD_MOST);
}

void Fx::offer(const uint8_t *rgba, int width, int height, int stride, double time) {
    if (!rgba || width < 16 || height < 16 || width > 4096 || height > 4096 || stride < width * 4) return;
    {
        std::lock_guard<std::mutex> hold(s_->lock);
        s_->picture.resize(static_cast<size_t>(width) * height * 4);
        for (int y = 0; y < height; ++y)
            std::memcpy(s_->picture.data() + static_cast<size_t>(y) * width * 4, rgba + static_cast<size_t>(y) * stride,
                        static_cast<size_t>(width) * 4);
        s_->pw = width, s_->ph = height, s_->ptime = time;
        const float light = sc::face::room_light(s_->picture.data(), width, height, width * 4), was = s_->room;
        s_->room = was < 0 ? light : was + (light - was) * 0.1f;  // (a flash on a screen behind: hardly)
        s_->waiting = true;
        s_->offered = time;
        s_->offered_at = steady();
        if (!s_->thread.joinable()) s_->thread = std::thread([this] { s_->run(); });
    }
    s_->wake.notify_one();
}

float Fx::skin() const { return s_->skin; }
float Fx::dim() const { return s_->dim; }

double Fx::look_ms() const { return s_->ms; }

void Fx::start_again(double time) {
    s_->x.clear();
    s_->past.clear();
    s_->counts_from = time;
}

bool Fx::seen(double time) const {
    {
        std::lock_guard<std::mutex> hold(s_->lock);
        if (s_->looks != s_->taken && !s_->found.empty()) return true;
    }
    return !s_->x.empty() && s_->fade(time) > 0;
}

int Fx::draw(unsigned camera, int width, int height, const Look &look, double time) {
    const double now = time;  // everything goes by the picture's own time
    State &s = *s_;
    if (s.width != width || s.height != height) {  // another size: start again
        s.width = width, s.height = height;
        s.x.clear();
        s.past.clear();
    }
    {
        std::lock_guard<std::mutex> hold(s.lock);
        if (s.looks != s.taken) {
            s.taken = s.looks;
            if (!s.found.empty() && s.found_time >= s.counts_from) s.take(s.found, s.found_time, s.found_skin);
        }
    }
    if (s.x.empty()) return 0;
    const double fade = s.fade(now);
    s.dim_to_room(look.fruit != nullptr);
    if (fade <= 0) return 0;
    const bool touch = look.smooth > 0 || look.eyes > 0 || look.under > 0 || look.glow > 0;
    const Fruit *fruit = look.fruit && !look.fruit->pictures.empty() ? look.fruit : nullptr;
    if (!fruit && !touch && !look.paint && !look.makeup && !look.critter) return 0;
    if (!s.ready_gl()) return 0;
    s.place(now);
    sc_face_draw &f = *s.face;
    std::memcpy(f.points, s.points.data(), sizeof f.points);
    for (int i = 0; i < POINTS; ++i) {
        f.seen[i * 2] = s.points[i * 3] / static_cast<float>(width);
        f.seen[i * 2 + 1] = s.points[i * 3 + 1] / static_cast<float>(height);
    }
    f.skin = s.skin;
    const sc::face::LeafSpot leaf;  // the camera's whole picture is the drawing
    glEnable(GL_BLEND);
    glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    const auto camera_numbers = [&](sc::face::Numbers &n) {
        n.k[2][3] = 0;  // the camera texture is straight (opaque)
        n.k[3][0] = n.k[3][1] = n.k[3][2] = n.k[3][3] = 0;  // RGBA, not planar
        n.k[4][0] = static_cast<float>(width), n.k[4][1] = static_cast<float>(height), n.k[4][2] = 0;
    };
    // The PC's _fruit, on the camera's whole picture (store/critter_faces.py: the same numbers, the same order)
    const auto draw_fruit = [&](const Fruit &fr, const auto &numbers, unsigned cam, int w, int h, double fade_now,
                                double clock) {
        const float *p = s.points.data();
        struct V2 {
            double x, y;
        };
        const auto at_ = [&](int i) { return V2{p[i * 3], p[i * 3 + 1]}; };
        const auto mean = [&](const int *ids, int n) {
            V2 m{0, 0};
            for (int i = 0; i < n; ++i) m.x += p[ids[i] * 3] / n, m.y += p[ids[i] * 3 + 1] / n;
            return m;
        };
        const V2 eye0 = mean(LEFT_EYE, 16), eye1 = mean(RIGHT_EYE, 16), mouth = mean(LIPS, 20);
        const V2 top = at_(TOP), chin = at_(CHIN);
        double tall = std::hypot(top.x - chin.x, top.y - chin.y);
        if (!(tall > 1)) return false;
        const V2 up{(top.x - chin.x) / tall, (top.y - chin.y) / tall};
        V2 right{-up.y, up.x};
        if (right.x * (eye1.x - eye0.x) + right.y * (eye1.y - eye0.y) < 0) right = {-right.x, -right.y};
        const double roll = std::atan2(right.y, right.x);
        const V2 mid{(eye0.x + eye1.x) / 2, (eye0.y + eye1.y) / 2};
        const double gap = std::hypot(eye1.x - eye0.x, eye1.y - eye0.y);
        if (!(gap > 1)) return false;
        // how the head is turned and bowed (Look.follow)
        const float *a = p + LEFT_SIDE * 3, *b = p + RIGHT_SIDE * 3;
        if (a[0] > b[0]) std::swap(a, b);
        const double deg = 180 / M_PI;
        const double yaw_now = std::atan2(b[2] - a[2], std::max(1.0, double(std::hypot(b[0] - a[0], b[1] - a[1])))) * deg;
        const double bow_now = std::clamp(std::atan2(double(p[CHIN * 3 + 2] - p[TOP * 3 + 2]), std::max(1.0, tall)) * deg
                                          - LEVEL, -35.0, 35.0);
        // what's behind it: the plain colour over the whole picture
        const float back[4] = {fr.background[0] * float(fade_now), fr.background[1] * float(fade_now),
                               fr.background[2] * float(fade_now), float(fade_now)};
        glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
        const float whole[8] = {0, 0, float(w), 0, 0, float(h), float(w), float(h)};
        s.quad(whole, w, h, 0, back);
        // where the fruit floats, and how big
        const double bw = fr.box_w, bh = fr.box_h;
        double k = fr.tall * tall / bh;
        const V2 middle{(mid.x + mouth.x) / 2, (mid.y + mouth.y) / 2};
        const double t = clock - s.started;
        V2 at{middle.x + up.x * tall * (0.17 + 0.03 * std::sin(t * 2.4)),
              middle.y + up.y * tall * (0.17 + 0.03 * std::sin(t * 2.4))};
        k = std::min(k, 0.9 * h / bh);
        const double half = bh * k / 2, room = h;
        at.y = std::min(std::max(at.y, half - room * 0.05), h - half + room * 0.1);
        // the picture: the nearest turn and nod, held until the head is clearly nearer the next
        std::vector<int> nods;
        for (const auto &pic : fr.pictures)
            if (pic.nod && std::find(nods.begin(), nods.end(), pic.nod) == nods.end()) nods.push_back(pic.nod);
        std::sort(nods.begin(), nods.end());
        const double bow = nods.empty() ? 0.0 : std::max(double(nods.front()), std::min(double(nods.back()), bow_now - LEVEL));
        const bool held = s.held_fruit == &fr;
        int nod = held ? s.held_nod : 0;
        int side = 0;
        for (int n : nods)
            if (n * bow > 0) {
                side = n;
                break;
            }
        if (side && std::abs(bow) > std::abs(side) * (nod == side ? 0.4 : 0.6)) nod = side;
        else if (nod && (!side || nod != side || std::abs(bow) < std::abs(nod) * 0.4)) nod = 0;
        std::vector<const Fruit::Picture *> row;  // the row shown: nods[-nod] for a nod
        for (const auto &pic : fr.pictures)
            if (pic.nod == -nod) row.push_back(&pic);
        if (row.empty()) {
            nod = 0;
            for (const auto &pic : fr.pictures)
                if (pic.nod == 0) row.push_back(&pic);
        }
        if (row.empty()) return false;
        std::sort(row.begin(), row.end(), [](auto x, auto y) { return x->yaw < y->yaw; });
        const double most = fr.turn_most;
        const double yaw = std::max({double(row.front()->yaw), -most, std::min({double(row.back()->yaw), most, yaw_now})});
        const Fruit::Picture *near = row.front();
        for (auto *pic : row)
            if (std::abs(pic->yaw - yaw) < std::abs(near->yaw - yaw)) near = pic;
        const double step = row.size() > 1 ? row[1]->yaw - row[0]->yaw : 1;
        const Fruit::Picture *shown = near;
        if (held && s.held_nod == nod)
            for (auto *pic : row)
                if (pic->yaw == s.held_turn) shown = pic;
        if (std::abs(yaw - shown->yaw) > step * 0.5 + 2) shown = near;
        s.held_fruit = &fr, s.held_nod = nod, s.held_turn = shown->yaw;
        // the fruit, turned with the head
        const double c = std::cos(roll), sn = std::sin(roll);
        const auto put = [&](double px, double py) {  // a point of the picture (its pixels) into the drawing
            const double dx = (px - bw / 2) * k, dy = (py - bh / 2) * k;
            return V2{at.x + c * dx - sn * dy, at.y + sn * dx + c * dy};
        };
        const V2 q0 = put(0, 0), q1 = put(bw, 0), q2 = put(0, bh), q3 = put(bw, bh);
        const float corners[8] = {float(q0.x), float(q0.y), float(q1.x), float(q1.y),
                                  float(q2.x), float(q2.y), float(q3.x), float(q3.y)};
        const float alpha[4] = {1, 1, 1, float(fade_now)};
        s.quad(corners, w, h, shown->texture, alpha);
        // the camera's own eyes, brows and lips on it, as big as the fruit has room for
        const double turn = shown->yaw / deg, nodded = double(nod);
        const double real = std::clamp(yaw_now, -60.0, 60.0) / deg;
        double wide = fr.fit * fr.body;
        double x = fr.face_x + std::sin(turn) * std::min(double(fr.body), bw) * 0.24;
        if (shown->left >= 0 && shown->right > shown->left) {
            const double l = shown->left, r = shown->right;
            wide = std::min(wide, (r - l) * 0.92);
            const double spare = std::max(0.0, (r - l - wide) / 2);
            x = (l + r) / 2 + std::clamp(x - (l + r) / 2, -spare, spare);
        }
        double size = wide * k / (gap / std::max(0.5, std::cos(real)) * 1.75);
        if (shown->left >= 0 && shown->right > shown->left) {
            // a turned face reaches further on its near side: its brows, eyes and lips stay on the fruit, not past its edge
            double least = 0, farthest = 0;
            const auto reach = [&](const int *ids, int count) {
                for (int i = 0; i < count; ++i) {
                    const double over = (p[ids[i] * 3] - middle.x) * right.x + (p[ids[i] * 3 + 1] - middle.y) * right.y;
                    least = std::min(least, over), farthest = std::max(farthest, over);
                }
            };
            reach(BROWS, 20), reach(LEFT_EYE, 16), reach(RIGHT_EYE, 16), reach(LIPS, 20);
            const double edge = (shown->right - shown->left) * 0.13;
            const double l = shown->left + edge, r = shown->right - edge;
            if (farthest - least > 1) size = std::min(size, (r - l) * k / (farthest - least));
            x = std::max(l - least * size / k, std::min(r - farthest * size / k, x));
        }
        const double dx = (x - bw / 2) * k;
        const double dy = (fr.face_y + std::sin(nodded / deg) * fr.body * 0.2 - bh / 2) * k;
        const V2 spot{at.x + right.x * dx - up.x * dy, at.y + right.y * dx - up.y * dy};
        sc_face_draw &f = *s.face;
        for (int i = 0; i < POINTS; ++i) {
            f.points[i * 3] = float(p[i * 3] * size + spot.x - middle.x * size);
            f.points[i * 3 + 1] = float(p[i * 3 + 1] * size + spot.y - middle.y * size);
            f.points[i * 3 + 2] = float(p[i * 3 + 2] * size);
        }
        f.kind = SC_FACE_PARTS;
        f.opacity = float(fade_now);
        f.soft = 0.07f;
        f.tint[0] = fr.skin[0], f.tint[1] = fr.skin[1], f.tint[2] = fr.skin[2];
        f.amount = 1;
        f.light = 0;
        sc::face::Numbers n = sc::face::numbers_for(f, f.kind, float(w), float(h));
        numbers(n);
        const sc::face::LeafSpot whole_leaf;
        sc::face::parts_shape(f, sc::face::to_camera(f, whole_leaf), s.shape);
        glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
        s.draw_shape(n, cam, cam);
        return true;
    };
    if (fruit) {
        const bool ok = s.ready_flat() && draw_fruit(*fruit, camera_numbers, camera, width, height, fade, now);
        glDisable(GL_BLEND);
        glUseProgram(0);
        glActiveTexture(GL_TEXTURE0);
        return ok ? 1 : 0;
    }
    if (touch) {
        f.kind = SC_FACE_BEAUTY;
        f.opacity = static_cast<float>(fade);
        f.soft = look.smooth;
        f.tint[0] = look.eyes, f.tint[1] = look.under, f.tint[2] = look.glow;
        f.light = 0, f.amount = 0;
        sc::face::Numbers n = sc::face::numbers_for(f, f.kind, static_cast<float>(width), static_cast<float>(height));
        camera_numbers(n);
        const sc::face::ToCamera to = sc::face::to_camera(f, leaf);
        sc::face::beauty_shape(f, to, leaf, s.shape, n);
        n.k[4][3] = 0;
        s.draw_shape(n, 0, camera);
    }
    const auto paint = [&](unsigned texture, float opacity, float light, float dim) {
        f.kind = SC_FACE_PAINT;
        f.opacity = static_cast<float>(fade * std::clamp(opacity, 0.0f, 1.0f));
        f.light = light;
        f.soft = 0, f.amount = 0;
        f.tint[0] = f.tint[1] = f.tint[2] = 0;
        sc::face::Numbers n = sc::face::numbers_for(f, f.kind, static_cast<float>(width), static_cast<float>(height));
        camera_numbers(n);
        const sc::face::ToCamera to = sc::face::to_camera(f, leaf);
        if (!to.ok) n.k[1][0] = 0;
        sc::face::paint_shape(f, to, s.shape);
        n.k[1][3] = look.premultiplied ? 1.0f : 0.0f;
        glUseProgram(s.program);
        glUniform1f(s.paint_dim, dim);
        s.draw_shape(n, texture, camera);
    };
    if (look.makeup) paint(look.makeup, look.makeup_opacity, 0.4f, 1.0f);  // (the PC's touch_up: makeup at the look's amount)
    if (look.critter && s.ready_flat()) {
        // the PC's _ears and _prop for a critter: the head's pose from its stiff points, steadied once a look
        const Critter &cr = *look.critter;
        const float *p = s.points.data();
        const auto pt = [&](int i, int a) { return double(p[i * 3 + a]); };
        const auto mean = [&](const int *ids, int n, int a) {
            double m = 0;
            for (int i = 0; i < n; ++i) m += pt(ids[i], a) / n;
            return m;
        };
        const double e0x = mean(LEFT_EYE, 16, 0), e0y = mean(LEFT_EYE, 16, 1);
        const double e1x = mean(RIGHT_EYE, 16, 0), e1y = mean(RIGHT_EYE, 16, 1);
        const double topx = pt(TOP, 0), topy = pt(TOP, 1);
        const double tall = std::max(1.0, std::hypot(topx - pt(CHIN, 0), topy - pt(CHIN, 1)));
        const double upx = (topx - pt(CHIN, 0)) / tall, upy = (topy - pt(CHIN, 1)) / tall;
        double rx = -upy, ry = upx;
        if (rx * (e1x - e0x) + ry * (e1y - e0y) < 0) rx = -rx, ry = -ry;
        const double roll = std::atan2(ry, rx);
        const double face_w = std::hypot(pt(RIGHT_SIDE, 0) - pt(LEFT_SIDE, 0), pt(RIGHT_SIDE, 1) - pt(LEFT_SIDE, 1));
        const double turn = std::clamp(face_w / (tall * 0.82), 0.55, 1.0);
        const double gap = std::hypot(e1x - e0x, e1y - e0y);
        const float *sa = p + LEFT_SIDE * 3, *sb = p + RIGHT_SIDE * 3;
        if (sa[0] > sb[0]) std::swap(sa, sb);
        const double yaw = std::atan2(sb[2] - sa[2], std::max(1.0, double(std::hypot(sb[0] - sa[0], sb[1] - sa[1])))) * 180 / M_PI;
        // The pose comes straight from the face as it is placed in this picture: already steadied, and held to the head
        // (user 2027-01-01, trial 2679: ears floated off; 2027-01-02: "make sure the face filters are tightened up")
        double lv = roll, mx = 0, my = 0, back_x = 0, back_y = 0;
        Pose pose;
        if (head_fit(p, lv, mx, my, pose)) {
            const double fx = std::cos(lv), fy = std::sin(lv), ux = std::sin(lv), uy = -std::cos(lv);
            const double dx = mx - topx, dy = my - topy;
            const double along = dx * fx + dy * fy, up = (dx * ux + dy * uy) * 0.4;
            back_x = fx * along + ux * up, back_y = fy * along + uy * up;
        } else {
            lv = roll;
        }
        const double since = now - s.roll_time;
        const double roll_speed = since > 1e-3 && since < 0.3 ? std::remainder(roll - s.roll_was, 2 * M_PI) / since : 0;
        s.roll_was = roll, s.roll_time = now;
        const double Rx = std::cos(lv), Ry = std::sin(lv), Ux = std::sin(lv), Uy = -std::cos(lv);
        const double tilt_deg = lv * 180 / M_PI;
        // where a picture goes: scaled by k (across by k * squash), its pivot on (ax, ay), turned by deg
        const auto image_at = [&](unsigned tex, double iw, double ih, double ax, double ay, double px, double py, double k,
                                  double deg, double squash, float alpha) {
            const double c = std::cos(deg * M_PI / 180), sn = std::sin(deg * M_PI / 180);
            float xy[8];
            const double cx[4] = {0, iw, 0, iw}, cy[4] = {0, 0, ih, ih};
            for (int i = 0; i < 4; ++i) {
                const double lx = (cx[i] - px) * k * squash, ly = (cy[i] - py) * k;
                xy[i * 2] = float(ax + c * lx - sn * ly), xy[i * 2 + 1] = float(ay + sn * lx + c * ly);
            }
            const float a4[4] = {1, 1, 1, alpha};
            s.quad(reinterpret_cast<const float(&)[8]>(xy), width, height, tex, a4);
        };
        glEnable(GL_BLEND);
        glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
        // ears grow from the top of the head, either side of its middle (_on_head with deep 0.6)
        if (!cr.ears.empty()) {
            const double back_r = back_x * Rx + back_y * Ry, back_u = back_x * Ux + back_y * Uy;
            const double crx = topx + (Rx * back_r + Ux * back_u * 0.6);
            const double cry = topy + (Ry * back_r + Uy * back_u * 0.6);
            const auto root = [&](const Critter::Ear &e, double &x, double &y) {
                if (pose.size > 0) {
                    double sx, sy, sz;
                    ear_spot(e.side, e.spread, e.lift, e.size, e.w / std::max(1.0f, e.box_h), sx, sy, sz);
                    pose.at(sx, sy, sz, x, y);
                    return;
                }
                x = crx + (Rx * e.side * e.spread * turn + Ux * e.lift) * tall;
                y = cry + (Ry * e.side * e.spread * turn + Uy * e.lift) * tall;
            };
            double whole = 1;  // ears stay whole: shorter when there's no room above the head
            for (const auto &e : cr.ears) {
                double x, y;
                root(e, x, y);
                const double reach = e.size * tall * e.pivot_y / std::max(1.0f, e.box_h) * 1.04;
                whole = std::min(whole, std::max(0.2, (y - 4) / std::max(1.0, reach)));
            }
            s.ear_lag += (std::clamp(-roll_speed * 0.12, -0.35, 0.35) - s.ear_lag) * 0.25;
            const double t = now - s.started;
            for (const auto &e : cr.ears) {
                double x, y;
                root(e, x, y);
                const double k = e.size * tall * whole / std::max(1.0f, e.box_h);
                double angle = e.side * cr.bounce * std::sin(t * 9.0 + e.side) + s.ear_lag * 180 / M_PI * 0.3;
                const double beat = std::fmod(t, 3.2);
                if (cr.flick && beat < 0.25) angle -= e.side * 14 * std::sin(M_PI * beat / 0.25);
                image_at(e.texture, e.w, e.h, x, y, e.pivot_x, e.pivot_y, k, tilt_deg + angle, turn, float(fade));
            }
        }
        // a mane worn at the eyes, under the painted face (_prop's eye branch, SNUG)
        if (cr.mane) {
            const double t2 = std::cos(std::clamp(yaw, -55.0, 55.0) * M_PI / 180);
            double px = cr.mane_eye_x, py = cr.mane_eye_y;
            double k = gap / t2 / std::max(1e-3f, cr.mane_gap);
            double away_x = 0, away_y = 0;  // it goes round the head behind the eyes: that far back as the head turns
            if (pose.size > 0) {
                double ex, ey;
                pose.at(0, -2.6, MANE_Z, away_x, away_y);
                pose.at(0, -2.6, -3.4, ex, ey);
                away_x -= ex, away_y -= ey;
            }
            if (cr.mane_snug != 1) {
                const double mx = px, my = py + cr.mane_gap * 0.9;
                px = mx + (px - mx) / cr.mane_snug, py = my + (py - my) / cr.mane_snug;
                k *= cr.mane_snug;
            }
            image_at(cr.mane, cr.mane_w, cr.mane_h, (e0x + e1x) / 2 + away_x, (e0y + e1y) / 2 + away_y, px,
                     py, k, roll * 180 / M_PI, t2,
                     float(fade));
        }
        glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    }
    if (look.paint) paint(look.paint, look.paint_opacity, look.light, s.dim);
    glDisable(GL_BLEND);
    glUseProgram(0);
    glActiveTexture(GL_TEXTURE0);
    return 1;
}

void Fx::release_gl() {
    State &s = *s_;
    if (s.vao) glDeleteVertexArrays(1, &s.vao);
    if (s.vbo) glDeleteBuffers(1, &s.vbo);
    if (s.ibo) glDeleteBuffers(1, &s.ibo);
    if (s.program) glDeleteProgram(s.program);
    if (s.flat_vao) glDeleteVertexArrays(1, &s.flat_vao);
    if (s.flat_vbo) glDeleteBuffers(1, &s.flat_vbo);
    if (s.flat) glDeleteProgram(s.flat);
    s.vao = s.vbo = s.ibo = s.program = 0;
    s.flat = s.flat_vao = s.flat_vbo = 0;
    s.held_fruit = nullptr;
    s.failed = false;
}

}  // namespace facefx
