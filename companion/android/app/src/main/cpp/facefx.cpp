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
constexpr double MIN_CUT = 3.0, BETA = 0.08, D_CUT = 5.0;
// led on by its own speed between looks: this share of the time since the camera saw it, at most LEAD_MOST seconds,
// by no more than LEAD_FAR of its width, and not once the finder stops sending (GONE_S); slower than LEAD_FROM widths
// a second is led less. A look SNAP widths away, or ODD times bigger or smaller, starts again from there.
constexpr double LEAD = 1.0, LEAD_MOST = 0.1, LEAD_FAR = 0.3, GONE_S = 0.2, LEAD_FROM = 0.3, SNAP = 0.6, ODD = 1.35;
constexpr double HOLD_S = 0.1, FADE_S = 0.12, FADE_IN_S = 0.25;  // a lost face stays one missed look, then fades
constexpr int LEFT_SIDE = 234, RIGHT_SIDE = 454, TOP = 10, CHIN = 152;
constexpr int LEFT_EYE[16] = {33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246};
constexpr int RIGHT_EYE[16] = {263, 249, 390, 373, 374, 380, 381, 382, 362, 398, 384, 385, 386, 387, 388, 466};
constexpr int LIPS[20] = {61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291, 409, 270, 269, 267, 0, 37, 39, 40, 185};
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
out vec4 out_colour;
void main() { out_colour = use > 0.5 ? texture(picture, v_uv) * colour.a : colour; }
)";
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
bool head_fit(const float *mesh, double &tilt, double &mid_x, double &mid_y) {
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
    double offered = -1e9;
    std::thread thread;
    // what the last look found (under lock)
    std::vector<float> found;  // 468 x (x, y 0..1, z a share of the width); empty: no face
    double found_time = 0;
    float found_skin = 0;
    uint64_t looks = 0;
    std::atomic<double> ms{0};

    // ---- the GL thread: the face as it is followed
    uint64_t taken = 0;           // the look last taken
    std::vector<double> x, dx;    // One Euro, in the drawing's pixels
    double t = 0;
    int width = 0, height = 0;
    double when = 0;              // when the look last taken was seen by the camera
    double seen = -1e9, started = 0;
    float skin = 0.6f;
    std::vector<float> points;    // 468 x 3, the drawing's pixels, steadied and led
    GLuint program = 0, vao = 0, vbo = 0, ibo = 0;
    GLuint flat = 0, flat_vao = 0, flat_vbo = 0;
    GLint flat_colour = -1, flat_use = -1;
    // how the head sits (the PC's Look.follow: head_fit, steadied once a look), for ears
    uint64_t pose_look = ~0ull;
    bool pose_ok = false;
    double level = 0, back_x = 0, back_y = 0, broad = 0, roll_was = 0, roll_speed = 0, roll_time = 0, ear_lag = 0;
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
                if (finder && steady() - offered > IDLE_S) finder.reset();  // let go of the models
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
        const GLuint fs = compile(GL_FRAGMENT_SHADER, es3(FACE_GLSL_FRAGMENT));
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
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, picture);
        glBindVertexArray(flat_vao);
        glBindBuffer(GL_ARRAY_BUFFER, flat_vbo);
        glBufferData(GL_ARRAY_BUFFER, sizeof v, v, GL_STREAM_DRAW);
        glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        glBindVertexArray(0);
        glBindBuffer(GL_ARRAY_BUFFER, 0);  // LiveGl's vertices come from the app's memory
    }

    // A new look: steadied (One Euro, as the PC's Look.follow), or a fresh start when it jumped.
    void take(const std::vector<float> &mesh, double time, float face_skin, double now) {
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
        const bool fresh = x.size() != n || now - seen > HOLD_S + FADE_S;
        bool restart = fresh;
        if (!fresh) {
            const double was = std::max(1.0, wide_of(x)), is = wide_of(raw);
            const double far = std::hypot(mid_of(raw, 0) - mid_of(x, 0), mid_of(raw, 1) - mid_of(x, 1));
            restart = far > SNAP * was || !(1 / ODD < is / was && is / was < ODD);
        }
        when = (0 <= now - time && now - time < 0.5) ? time : now;
        if (restart) {
            x = raw;
            dx.assign(n, 0);
            t = when;
            if (fresh) started = now;
        } else {
            const double gap = std::max(1e-3, when - t);
            t = when;
            const auto a = [&](double cut) {
                const double r = 2 * M_PI * cut * gap;
                return r / (r + 1);
            };
            const double ad = a(D_CUT);
            for (size_t i = 0; i < n; ++i) {
                dx[i] += ad * ((raw[i] - x[i]) / gap - dx[i]);
                const double r = 2 * M_PI * (MIN_CUT + BETA * std::abs(dx[i])) * gap;
                x[i] += (r / (r + 1)) * (raw[i] - x[i]);
            }
        }
        if (face_skin > 0) skin = skin + (face_skin - skin) * (restart ? 1.0f : 0.3f);
        seen = now;
    }

    // Where the face is now: the steadied face led on by its own speed (the whole face as one piece).
    void place(double now) {
        points.resize(x.size());
        const double since = now - when;
        const double lead = since > GONE_S ? 0.0 : std::clamp(since, 0.0, LEAD_MOST) * LEAD;
        double sx = 0, sy = 0, sz = 0;
        if (lead > 0) {
            std::vector<double> ax(POINTS), ay(POINTS), az(POINTS);
            for (int i = 0; i < POINTS; ++i) ax[i] = dx[i * 3], ay[i] = dx[i * 3 + 1], az[i] = dx[i * 3 + 2];
            const auto median = [](std::vector<double> &v) {
                std::nth_element(v.begin(), v.begin() + v.size() / 2, v.end());
                return v[v.size() / 2];
            };
            const double vx = median(ax), vy = median(ay), vz = median(az);
            const double wide = std::max(1.0, std::hypot(x[RIGHT_SIDE * 3] - x[LEFT_SIDE * 3],
                                                         x[RIGHT_SIDE * 3 + 1] - x[LEFT_SIDE * 3 + 1]));
            const double k_ = lead * std::min(1.0, std::hypot(vx, vy) / (LEAD_FROM * wide));
            sx = vx * k_, sy = vy * k_, sz = vz * k_;
            const double far = std::hypot(sx, sy), most = LEAD_FAR * wide;
            if (far > most) sx *= most / far, sy *= most / far, sz *= most / far;
        }
        for (int i = 0; i < POINTS; ++i) {
            points[i * 3] = static_cast<float>(x[i * 3] + sx);
            points[i * 3 + 1] = static_cast<float>(x[i * 3 + 1] + sy);
            points[i * 3 + 2] = static_cast<float>(x[i * 3 + 2] + sz);
        }
    }

    double fade(double now) const {
        const double lost = now - seen;
        if (lost <= HOLD_S) return std::min(1.0, (now - started) / FADE_IN_S);
        return std::max(0.0, 1 - (lost - HOLD_S) / FADE_S);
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
    return !s_->waiting && now - s_->offered >= 1.0 / rate - 0.004;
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
        s_->waiting = true;
        s_->offered = steady();
        if (!s_->thread.joinable()) s_->thread = std::thread([this] { s_->run(); });
    }
    s_->wake.notify_one();
}

