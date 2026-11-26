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

# Parity harness target. The game executable lands here in a later step.
add_executable(rng_parity src/rng_parity.cpp)
target_link_libraries(rng_parity PRIVATE tsi_rng)
