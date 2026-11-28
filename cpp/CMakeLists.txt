cmake_minimum_required(VERSION 3.20)
project(tonight_stay_inside LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release CACHE STRING "" FORCE)
endif()

add_library(tsi_rng src/rng.cpp)
target_include_directories(tsi_rng PUBLIC src)
target_compile_options(tsi_rng PRIVATE -Wall -Wextra -Wpedantic)

# Audio backend. miniaudio is a vendored, header-only dependency; see
# docs/spec/sound.md. Warnings are left alone in this translation unit because
# the header is third-party code.
add_library(tsi_sound src/sound.cpp)
target_include_directories(tsi_sound PUBLIC src vendor)
find_package(Threads REQUIRED)
target_link_libraries(tsi_sound PUBLIC Threads::Threads)

add_library(tsi_menu src/menu.cpp src/prompt.cpp)
target_include_directories(tsi_menu PUBLIC src)
target_compile_options(tsi_menu PRIVATE -Wall -Wextra -Wpedantic)
target_link_libraries(tsi_menu PRIVATE tsi_sound)

add_executable(tsi_game src/main.cpp)
target_compile_options(tsi_game PRIVATE -Wall -Wextra -Wpedantic)
target_link_libraries(tsi_game PRIVATE tsi_menu tsi_sound)

# Parity harness target.
add_executable(rng_parity src/rng_parity.cpp)
target_link_libraries(rng_parity PRIVATE tsi_rng)
