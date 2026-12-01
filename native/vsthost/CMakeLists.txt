# SprigCastVst: a VST3 plugin as a sound filter, in a program of its own (src/sprigcast/core/vst.py).
# A plugin that crashes or hangs takes only this program down: SprigCast passes the sound on unfiltered.
# The VST3 SDK is MIT licensed (v3.8 and later); it is fetched at the version below, never copied in
# (-DFETCHCONTENT_SOURCE_DIR_VST3SDK=<folder> uses a copy already on disk).
cmake_minimum_required(VERSION 3.25)
project(SprigCastVst C CXX)
if(APPLE)
    enable_language(OBJCXX)
endif()

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
# The C++ runtime built in (/MT), as the kit's own libraries are with SMTG_USE_STATIC_CRT: nothing to install.
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")

include(FetchContent)
set(SMTG_ENABLE_VSTGUI_SUPPORT OFF CACHE BOOL "" FORCE)
set(SMTG_ENABLE_VST3_HOSTING_EXAMPLES OFF CACHE BOOL "" FORCE)
set(SMTG_ENABLE_VST3_PLUGIN_EXAMPLES ${SPRIGCAST_VST_TEST_PLUGINS} CACHE BOOL "" FORCE)
set(SMTG_RUN_VST_VALIDATOR OFF CACHE BOOL "" FORCE)
set(SMTG_CREATE_PLUGIN_LINK OFF CACHE BOOL "" FORCE)
set(SMTG_USE_STATIC_CRT ON CACHE BOOL "" FORCE)  # no Visual C++ runtime to install, as sprigcore.dll
set(SMTG_ENABLE_USE_OF_JACK OFF CACHE BOOL "" FORCE)
FetchContent_Declare(vst3sdk
    GIT_REPOSITORY https://github.com/steinbergmedia/vst3sdk.git
    GIT_TAG v3.8.1_build_84
    GIT_SHALLOW TRUE
    GIT_SUBMODULES base pluginterfaces public.sdk cmake)
FetchContent_MakeAvailable(vst3sdk)

set(SDK ${vst3sdk_SOURCE_DIR})
set(sources src/vsthost.cpp
    ${SDK}/public.sdk/source/vst/hosting/plugprovider.cpp
    ${SDK}/public.sdk/source/common/memorystream.cpp)
if(WIN32)
    list(APPEND sources ${SDK}/public.sdk/source/vst/hosting/module_win32.cpp)
elseif(APPLE)
    list(APPEND sources ${SDK}/public.sdk/source/vst/hosting/module_mac.mm src/vsthost_mac.mm)
    set_source_files_properties(src/vsthost_mac.mm PROPERTIES COMPILE_FLAGS "-fobjc-arc")
    set_source_files_properties(${SDK}/public.sdk/source/vst/hosting/module_mac.mm PROPERTIES COMPILE_FLAGS "-fobjc-arc")
else()
    list(APPEND sources ${SDK}/public.sdk/source/vst/hosting/module_linux.cpp)
endif()
add_executable(SprigCastVst ${sources})
target_link_libraries(SprigCastVst PRIVATE sdk_hosting)
if(WIN32)
    target_link_libraries(SprigCastVst PRIVATE user32)
    set_target_properties(SprigCastVst PROPERTIES WIN32_EXECUTABLE TRUE)  # no console window of its own
    target_compile_definitions(SprigCastVst PRIVATE UNICODE _UNICODE NOMINMAX)
    target_link_options(SprigCastVst PRIVATE /ENTRY:wmainCRTStartup)
elseif(APPLE)
    target_link_libraries(SprigCastVst PRIVATE "-framework CoreFoundation" "-framework Foundation" "-framework Cocoa")
else()
    # The plugin's window is an X11 one (on X11, or XWayland on a Wayland desktop). Only Xlib's headers here:
    # libX11 itself is loaded when a window is first opened (vsthost.cpp X11Calls).
    find_package(X11 REQUIRED)
    target_include_directories(SprigCastVst PRIVATE ${X11_INCLUDE_DIR})
    target_link_libraries(SprigCastVst PRIVATE rt pthread ${CMAKE_DL_LIBS} stdc++fs)
endif()

# The kit's MIT license goes wherever the program goes (packaging copies both).
add_custom_command(TARGET SprigCastVst POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E copy_if_different ${SDK}/LICENSE.txt $<TARGET_FILE_DIR:SprigCastVst>/VST3-SDK-LICENSE.txt)
