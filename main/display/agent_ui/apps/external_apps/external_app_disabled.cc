// M2 already skips SD mounting and external ELF install. Keep shared services
// while avoiding the loader's 32 KiB executable arena on this build profile.
#include "external_app_runtime.h"
namespace agent_ui::external_apps {
Runtime& Runtime::Get() { static Runtime runtime; return runtime; }
bool Runtime::Launch(const AppInfo&, lv_obj_t*, lv_obj_t*, std::string* error) {
    if (error) *error = "Native apps unavailable in Lua developer build";
    return false;
}
void Runtime::SetPaused(bool) {}
void Runtime::Unload() {}
void Runtime::RegisterInstalledCapabilities(const std::vector<AppInfo>&) {}
}
