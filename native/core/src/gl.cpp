// OpenGL loaded at run time, and the engine's own context with no window (gl.h).
#include "gl.h"

#include "base.h"

#include <dlfcn.h>

#include <cstring>
#include <vector>

namespace sc::gl {

#define SC_GL_DEFINE(name, type) type name = nullptr;
SC_GL_FUNCTIONS(SC_GL_DEFINE)
#undef SC_GL_DEFINE

namespace {

using Lookup = void *(*)(const char *);

// Fills the table once; false (and `why`) when a function is missing. Must run with a context current on EGL:
// eglGetProcAddress answers for any name, but a function is only usable once a context exists.
bool load_functions(Lookup lookup, std::string &why) {
    static std::mutex lock;
    static bool loaded = false;
    std::lock_guard<std::mutex> hold(lock);
    if (loaded) return true;
#define SC_GL_LOAD(name, type)                                              \
    name = reinterpret_cast<type>(lookup(#name));                           \
    if (!name) {                                                            \
        why = "this OpenGL has no " #name;                                  \
        return false;                                                       \
    }
    SC_GL_FUNCTIONS(SC_GL_LOAD)
#undef SC_GL_LOAD
    loaded = true;
    return true;
}

bool is_software(const std::string &renderer) {
    for (const char *name : {"llvmpipe", "softpipe", "Software", "software", "SVGA3D", "Apple Software"})
        if (renderer.find(name) != std::string::npos) return true;
    return false;
}

// What every context checks once made and current: the functions, and at least OpenGL 3.3 core.
bool finish(Context &c, Lookup lookup, std::string &why) {
    if (!load_functions(lookup, why)) return false;
    GLint major = 0, minor = 0;
    glGetIntegerv(GL_MAJOR_VERSION, &major);
    glGetIntegerv(GL_MINOR_VERSION, &minor);
    if (major * 10 + minor < 33) {
        why = "OpenGL " + std::to_string(major) + "." + std::to_string(minor) + " (3.3 is needed)";
        return false;
    }
    const auto text = [](GLenum what) {
        const GLubyte *s = glGetString(what);
        return s ? std::string(reinterpret_cast<const char *>(s)) : std::string();
    };
    c.renderer = text(GL_RENDERER);
    c.version = text(GL_VERSION);
    c.software = is_software(c.renderer);
    return true;
}

}  // namespace

#if defined(__APPLE__)

// ---- macOS: CGL, OpenGL 4.1 core (the newest the Mac has), no window -------------------------------------------

typedef struct _CGLContextObject *CGLContextObj;
typedef struct _CGLPixelFormatObject *CGLPixelFormatObj;
typedef int CGLError;
typedef int CGLPixelFormatAttribute;
constexpr CGLPixelFormatAttribute kCGLPFAAllowOfflineRenderers = 96, kCGLPFAAccelerated = 73,
                                  kCGLPFAOpenGLProfile = 99, kCGLOGLPVersion_3_2_Core = 0x3200,
                                  kCGLPFAColorSize = 8, kCGLPFASupportsAutomaticGraphicsSwitching = 101;

namespace {

void *opengl_framework() {
    static void *lib = dlopen("/System/Library/Frameworks/OpenGL.framework/OpenGL", RTLD_LAZY | RTLD_LOCAL);
    return lib;
}

void *mac_lookup(const char *name) { return dlsym(opengl_framework(), name); }

using ChooseFn = CGLError (*)(const CGLPixelFormatAttribute *, CGLPixelFormatObj *, int *);
using CreateFn = CGLError (*)(CGLPixelFormatObj, CGLContextObj, CGLContextObj *);
using DestroyFormatFn = CGLError (*)(CGLPixelFormatObj);
using DestroyFn = CGLError (*)(CGLContextObj);
using SetCurrentFn = CGLError (*)(CGLContextObj);

class CglContext : public Context {
public:
    CGLContextObj context = nullptr;
    SetCurrentFn set_current = nullptr;
    DestroyFn destroy = nullptr;
    std::mutex lock;  // one thread at a time
    ~CglContext() override {
        if (context && destroy) destroy(context);
    }
    bool make_current() override {
        lock.lock();
        if (set_current(context) == 0) return true;
        lock.unlock();
        return false;
    }
    void release_current() override {
        set_current(nullptr);
        lock.unlock();
    }
};

}  // namespace

std::unique_ptr<Context> Context::make(std::string &why) {
    if (!opengl_framework()) {
        why = "the OpenGL framework didn't load";
        return nullptr;
    }
    auto choose = reinterpret_cast<ChooseFn>(mac_lookup("CGLChoosePixelFormat"));
    auto create = reinterpret_cast<CreateFn>(mac_lookup("CGLCreateContext"));
    auto destroy_format = reinterpret_cast<DestroyFormatFn>(mac_lookup("CGLDestroyPixelFormat"));
    auto c = std::make_unique<CglContext>();
    c->destroy = reinterpret_cast<DestroyFn>(mac_lookup("CGLDestroyContext"));
    c->set_current = reinterpret_cast<SetCurrentFn>(mac_lookup("CGLSetCurrentContext"));
    if (!choose || !create || !destroy_format || !c->destroy || !c->set_current) {
        why = "CGL is missing";
        return nullptr;
    }
    // The graphics card first (a MacBook Pro's discrete one may sleep: offline renderers are allowed, and
    // automatic switching keeps the integrated one when that's what's running); then any, which on a Mac with
    // none (a build machine) is Apple's software renderer.
    const CGLPixelFormatAttribute hardware[] = {kCGLPFAOpenGLProfile, kCGLOGLPVersion_3_2_Core, kCGLPFAColorSize, 24,
                                                kCGLPFAAccelerated, kCGLPFAAllowOfflineRenderers,
                                                kCGLPFASupportsAutomaticGraphicsSwitching, 0};
    const CGLPixelFormatAttribute any[] = {kCGLPFAOpenGLProfile, kCGLOGLPVersion_3_2_Core, kCGLPFAColorSize, 24,
                                           kCGLPFAAllowOfflineRenderers, 0};
    CGLPixelFormatObj format = nullptr;
    int count = 0;
    if (choose(hardware, &format, &count) != 0 || !format) choose(any, &format, &count);
    if (!format) {
        why = "no OpenGL 3.2 core pixel format";
        return nullptr;
    }
    const CGLError made = create(format, nullptr, &c->context);
    destroy_format(format);
    if (made != 0 || !c->context) {
        why = "CGLCreateContext failed (" + std::to_string(made) + ")";
        return nullptr;
    }
    Current current(*c);
    if (!current.ok()) {
        why = "the OpenGL context couldn't be made current";
        return nullptr;
    }
    if (!finish(*c, mac_lookup, why)) return nullptr;
    return c;
}

#else

// ---- Linux: EGL with no surface (Mesa's surfaceless display, else a graphics device, else the default) --------

using EGLDisplay = void *;
using EGLConfig = void *;
using EGLContext = void *;
using EGLSurface = void *;
using EGLDeviceEXT = void *;
using EGLint = int32_t;
using EGLBoolean = unsigned;
using EGLenum = unsigned;
constexpr EGLint EGL_NONE = 0x3038, EGL_SURFACE_TYPE = 0x3033, EGL_PBUFFER_BIT = 0x0001,
                 EGL_RENDERABLE_TYPE = 0x3040, EGL_OPENGL_BIT = 0x0008, EGL_RED_SIZE = 0x3024,
                 EGL_GREEN_SIZE = 0x3023, EGL_BLUE_SIZE = 0x3022, EGL_ALPHA_SIZE = 0x3021,
                 EGL_CONTEXT_MAJOR_VERSION = 0x3098, EGL_CONTEXT_MINOR_VERSION = 0x30FB,
                 EGL_CONTEXT_OPENGL_PROFILE_MASK = 0x30FD, EGL_CONTEXT_OPENGL_CORE_PROFILE_BIT = 0x0001,
                 EGL_WIDTH = 0x3057, EGL_HEIGHT = 0x3056, EGL_EXTENSIONS = 0x3055;
constexpr EGLenum EGL_OPENGL_API = 0x30A2, EGL_PLATFORM_SURFACELESS_MESA = 0x31DD, EGL_PLATFORM_DEVICE_EXT = 0x313F;

namespace {

struct Egl {
    void *lib = nullptr;
    void *(*GetProcAddress)(const char *) = nullptr;
    EGLDisplay (*GetDisplay)(void *) = nullptr;
    EGLDisplay (*GetPlatformDisplay)(EGLenum, void *, const intptr_t *) = nullptr;
    EGLDisplay (*GetPlatformDisplayEXT)(EGLenum, void *, const EGLint *) = nullptr;
    EGLBoolean (*QueryDevicesEXT)(EGLint, EGLDeviceEXT *, EGLint *) = nullptr;
    EGLBoolean (*Initialize)(EGLDisplay, EGLint *, EGLint *) = nullptr;
    EGLBoolean (*Terminate)(EGLDisplay) = nullptr;
    EGLBoolean (*BindAPI)(EGLenum) = nullptr;
    EGLBoolean (*ChooseConfig)(EGLDisplay, const EGLint *, EGLConfig *, EGLint, EGLint *) = nullptr;
    EGLContext (*CreateContext)(EGLDisplay, EGLConfig, EGLContext, const EGLint *) = nullptr;
    EGLBoolean (*DestroyContext)(EGLDisplay, EGLContext) = nullptr;
    EGLSurface (*CreatePbufferSurface)(EGLDisplay, EGLConfig, const EGLint *) = nullptr;
    EGLBoolean (*DestroySurface)(EGLDisplay, EGLSurface) = nullptr;
    EGLBoolean (*MakeCurrent)(EGLDisplay, EGLSurface, EGLSurface, EGLContext) = nullptr;
    const char *(*QueryString)(EGLDisplay, EGLint) = nullptr;
};

const Egl *egl() {
    static Egl e;
    static bool tried = false;
    static std::mutex lock;
    std::lock_guard<std::mutex> hold(lock);
    if (tried) return e.lib ? &e : nullptr;
    tried = true;
    void *lib = dlopen("libEGL.so.1", RTLD_LAZY | RTLD_LOCAL);
    if (!lib) lib = dlopen("libEGL.so", RTLD_LAZY | RTLD_LOCAL);
    if (!lib) return nullptr;
    e.GetProcAddress = reinterpret_cast<void *(*)(const char *)>(dlsym(lib, "eglGetProcAddress"));
    if (!e.GetProcAddress) return nullptr;
    const auto find = [&](auto &slot, const char *name) {
        void *f = dlsym(lib, name);
        if (!f) f = e.GetProcAddress(name);
        slot = reinterpret_cast<std::remove_reference_t<decltype(slot)>>(f);
        return slot != nullptr;
    };
    bool ok = find(e.GetDisplay, "eglGetDisplay") && find(e.Initialize, "eglInitialize") &&
              find(e.Terminate, "eglTerminate") && find(e.BindAPI, "eglBindAPI") &&
              find(e.ChooseConfig, "eglChooseConfig") && find(e.CreateContext, "eglCreateContext") &&
              find(e.DestroyContext, "eglDestroyContext") && find(e.CreatePbufferSurface, "eglCreatePbufferSurface") &&
              find(e.DestroySurface, "eglDestroySurface") && find(e.MakeCurrent, "eglMakeCurrent") &&
              find(e.QueryString, "eglQueryString");
    if (!ok) return nullptr;
    find(e.GetPlatformDisplay, "eglGetPlatformDisplay");
    find(e.GetPlatformDisplayEXT, "eglGetPlatformDisplayEXT");
    find(e.QueryDevicesEXT, "eglQueryDevicesEXT");
    e.lib = lib;
    return &e;
}

void *egl_lookup(const char *name) {
    const Egl *e = egl();
    return e ? e->GetProcAddress(name) : nullptr;
}

class EglContext : public Context {
public:
    const Egl *e = nullptr;
    EGLDisplay display = nullptr;
    EGLContext context = nullptr;
    EGLSurface surface = nullptr;  // a 1 x 1 pbuffer, only where the display can't go without one
    std::mutex lock;
    ~EglContext() override {
        if (!display) return;
        if (context) e->DestroyContext(display, context);
        if (surface) e->DestroySurface(display, surface);
    }
    bool make_current() override {
        lock.lock();
        if (e->MakeCurrent(display, surface, surface, context)) return true;
        lock.unlock();
        return false;
    }
    void release_current() override {
        e->MakeCurrent(display, nullptr, nullptr, nullptr);
        lock.unlock();
    }
};

bool has(const char *list, const char *name) {
    if (!list) return false;
    const size_t n = std::strlen(name);
    for (const char *at = std::strstr(list, name); at; at = std::strstr(at + 1, name))
        if ((at == list || at[-1] == ' ') && (at[n] == ' ' || at[n] == '\0')) return true;
    return false;
}

// Tries one display: a context on it, current. False to try the next.
bool try_display(EglContext &c, EGLDisplay display, std::string &why) {
    const Egl &e = *c.e;
    if (!display) return false;
    EGLint major = 0, minor = 0;
    if (!e.Initialize(display, &major, &minor)) return false;
    if (!e.BindAPI(EGL_OPENGL_API)) {
        why = "EGL has no desktop OpenGL";
        return false;
    }
    const EGLint want[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_BIT, EGL_RED_SIZE, 8,
                           EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8, EGL_NONE};
    const EGLint any[] = {EGL_RENDERABLE_TYPE, EGL_OPENGL_BIT, EGL_NONE};
    EGLConfig config = nullptr;
    EGLint count = 0;
    if (!e.ChooseConfig(display, want, &config, 1, &count) || count < 1) {
        count = 0;
        if (!e.ChooseConfig(display, any, &config, 1, &count) || count < 1) {
            why = "no EGL configuration for OpenGL";
            return false;
        }
    }
    const EGLint attrs[] = {EGL_CONTEXT_MAJOR_VERSION, 3, EGL_CONTEXT_MINOR_VERSION, 3,
                            EGL_CONTEXT_OPENGL_PROFILE_MASK, EGL_CONTEXT_OPENGL_CORE_PROFILE_BIT, EGL_NONE};
    EGLContext context = e.CreateContext(display, config, nullptr, attrs);
    if (!context) {
        why = "no OpenGL 3.3 core context";
        return false;
    }
    c.display = display;
    c.context = context;
    if (!has(e.QueryString(display, EGL_EXTENSIONS), "EGL_KHR_surfaceless_context")) {
        const EGLint size[] = {EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE};
        c.surface = e.CreatePbufferSurface(display, config, size);
    }
    return true;
}

}  // namespace

std::unique_ptr<Context> Context::make(std::string &why) {
    const Egl *e = egl();
    if (!e) {
        why = "libEGL isn't there";
        return nullptr;
    }
    auto c = std::make_unique<EglContext>();
    c->e = e;
    const char *client = e->QueryString(nullptr, EGL_EXTENSIONS);  // EGL 1.5 client extensions
    const auto platform = [&](EGLenum kind, void *native) -> EGLDisplay {
        if (e->GetPlatformDisplay) return e->GetPlatformDisplay(kind, native, nullptr);
        if (e->GetPlatformDisplayEXT) return e->GetPlatformDisplayEXT(kind, native, nullptr);
        return nullptr;
    };
    bool made = false;
    // NVIDIA's own driver: its first device. Mesa (Intel, AMD, and the software renderer): surfaceless, which needs
    // no X or Wayland. Else the default display, as an X or Wayland desktop gives it.
    if (has(client, "EGL_EXT_platform_device") && e->QueryDevicesEXT) {
        EGLDeviceEXT devices[8] = {};
        EGLint count = 0;
        if (e->QueryDevicesEXT(8, devices, &count) && count > 0) made = try_display(*c, platform(EGL_PLATFORM_DEVICE_EXT, devices[0]), why);
    }
    if (!made && has(client, "EGL_MESA_platform_surfaceless"))
        made = try_display(*c, platform(EGL_PLATFORM_SURFACELESS_MESA, nullptr), why);
    if (!made) made = try_display(*c, e->GetDisplay(nullptr), why);
    if (!made) {
        if (why.empty()) why = "no EGL display took an OpenGL context";
        return nullptr;
    }
    Current current(*c);
    if (!current.ok()) {
        why = "the OpenGL context couldn't be made current";
        return nullptr;
    }
    if (!finish(*c, egl_lookup, why)) return nullptr;
    return c;
}

#endif

namespace {

GLuint shader(GLenum kind, const char *text, std::string &why) {
    GLuint s = glCreateShader(kind);
    glShaderSource(s, 1, &text, nullptr);
    glCompileShader(s);
    GLint ok = 0;
    glGetShaderiv(s, GL_COMPILE_STATUS, &ok);
    if (ok) return s;
    char log[512] = {};
    glGetShaderInfoLog(s, sizeof log - 1, nullptr, log);
    why = std::string(kind == GL_VERTEX_SHADER ? "vertex shader: " : "fragment shader: ") + log;
    const size_t end = why.find_first_of("\r\n");
    if (end != std::string::npos) why.resize(end);
    glDeleteShader(s);
    return 0;
}

}  // namespace

GLuint program(const char *vertex, const char *fragment, std::string &why) {
    GLuint vs = shader(GL_VERTEX_SHADER, vertex, why);
    if (!vs) return 0;
    GLuint fs = shader(GL_FRAGMENT_SHADER, fragment, why);
    if (!fs) {
        glDeleteShader(vs);
        return 0;
    }
    GLuint p = glCreateProgram();
    glAttachShader(p, vs);
    glAttachShader(p, fs);
    glBindAttribLocation(p, 0, "in_pos");
    glBindAttribLocation(p, 1, "in_uv");
    glLinkProgram(p);
    glDeleteShader(vs);
    glDeleteShader(fs);
    GLint ok = 0;
    glGetProgramiv(p, GL_LINK_STATUS, &ok);
    if (ok) return p;
    char log[512] = {};
    glGetProgramInfoLog(p, sizeof log - 1, nullptr, log);
    why = std::string("linking: ") + log;
    glDeleteProgram(p);
    return 0;
}

}  // namespace sc::gl
