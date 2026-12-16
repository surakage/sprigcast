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
if(APPLE)
    # main_mac.mm (the Mac app class). Enabled here, before any target: enabled later, CMake leaves its rules out.
    enable_language(OBJCXX)
endif()

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
# Chromium's sandbox (user 2026-12-16 "turn it on"): Windows runs CEF's bootstrap.exe as SprigCastPages.exe, which
# starts the sandbox and loads SprigCastPages.dll; the Mac's helper apps start theirs; Linux uses chrome-sandbox or
# user namespaces where the system allows (main.cpp LinuxSandboxMissing). -DUSE_SANDBOX=OFF builds without.
set(USE_SANDBOX ON CACHE BOOL "Chromium's sandbox for web pages")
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
    if(USE_SANDBOX)
        add_library(${CEF_TARGET} SHARED ${SOURCES})
        SET_LIBRARY_TARGET_PROPERTIES(${CEF_TARGET})
        set_target_properties(${CEF_TARGET} PROPERTIES RUNTIME_OUTPUT_DIRECTORY_RELEASE ${CEF_TARGET_OUT_DIR})
        COPY_SINGLE_FILE(${CEF_TARGET} ${CEF_BINARY_DIR}/bootstrap.exe ${CEF_TARGET_OUT_DIR}/${CEF_TARGET}.exe)
    else()
        add_executable(${CEF_TARGET} WIN32 ${SOURCES})
        SET_EXECUTABLE_TARGET_PROPERTIES(${CEF_TARGET})
        set_target_properties(${CEF_TARGET} PROPERTIES RUNTIME_OUTPUT_DIRECTORY_RELEASE ${CEF_TARGET_OUT_DIR})
        ADD_WINDOWS_MANIFEST("${CMAKE_CURRENT_SOURCE_DIR}/win" "${CEF_TARGET}" "exe")
    endif()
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
elseif(OS_MAC)
    # An app bundle, as CEF needs on the Mac: SprigCastPages.app with the CEF framework and its helper apps
    # (pages, graphics, network...) in Contents/Frameworks. Background-only (LSUIElement): no Dock icon.
    set(CEF_APP "${CEF_TARGET_OUT_DIR}/${CEF_TARGET}.app")
    set(EXECUTABLE_NAME "${CEF_TARGET}")
    set(PRODUCT_NAME "${CEF_TARGET}")
    add_executable(${CEF_TARGET} MACOSX_BUNDLE ${SOURCES} src/main_mac.mm)
    SET_EXECUTABLE_TARGET_PROPERTIES(${CEF_TARGET})
    add_dependencies(${CEF_TARGET} libcef_dll_wrapper)
    target_link_libraries(${CEF_TARGET} libcef_dll_wrapper ${CEF_STANDARD_LIBS})
    set_target_properties(${CEF_TARGET} PROPERTIES MACOSX_BUNDLE_INFO_PLIST ${CMAKE_CURRENT_SOURCE_DIR}/mac/Info.plist.in
                          RUNTIME_OUTPUT_DIRECTORY ${CEF_TARGET_OUT_DIR})
    COPY_MAC_FRAMEWORK("${CEF_TARGET}" "${CEF_BINARY_DIR}" "${CEF_APP}")
    foreach(_suffix_list ${CEF_HELPER_APP_SUFFIXES})
        string(REPLACE ":" ";" _suffix_list ${_suffix_list})
        list(GET _suffix_list 0 _name_suffix)
        list(GET _suffix_list 1 _target_suffix)
        list(GET _suffix_list 2 _plist_suffix)
        set(_helper_target "SprigCastPages_Helper${_target_suffix}")
        set(_helper_output_name "SprigCastPages Helper${_name_suffix}")
        set(_helper_info_plist "${CMAKE_CURRENT_BINARY_DIR}/helper-Info${_target_suffix}.plist")
        file(READ "${CMAKE_CURRENT_SOURCE_DIR}/mac/helper-Info.plist.in" _plist_contents)
        string(REPLACE "\${EXECUTABLE_NAME}" "${_helper_output_name}" _plist_contents ${_plist_contents})
        string(REPLACE "\${PRODUCT_NAME}" "${_helper_output_name}" _plist_contents ${_plist_contents})
        string(REPLACE "\${BUNDLE_ID_SUFFIX}" "${_plist_suffix}" _plist_contents ${_plist_contents})
        file(WRITE ${_helper_info_plist} ${_plist_contents})
        add_executable(${_helper_target} MACOSX_BUNDLE src/helper_mac.cpp)
        SET_EXECUTABLE_TARGET_PROPERTIES(${_helper_target})
        add_dependencies(${_helper_target} libcef_dll_wrapper)
        target_link_libraries(${_helper_target} libcef_dll_wrapper ${CEF_STANDARD_LIBS})
        set_target_properties(${_helper_target} PROPERTIES MACOSX_BUNDLE_INFO_PLIST ${_helper_info_plist}
                              OUTPUT_NAME ${_helper_output_name} RUNTIME_OUTPUT_DIRECTORY ${CEF_TARGET_OUT_DIR})
        add_dependencies(${CEF_TARGET} "${_helper_target}")
        add_custom_command(TARGET ${CEF_TARGET} POST_BUILD
            COMMAND ${CMAKE_COMMAND} -E copy_directory "${CEF_TARGET_OUT_DIR}/${_helper_output_name}.app"
                    "${CEF_APP}/Contents/Frameworks/${_helper_output_name}.app"
            VERBATIM)
    endforeach()
else()
    message(FATAL_ERROR "SprigCastPages: Windows, Mac and Linux only")
endif()
