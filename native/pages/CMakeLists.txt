# SprigCastPages: web page leaves drawn by CEF (Chromium Embedded Framework, BSD), in a program of its own
# (user 2026-12-15: move web pages to CEF on the newest Chromium, then remove Qt WebEngine). It speaks the same pipe
# messages as app/browser_helper.py's Qt helper, so SprigCast talks to either the same way.
#
# CEF's own ready-made build (the "minimal" distribution from cef-builds.spotifycdn.com) is fetched, never copied in:
#   -DCEF_URL=<.tar.bz2 address> -DCEF_SHA1=<its sha1>   (the workflow picks the newest stable one)
#   -DCEF_ROOT=<folder>                                   (a distribution already unpacked)
# Everything the helper needs lands in one folder (build/out): the helper, libcef and CEF's resources.
cmake_minimum_required(VERSION 3.25)
project(SprigCastPages C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(USE_SANDBOX OFF CACHE BOOL "" FORCE)  # pages run like OBS's: no Chromium sandbox processes to ship
set(CMAKE_CONFIGURATION_TYPES Release CACHE STRING "" FORCE)

if(NOT CEF_ROOT)
    if(NOT CEF_URL)
        message(FATAL_ERROR "SprigCastPages needs -DCEF_URL=... (and -DCEF_SHA1=...) or -DCEF_ROOT=...")
    endif()
    include(FetchContent)
    if(CEF_SHA1)
        FetchContent_Declare(cef URL "${CEF_URL}" URL_HASH SHA1=${CEF_SHA1} DOWNLOAD_EXTRACT_TIMESTAMP TRUE)
    else()
        FetchContent_Declare(cef URL "${CEF_URL}" DOWNLOAD_EXTRACT_TIMESTAMP TRUE)
    endif()
    FetchContent_Populate(cef)
    set(CEF_ROOT "${cef_SOURCE_DIR}")
endif()
list(APPEND CMAKE_MODULE_PATH "${CEF_ROOT}/cmake")
find_package(CEF REQUIRED)
add_subdirectory(${CEF_LIBCEF_DLL_WRAPPER_PATH} libcef_dll_wrapper)

set(CEF_TARGET SprigCastPages)
set(CEF_TARGET_OUT_DIR ${CMAKE_BINARY_DIR}/out)
set(SOURCES src/main.cpp)
file(COPY "${CEF_ROOT}/LICENSE.txt" DESTINATION "${CEF_TARGET_OUT_DIR}")  # CEF's licence goes with it

if(OS_WINDOWS)
    ADD_LOGICAL_TARGET("libcef_lib" "${CEF_LIB_DEBUG}" "${CEF_LIB_RELEASE}")
    add_executable(${CEF_TARGET} WIN32 ${SOURCES})
    SET_EXECUTABLE_TARGET_PROPERTIES(${CEF_TARGET})
    set_target_properties(${CEF_TARGET} PROPERTIES RUNTIME_OUTPUT_DIRECTORY_RELEASE ${CEF_TARGET_OUT_DIR})
    ADD_WINDOWS_MANIFEST("${CMAKE_CURRENT_SOURCE_DIR}/win" "${CEF_TARGET}" "exe")
    add_dependencies(${CEF_TARGET} libcef_dll_wrapper)
    target_link_libraries(${CEF_TARGET} libcef_lib libcef_dll_wrapper ${CEF_STANDARD_LIBS})
    COPY_FILES("${CEF_TARGET}" "${CEF_BINARY_FILES}" "${CEF_BINARY_DIR}" "${CEF_TARGET_OUT_DIR}")
    COPY_FILES("${CEF_TARGET}" "${CEF_RESOURCE_FILES}" "${CEF_RESOURCE_DIR}" "${CEF_TARGET_OUT_DIR}")
elseif(OS_LINUX)
    ADD_LOGICAL_TARGET("libcef_lib" "${CEF_LIB_DEBUG}" "${CEF_LIB_RELEASE}")
    add_executable(${CEF_TARGET} ${SOURCES})
    SET_EXECUTABLE_TARGET_PROPERTIES(${CEF_TARGET})
    add_dependencies(${CEF_TARGET} libcef_dll_wrapper)
    target_link_libraries(${CEF_TARGET} libcef_lib libcef_dll_wrapper ${CEF_STANDARD_LIBS} rt)
    set_target_properties(${CEF_TARGET} PROPERTIES INSTALL_RPATH "$ORIGIN" BUILD_WITH_INSTALL_RPATH TRUE
                          RUNTIME_OUTPUT_DIRECTORY ${CEF_TARGET_OUT_DIR})
    COPY_FILES("${CEF_TARGET}" "${CEF_BINARY_FILES}" "${CEF_BINARY_DIR}" "${CEF_TARGET_OUT_DIR}")
    COPY_FILES("${CEF_TARGET}" "${CEF_RESOURCE_FILES}" "${CEF_RESOURCE_DIR}" "${CEF_TARGET_OUT_DIR}")
else()
    message(FATAL_ERROR "SprigCastPages: Windows and Linux first; the Mac app bundle comes next")
endif()
