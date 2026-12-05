# OpenGL headers (Khronos)

`GL/glcorearb.h` and `KHR/khrplatform.h`, unchanged, from the Khronos OpenGL registry (as Mesa 25.2 ships them):
the OpenGL core profile's types and numbers that `native/core/src/gl.h` is compiled against on macOS and Linux.
MIT licence (each file keeps its notice).

The engine links no OpenGL library: it loads the system's own at run time (libEGL / libGL on Linux, the OpenGL
framework on macOS) and looks up each function it uses, so the media player and writers in the same library still
load on a computer whose graphics can't draw.

Only headers are here: nothing in this folder is built.
