# The phone's face finder and face drawing (facefx.h): the PC engine's own face_finder.cpp, face_draw.h and
# shader_face.h, built for Android. Only what Go Live's Face tab needs; nothing else of the engine.
cmake_minimum_required(VERSION 3.22.1)
project(sprigfaces CXX)

set(ENGINE ${CMAKE_CURRENT_SOURCE_DIR}/../../../../../../native/core)

# the two models, built in (as the PC engine does in native/core/CMakeLists.txt)
set(FACE_HEADER ${CMAKE_BINARY_DIR}/generated/face_models.h)
set(FACE_TEXT "// Made from native/core/models when the phone app is built. Don't edit.\n#pragma once\n")
foreach(FACE_PART DETECT MESH)
  string(TOLOWER ${FACE_PART} FACE_LOWER)
  set(FACE_FILE ${ENGINE}/models/face-${FACE_LOWER}.scface)
  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${FACE_FILE})
  file(READ ${FACE_FILE} FACE_HEX HEX)
  string(REGEX REPLACE "([0-9a-f][0-9a-f])" "0x\\1," FACE_BYTES "${FACE_HEX}")
  string(REGEX REPLACE "((0x..,){32})" "\\1\n" FACE_BYTES "${FACE_BYTES}")
  string(APPEND FACE_TEXT "static const unsigned char FACE_${FACE_PART}_MODEL[] = {\n${FACE_BYTES}\n};\n")
endforeach()
file(WRITE ${FACE_HEADER}.tmp "${FACE_TEXT}")
configure_file(${FACE_HEADER}.tmp ${FACE_HEADER} COPYONLY)

add_library(sprigfaces SHARED facefx.cpp facefx_jni.cpp ${ENGINE}/src/face_finder.cpp)
target_include_directories(sprigfaces PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${ENGINE}/include ${ENGINE}/src
                           ${CMAKE_BINARY_DIR}/generated)
target_compile_features(sprigfaces PRIVATE cxx_std_17)
target_compile_options(sprigfaces PRIVATE -O2 -Wall)
# (16 KB pages: Android 15+ phones and Play's rule for new apps)
target_link_options(sprigfaces PRIVATE "-Wl,-z,max-page-size=16384")
target_link_libraries(sprigfaces PRIVATE GLESv3 log android)
