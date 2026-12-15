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
    char script[12289];
    uint8_t assets[APP_ASSET_LIMIT];
    size_t assets_size;
};
// Developer worker writes one NVS blob per stable ID. UI only copies RAM.
void Load();
const char* Install(const void* data, size_t length);
bool Copy(int slot, Entry& out);
unsigned Revision();
}  // namespace agent_ui::catalog
