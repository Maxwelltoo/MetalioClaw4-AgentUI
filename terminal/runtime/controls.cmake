# Embed the same trusted module that the simulator loads. Apps cannot load files.
set(controls_source "${CMAKE_CURRENT_LIST_DIR}/controls.lua")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${controls_source}")
file(READ "${controls_source}" controls_bytes HEX)
string(REGEX REPLACE "(..)" "0x\\1," controls_bytes "${controls_bytes}")
file(CONFIGURE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/controls_data.h"
     CONTENT "static const unsigned char controls_source[] = { @controls_bytes@ };\n" @ONLY)
target_include_directories(${controls_target} PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
