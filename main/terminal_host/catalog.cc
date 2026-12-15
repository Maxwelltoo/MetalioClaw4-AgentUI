#include "catalog.h"
#include "esp_heap_caps.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "nvs.h"
#include <atomic>
#include <cstdlib>
#include <cstring>
#include <cstdio>

namespace agent_ui::catalog {
namespace {
static_assert(offsetof(Entry, script)==104 && offsetof(Entry, assets_size)>=kLimit);
Entry* entries[kSlots]{};
std::atomic<unsigned> revision{0};
SemaphoreHandle_t mutex;
constexpr char area[] = "lua_catalog";
const char* keys[kSlots] = {"app0","app1","app2","app3","app4","app5","app6","app7"};
Entry* Allocate() {
    return static_cast<Entry*>(heap_caps_calloc(1,sizeof(Entry),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
}
bool Unpack(Entry& item, size_t bytes) {
    if (bytes <= 104 || bytes > kLimit || item.id[47] || item.name[39] || item.version[15] ||
        !item.id[0] || !item.name[0] || !item.version[0]) return false;
    const auto* body = reinterpret_cast<const uint8_t*>(&item) + 104;
    size_t n = bytes - 104;
    const auto* end = static_cast<const uint8_t*>(memchr(body, 0, n));
    size_t script = end ? size_t(end-body) : n;
    if (!script || script >= sizeof(item.script)) return false;
    item.assets_size = end ? n-script-1 : 0;
    if (end) {
        if (!app_assets_find(end+1,item.assets_size,nullptr,nullptr)) return false;
        memmove(item.assets,end+1,item.assets_size);
    }
    item.script[script] = 0;
    return !strncmp(item.id,"io.metalio.",11) && item.id[11] &&
           strspn(item.id+11,"abcdefghijklmnopqrstuvwxyz0123456789-") == strlen(item.id+11);
}
void Replace(int i, Entry* fresh) {
    xSemaphoreTake(mutex,portMAX_DELAY);
    auto* previous = entries[i];
    entries[i] = fresh;
    ++revision;
    xSemaphoreGive(mutex);
    if (previous) free(previous);
}
}  // namespace
void Load() {
    mutex = xSemaphoreCreateMutex();
    nvs_handle_t store;
    if (!mutex || nvs_open(area,NVS_READONLY,&store)!=ESP_OK) return;
    for (int i=0; i<kSlots; ++i) {
        size_t n=kLimit;
        if (nvs_get_blob(store,keys[i],nullptr,&n)!=ESP_OK || n>kLimit) continue;
        Entry* p=Allocate();
        if (p && nvs_get_blob(store,keys[i],p,&n)==ESP_OK && Unpack(*p,n)) Replace(i,p);
        else free(p);
    }
    nvs_close(store);
}
const char* Install(const void* data,size_t length) {
    if (!mutex || !data || length<=104 || length>kLimit) return "bad package";
    auto* p=Allocate();
    if (!p) return "no PSRAM";
    memcpy(p,data,length);
    if (!Unpack(*p,length)) { free(p); return "bad header"; }
    int index=-1;
    for (int i=0;i<kSlots;++i) {
        if (!entries[i] && index<0) index=i;
        if (entries[i] && !strcmp(entries[i]->id,p->id)) { index=i; break; }
    }
    if (index<0) { free(p); return "catalog full"; }
    nvs_handle_t store;
    auto rc=nvs_open(area,NVS_READWRITE,&store);
    if (rc==ESP_OK) {
        rc=nvs_set_blob(store,keys[index],data,length);
        if (rc==ESP_OK) rc=nvs_commit(store);
        nvs_close(store);
    }
    if (rc!=ESP_OK) { free(p); return "NVS write failed"; }
    Replace(index,p);
    return nullptr;
}
bool Copy(int slot,Entry& out) {
    if (!mutex || slot<0 || slot>=kSlots) return false;
    xSemaphoreTake(mutex,portMAX_DELAY);
    const bool exists=entries[slot]!=nullptr;
    if (exists) out=*entries[slot];
    xSemaphoreGive(mutex);
    return exists;
}
unsigned Revision() { return revision.load(); }
}  // namespace agent_ui::catalog
