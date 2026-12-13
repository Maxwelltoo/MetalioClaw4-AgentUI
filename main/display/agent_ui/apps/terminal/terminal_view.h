#pragma once
#include "lvgl.h"
namespace agent_ui {
lv_obj_t* CreateTerminalView();
#ifdef METALIO_OFFLINE_SMOKE
void StartTerminalSmokeTest();
#endif
}
