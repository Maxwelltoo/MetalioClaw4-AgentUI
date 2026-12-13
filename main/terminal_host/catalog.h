#pragma once
#include <stddef.h>

namespace agent_ui::catalog {
constexpr int kSlots = 8;
constexpr size_t kLimit = 12288 + 104;
struct Entry {
    char id[48];
    char name[40];
    char version[16];
    char script[12289];
};
// Developer worker writes one NVS blob per stable ID. UI only copies RAM.
void Load();
const char* Install(const void* data, size_t length);
bool Copy(int slot, Entry& out);
unsigned Revision();
}  // namespace agent_ui::catalog
