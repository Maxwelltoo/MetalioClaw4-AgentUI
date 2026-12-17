#pragma once
#include <stddef.h>
#include <stdint.h>
#include "../../terminal/runtime/app_assets.h"

namespace agent_ui::catalog {
constexpr int kSlots = 8;
constexpr size_t kLimit = 16376;
struct Entry {
    char id[48];
    char name[40];
    char version[16];
    char script[kLimit-104+1];
    uint8_t assets[APP_ASSET_LIMIT];
    size_t assets_size;
    size_t package_bytes;  // Original wire/NVS blob, including the 104-byte header.
    int64_t installed_at;  // First install in UTC seconds; zero for legacy/unsynced installs.
    uint8_t action_count = 0;
    char actions[8][39]{};
    bool v2 = false;
};
// Developer worker writes one NVS blob per stable ID. UI only copies RAM.
void Load();
const char* Install(const void* data, size_t length);
bool Copy(int slot, Entry& out);
unsigned Revision();
}  // namespace agent_ui::catalog
