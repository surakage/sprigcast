# SprigCastCaptions: what the streamer says, as words, in a program of its own (store/live_captions.py).
# whisper.cpp (MIT) runs the tiny Whisper speech model on the processor. It is fetched at the version below, never
# copied in (-DFETCHCONTENT_SOURCE_DIR_WHISPER=<folder> uses a copy already on disk).
#
# On x86-64 the processor code is built several times (SSE 4.2, AVX, AVX2, AVX-512...) and the helper loads the best
# one the PC has at start, so it runs on 2013-era processors (no AVX2) as well as new ones. Everything the helper needs
# lands in one folder (build/out): the helper, whisper and ggml libraries, and whisper.cpp's license.
cmake_minimum_required(VERSION 3.25)
project(SprigCastCaptions C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded")  # no Visual C++ runtime to install
set(OUT ${CMAKE_BINARY_DIR}/out)
foreach(kind RUNTIME LIBRARY ARCHIVE)
    set(CMAKE_${kind}_OUTPUT_DIRECTORY ${OUT})
    foreach(config Release RelWithDebInfo Debug MinSizeRel)
        string(TOUPPER ${config} upper)
        set(CMAKE_${kind}_OUTPUT_DIRECTORY_${upper} ${OUT})
    endforeach()
endforeach()
if(APPLE)
    set(CMAKE_INSTALL_RPATH "@loader_path")
    set(CMAKE_BUILD_WITH_INSTALL_RPATH ON)
elseif(UNIX)
    set(CMAKE_INSTALL_RPATH "$ORIGIN")
    set(CMAKE_BUILD_WITH_INSTALL_RPATH ON)
endif()

set(BUILD_SHARED_LIBS ON CACHE BOOL "" FORCE)
set(WHISPER_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(WHISPER_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(WHISPER_BUILD_SERVER OFF CACHE BOOL "" FORCE)
set(WHISPER_CURL OFF CACHE BOOL "" FORCE)
set(WHISPER_SDL2 OFF CACHE BOOL "" FORCE)
set(GGML_NATIVE OFF CACHE BOOL "" FORCE)    # never tuned to the build machine: it runs on the streamer's PC
set(GGML_OPENMP OFF CACHE BOOL "" FORCE)    # ggml's own threads: no OpenMP library to ship
set(GGML_METAL OFF CACHE BOOL "" FORCE)     # the processor only: light and the same on every Mac
set(GGML_BLAS OFF CACHE BOOL "" FORCE)
set(GGML_VULKAN OFF CACHE BOOL "" FORCE)
set(GGML_CUDA OFF CACHE BOOL "" FORCE)
if(CMAKE_SYSTEM_PROCESSOR MATCHES "^(x86_64|AMD64|amd64|x64)$" AND NOT CMAKE_OSX_ARCHITECTURES MATCHES "arm64")
    set(GGML_BACKEND_DL ON CACHE BOOL "" FORCE)
    set(GGML_CPU_ALL_VARIANTS ON CACHE BOOL "" FORCE)
    set(SPRIGCAST_CPU_VARIANTS ON)
endif()

include(FetchContent)
FetchContent_Declare(whisper
    GIT_REPOSITORY https://github.com/ggml-org/whisper.cpp.git
    GIT_TAG v1.9.6
    GIT_SHALLOW TRUE)
FetchContent_MakeAvailable(whisper)

add_executable(SprigCastCaptions src/captions.cpp)
target_link_libraries(SprigCastCaptions PRIVATE whisper ggml)
if(SPRIGCAST_CPU_VARIANTS)
    target_compile_definitions(SprigCastCaptions PRIVATE SPRIGCAST_CPU_VARIANTS=1)
endif()
if(WIN32)
    set_target_properties(SprigCastCaptions PROPERTIES WIN32_EXECUTABLE TRUE)  # no console window of its own
    target_compile_definitions(SprigCastCaptions PRIVATE UNICODE _UNICODE NOMINMAX)
    target_link_options(SprigCastCaptions PRIVATE /ENTRY:wmainCRTStartup)
endif()

# The processor variants shipped (each ~1.3 MB): plain x86-64 and SSE 4.2 for the oldest, Sandy/Ivy Bridge and Piledriver
# for 2011-2014 PCs with AVX but no AVX2 (Ivy Bridge's also fits AMD's Jaguar laptops), Haswell for AVX2, Alder Lake for
# newer Intel, Skylake-X and Zen 4 for AVX-512. The other AVX-512 ones only add a little speed on server chips.
# Build the "captions" target: the helper, then the variants not shipped are taken out of the folder.
add_custom_target(captions ALL DEPENDS SprigCastCaptions)
if(SPRIGCAST_CPU_VARIANTS)
    set(dropped)
    foreach(variant cannonlake cascadelake cooperlake icelake sapphirerapids)
        list(APPEND dropped ${OUT}/${CMAKE_SHARED_LIBRARY_PREFIX}ggml-cpu-${variant}${CMAKE_SHARED_LIBRARY_SUFFIX})
    endforeach()
    add_custom_command(TARGET captions POST_BUILD COMMAND ${CMAKE_COMMAND} -E rm -f ${dropped})
endif()

# whisper.cpp's MIT license goes wherever the helper goes (packaging copies the whole folder).
add_custom_command(TARGET SprigCastCaptions POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E copy_if_different ${whisper_SOURCE_DIR}/LICENSE ${OUT}/WHISPER-CPP-LICENSE.txt)
