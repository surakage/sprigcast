// OpenGL for the engine on macOS and Linux (docs/native-engine.md "Mac and Linux", step 2): the system's own
// OpenGL loaded at run time, and a context of the engine's own with no window (it draws into its own textures, as
// the Direct3D 11 engine does on Windows). Linux: EGL (Mesa's surfaceless display, else a device or the default
// display); macOS: CGL, OpenGL 4.1 core. The functions are looked up by name into the table below, so nothing
// links against OpenGL and a computer without it still loads the rest of the library.
#pragma once

#include <GL/glcorearb.h>

#include <atomic>
#include <memory>
#include <mutex>
#include <string>
#include <thread>

namespace sc::gl {

// Every OpenGL function the engine calls: X(name, PFN type).
#define SC_GL_FUNCTIONS(X)                                                   \
    X(glGetError, PFNGLGETERRORPROC)                                         \
    X(glGetString, PFNGLGETSTRINGPROC)                                       \
    X(glGetIntegerv, PFNGLGETINTEGERVPROC)                                   \
    X(glEnable, PFNGLENABLEPROC)                                             \
    X(glDisable, PFNGLDISABLEPROC)                                           \
    X(glBlendFuncSeparate, PFNGLBLENDFUNCSEPARATEPROC)                       \
    X(glBlendEquation, PFNGLBLENDEQUATIONPROC)                               \
    X(glViewport, PFNGLVIEWPORTPROC)                                         \
    X(glScissor, PFNGLSCISSORPROC)                                           \
    X(glClearColor, PFNGLCLEARCOLORPROC)                                     \
    X(glClear, PFNGLCLEARPROC)                                               \
    X(glFlush, PFNGLFLUSHPROC)                                               \
    X(glFinish, PFNGLFINISHPROC)                                             \
    X(glPixelStorei, PFNGLPIXELSTOREIPROC)                                   \
    X(glReadPixels, PFNGLREADPIXELSPROC)                                     \
    X(glGenTextures, PFNGLGENTEXTURESPROC)                                   \
    X(glDeleteTextures, PFNGLDELETETEXTURESPROC)                             \
    X(glBindTexture, PFNGLBINDTEXTUREPROC)                                   \
    X(glActiveTexture, PFNGLACTIVETEXTUREPROC)                               \
    X(glTexImage2D, PFNGLTEXIMAGE2DPROC)                                     \
    X(glTexSubImage2D, PFNGLTEXSUBIMAGE2DPROC)                               \
    X(glTexImage3D, PFNGLTEXIMAGE3DPROC)                                     \
    X(glGenerateMipmap, PFNGLGENERATEMIPMAPPROC)                             \
    X(glClearBufferfv, PFNGLCLEARBUFFERFVPROC)                               \
    X(glTexParameteri, PFNGLTEXPARAMETERIPROC)                               \
    X(glTexParameteriv, PFNGLTEXPARAMETERIVPROC)                             \
    X(glTexParameterfv, PFNGLTEXPARAMETERFVPROC)                             \
    X(glGenFramebuffers, PFNGLGENFRAMEBUFFERSPROC)                           \
    X(glDeleteFramebuffers, PFNGLDELETEFRAMEBUFFERSPROC)                     \
    X(glBindFramebuffer, PFNGLBINDFRAMEBUFFERPROC)                           \
    X(glFramebufferTexture2D, PFNGLFRAMEBUFFERTEXTURE2DPROC)                 \
    X(glCheckFramebufferStatus, PFNGLCHECKFRAMEBUFFERSTATUSPROC)             \
    X(glBlitFramebuffer, PFNGLBLITFRAMEBUFFERPROC)                           \
    X(glCreateShader, PFNGLCREATESHADERPROC)                                 \
    X(glShaderSource, PFNGLSHADERSOURCEPROC)                                 \
    X(glCompileShader, PFNGLCOMPILESHADERPROC)                               \
    X(glGetShaderiv, PFNGLGETSHADERIVPROC)                                   \
    X(glGetShaderInfoLog, PFNGLGETSHADERINFOLOGPROC)                         \
    X(glDeleteShader, PFNGLDELETESHADERPROC)                                 \
    X(glCreateProgram, PFNGLCREATEPROGRAMPROC)                               \
    X(glAttachShader, PFNGLATTACHSHADERPROC)                                 \
    X(glBindAttribLocation, PFNGLBINDATTRIBLOCATIONPROC)                     \
    X(glBindFragDataLocation, PFNGLBINDFRAGDATALOCATIONPROC)                 \
    X(glLinkProgram, PFNGLLINKPROGRAMPROC)                                   \
    X(glGetProgramiv, PFNGLGETPROGRAMIVPROC)                                 \
    X(glGetProgramInfoLog, PFNGLGETPROGRAMINFOLOGPROC)                       \
    X(glDeleteProgram, PFNGLDELETEPROGRAMPROC)                               \
    X(glUseProgram, PFNGLUSEPROGRAMPROC)                                     \
    X(glGetUniformLocation, PFNGLGETUNIFORMLOCATIONPROC)                     \
    X(glUniform1i, PFNGLUNIFORM1IPROC)                                       \
    X(glUniform1f, PFNGLUNIFORM1FPROC)                                       \
    X(glUniform2f, PFNGLUNIFORM2FPROC)                                       \
    X(glUniform3f, PFNGLUNIFORM3FPROC)                                       \
    X(glUniform4f, PFNGLUNIFORM4FPROC)                                       \
    X(glUniform4fv, PFNGLUNIFORM4FVPROC)                                     \
    X(glUniform4uiv, PFNGLUNIFORM4UIVPROC)                                   \
    X(glGenSamplers, PFNGLGENSAMPLERSPROC)                                   \
    X(glDeleteSamplers, PFNGLDELETESAMPLERSPROC)                             \
    X(glGenQueries, PFNGLGENQUERIESPROC)                                     \
    X(glDeleteQueries, PFNGLDELETEQUERIESPROC)                               \
    X(glBeginQuery, PFNGLBEGINQUERYPROC)                                     \
    X(glEndQuery, PFNGLENDQUERYPROC)                                         \
    X(glGetQueryObjectiv, PFNGLGETQUERYOBJECTIVPROC)                         \
    X(glGetQueryObjectui64v, PFNGLGETQUERYOBJECTUI64VPROC)                   \
    X(glBindSampler, PFNGLBINDSAMPLERPROC)                                   \
    X(glSamplerParameteri, PFNGLSAMPLERPARAMETERIPROC)                       \
    X(glSamplerParameterfv, PFNGLSAMPLERPARAMETERFVPROC)                     \
    X(glGenVertexArrays, PFNGLGENVERTEXARRAYSPROC)                           \
    X(glDeleteVertexArrays, PFNGLDELETEVERTEXARRAYSPROC)                     \
    X(glBindVertexArray, PFNGLBINDVERTEXARRAYPROC)                           \
    X(glGenBuffers, PFNGLGENBUFFERSPROC)                                     \
    X(glDeleteBuffers, PFNGLDELETEBUFFERSPROC)                               \
    X(glBindBuffer, PFNGLBINDBUFFERPROC)                                     \
    X(glBufferData, PFNGLBUFFERDATAPROC)                                     \
    X(glBufferSubData, PFNGLBUFFERSUBDATAPROC)                               \
    X(glVertexAttribPointer, PFNGLVERTEXATTRIBPOINTERPROC)                   \
    X(glEnableVertexAttribArray, PFNGLENABLEVERTEXATTRIBARRAYPROC)           \
    X(glDrawElements, PFNGLDRAWELEMENTSPROC)                                 \
    X(glDrawArrays, PFNGLDRAWARRAYSPROC)                                     \
    X(glMapBufferRange, PFNGLMAPBUFFERRANGEPROC)                             \
    X(glUnmapBuffer, PFNGLUNMAPBUFFERPROC)                                   \
    X(glFenceSync, PFNGLFENCESYNCPROC)                                       \
    X(glClientWaitSync, PFNGLCLIENTWAITSYNCPROC)                             \
    X(glDeleteSync, PFNGLDELETESYNCPROC)

#define SC_GL_DECLARE(name, type) extern type name;
SC_GL_FUNCTIONS(SC_GL_DECLARE)
#undef SC_GL_DECLARE

// The engine's OpenGL context: made once per device, used by one thread at a time (Current below).
class Context {
public:
    // A context with no window, on the system's default graphics. nullptr (and `why`) when there's no OpenGL
    // 3.3 core to be had: no driver, or only one too old.
    static std::unique_ptr<Context> make(std::string &why);
    virtual ~Context() = default;
    virtual bool make_current() = 0;
    virtual void release_current() = 0;
    // What draws: GL_RENDERER and GL_VERSION, and whether it's a software renderer (llvmpipe, Apple's software one).
    std::string renderer, version;
    bool software = false;
    std::atomic<std::thread::id> holder{};  // the thread it is current on (Current), none between blocks
};

// The context made current on this thread for a block, and let go after (another thread may use it next). A block
// inside another on the same thread (the engine's frame thread holds it for a whole frame, gl_engine.cpp) uses it
// as it is and lets go of nothing.
class Current {
public:
    explicit Current(Context &context) : context_(context) {
        const std::thread::id me = std::this_thread::get_id();
        if (context.holder.load() == me) {
            inner_ = ok_ = true;
            return;
        }
        ok_ = context.make_current();
        if (ok_) context.holder.store(me);
    }
    ~Current() {
        if (inner_ || !ok_) return;  // a context that couldn't be made current was never taken
        context_.holder.store(std::thread::id());
        context_.release_current();
    }
    Current(const Current &) = delete;
    Current &operator=(const Current &) = delete;
    bool ok() const { return ok_; }

private:
    Context &context_;
    bool ok_ = false;
    bool inner_ = false;
};

// Compiles and links a program from GLSL; 0 (and `why`: the driver's first complaint) when it won't.
GLuint program(const char *vertex, const char *fragment, std::string &why);

}  // namespace sc::gl
