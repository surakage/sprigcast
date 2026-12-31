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
constexpr int LEFT_SIDE = 234, RIGHT_SIDE = 454;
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
        return true;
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
    if (!touch && !look.paint && !look.makeup) return 0;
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
    s.vao = s.vbo = s.ibo = s.program = 0;
    s.failed = false;
}

}  // namespace facefx