float Fx::skin() const { return s_->skin; }

double Fx::look_ms() const { return s_->ms; }

int Fx::draw(unsigned camera, int width, int height, const Look &look, double now) {
    State &s = *s_;
    if (s.width != width || s.height != height) {  // another size: start again
        s.width = width, s.height = height;
        s.x.clear();
    }
    {
        std::lock_guard<std::mutex> hold(s.lock);
        if (s.looks != s.taken) {
            s.taken = s.looks;
            if (!s.found.empty()) s.take(s.found, s.found_time, s.found_skin, now);
        }
    }
    if (s.x.empty()) return 0;
    const double fade = s.fade(now);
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
        const double dx = (x - bw / 2) * k;
        const double dy = (fr.face_y + std::sin(nodded / deg) * fr.body * 0.2 - bh / 2) * k;
        const V2 spot{at.x + right.x * dx - up.x * dy, at.y + right.y * dx - up.y * dy};
        const double size = wide * k / (gap / std::max(0.5, std::cos(real)) * 1.75);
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
    const auto paint = [&](unsigned texture, float opacity, float light) {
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
        s.draw_shape(n, texture, camera);
    };
    if (look.makeup) paint(look.makeup, look.makeup_opacity, 0.4f);  // (the PC's touch_up: makeup at the look's amount)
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
        const double broad_now = std::sqrt(std::pow(pt(RIGHT_SIDE, 0) - pt(LEFT_SIDE, 0), 2) +
                                           std::pow(pt(RIGHT_SIDE, 1) - pt(LEFT_SIDE, 1), 2) +
                                           std::pow(pt(RIGHT_SIDE, 2) - pt(LEFT_SIDE, 2), 2));
        const double turn = std::clamp(face_w / (tall * 0.82), 0.55, 1.0);
        const double gap = std::hypot(e1x - e0x, e1y - e0y);
        const float *sa = p + LEFT_SIDE * 3, *sb = p + RIGHT_SIDE * 3;
        if (sa[0] > sb[0]) std::swap(sa, sb);
        const double yaw = std::atan2(sb[2] - sa[2], std::max(1.0, double(std::hypot(sb[0] - sa[0], sb[1] - sa[1])))) * 180 / M_PI;
        const bool new_look = s.pose_look != s.taken;
        if (new_look) {
            double tilt = roll, mx = 0, my = 0, bx, by;
            if (head_fit(p, tilt, mx, my)) {
                const double fx = std::cos(tilt), fy = std::sin(tilt), ux = std::sin(tilt), uy = -std::cos(tilt);
                const double dx = mx - topx, dy = my - topy;
                const double along = dx * fx + dy * fy, up = (dx * ux + dy * uy) * 0.4;
                bx = (fx * along + ux * up) / std::max(1.0, broad_now), by = (fy * along + uy * up) / std::max(1.0, broad_now);
            } else {
                tilt = roll, bx = 0, by = 0;
            }
            if (s.pose_ok) {
                s.level += (tilt - s.level) * 0.85, s.back_x += (bx - s.back_x) * 0.8, s.back_y += (by - s.back_y) * 0.8;
                s.broad += (broad_now - s.broad) * 0.6;
                s.roll_speed = (roll - s.roll_was) / std::max(1e-3, now - s.roll_time);
            } else {
                s.level = tilt, s.back_x = bx, s.back_y = by, s.broad = broad_now, s.roll_speed = 0;
            }
            s.roll_was = roll, s.roll_time = now, s.pose_look = s.taken, s.pose_ok = true;
        }
        // held tighter to the head (user 2027-01-01, trial 2679: ears floated off): steadied less, and between looks the
        // pose turns with the led mesh's own roll instead of waiting for the next look
        const double lv = s.level + std::remainder(roll - s.roll_was, 2 * M_PI);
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
            const double back_r = s.back_x * Rx + s.back_y * Ry, back_u = s.back_x * Ux + s.back_y * Uy;
            const double crx = topx + (Rx * back_r + Ux * back_u * 0.6) * s.broad;
            const double cry = topy + (Ry * back_r + Uy * back_u * 0.6) * s.broad;
            const auto root = [&](const Critter::Ear &e, double &x, double &y) {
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
            s.ear_lag += (std::clamp(-s.roll_speed * 0.12, -0.35, 0.35) - s.ear_lag) * 0.25;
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
            if (cr.mane_snug != 1) {
                const double mx = px, my = py + cr.mane_gap * 0.9;
                px = mx + (px - mx) / cr.mane_snug, py = my + (py - my) / cr.mane_snug;
                k *= cr.mane_snug;
            }
            image_at(cr.mane, cr.mane_w, cr.mane_h, (e0x + e1x) / 2, (e0y + e1y) / 2, px, py, k, roll * 180 / M_PI, t2,
                     float(fade));
        }
        glBlendFuncSeparate(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA, GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    }
    if (look.paint) paint(look.paint, look.paint_opacity, look.light);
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
