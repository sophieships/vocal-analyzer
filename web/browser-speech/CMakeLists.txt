cmake_minimum_required(VERSION 3.20)
project(browser_speech C CXX)
set(CMAKE_CXX_STANDARD 17)
set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
set(WHISPER_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(WHISPER_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(WHISPER_BUILD_SERVER OFF CACHE BOOL "" FORCE)
set(GGML_OPENMP OFF CACHE BOOL "" FORCE)
set(GGML_NATIVE OFF CACHE BOOL "" FORCE)
set(GGML_METAL OFF CACHE BOOL "" FORCE)
add_subdirectory("${WHISPER_SOURCE}" whisper)
add_executable(browser-speech binding.cpp)
target_link_libraries(browser-speech PRIVATE whisper)
target_compile_options(browser-speech PRIVATE -fexceptions)
target_link_options(browser-speech PRIVATE
  --bind -fexceptions -sMODULARIZE=1 -sEXPORT_ES6=1
  -sENVIRONMENT=web,worker,node -sALLOW_MEMORY_GROWTH=1
  -sINITIAL_MEMORY=268435456 -sMAXIMUM_MEMORY=1073741824
  -sSTACK_SIZE=5242880 -sDISABLE_EXCEPTION_CATCHING=0
  -sFILESYSTEM=0 -sEXPORTED_RUNTIME_METHODS=HEAPU8)
set_target_properties(browser-speech PROPERTIES SUFFIX ".mjs")
