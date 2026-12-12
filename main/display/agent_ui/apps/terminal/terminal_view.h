#pragma once
#include "lvgl.h"
namespace agent_ui {
lv_obj_t* CreateTerminalView();
#ifdef METALIO_M1_OFFLINE
void StartTerminalSmokeTest();
#endif
}
