// Native-only. Run with bash terminal/tests/catalog.sh.
#include <cassert>
#include <fstream>
#include <cstring>
#include <ctime>
#include <map>
#include <string>
#include <vector>
#include <mutex>
using Blob=std::vector<unsigned char>;
static std::map<std::string,Blob> blobs;
static std::string fail;
using esp_err_t=int;
using nvs_handle_t=int;
using SemaphoreHandle_t=std::mutex*;
constexpr int ESP_OK=0,NVS_READONLY=0,NVS_READWRITE=1,portMAX_DELAY=0,MALLOC_CAP_SPIRAM=1,MALLOC_CAP_8BIT=2;
static void* heap_caps_calloc(size_t n,size_t sz,int) { return calloc(n,sz); }
static SemaphoreHandle_t xSemaphoreCreateMutex() { static std::mutex m; return &m; }
static void xSemaphoreTake(SemaphoreHandle_t m,int) { m->lock(); }
static void xSemaphoreGive(SemaphoreHandle_t m) { m->unlock(); }
static int nvs_open(const char*,int,int* h) { *h=1;return 0; }
static void nvs_close(int) {}
static int nvs_commit(int) { return 0; }
static int nvs_get_blob(int,const char* k,void* p,size_t* n) {
    if (!blobs.count(k)) return 1;
    const auto& b=blobs.at(k);
    if (p && *n<b.size()) return 1;
    if (p) memcpy(p,b.data(),b.size());
    *n=b.size();return 0;
}
static int nvs_set_blob(int,const char* k,const void* p,size_t n) {
    if (fail==k) return 1;
    auto b=static_cast<const unsigned char*>(p);
    blobs[k]=Blob(b,b+n);return 0;
}
static time_t now;
extern "C" time_t time(time_t* out) noexcept { if (out) *out=now;return now; }
#include "../../main/terminal_host/catalog.cc"
using namespace agent_ui::catalog;
static Blob package(const char* id,unsigned char color=0) {
    Blob b(104);
    strcpy(reinterpret_cast<char*>(b.data()),id);
    b[48]='A';b[88]='1';b.push_back('a');
    if (color) b.insert(b.end(),{0,'M','A','2',1,1,1,1,1,1,0,'a',color,0,0,255,0});
    return b;
}
static void install(const Blob& b,bool ok=true) { assert((Install(b.data(),b.size())==nullptr)==ok); }
static void restart() {
    for (auto& e:entries) { free(e);e=nullptr; }
    Load();
}
int main(int argc,char** argv) {
    assert(argc==2);
    auto old=package("io.metalio.old");
    blobs["app0"]=old;
    now=1797350400;
    restart();
    Entry e{},active{};
    assert(Copy(0,e) && e.package_bytes==old.size() && !e.installed_at);
    install(package("io.metalio.old",1));
    assert(Copy(0,e) && !e.installed_at && !blobs.count("first0"));
    auto app=package("io.metalio.app",7);
    fail="first1";install(app,false);assert(!Copy(1,e) && !blobs.count("app1"));
    fail="app1";install(app,false);restart();assert(!Copy(1,e));
    fail.clear();now+=800;
    auto first=now;
    install(app);
    assert(blobs["app1"]==app && Copy(1,active) && active.package_bytes==app.size() && active.installed_at==first);
    app_icon_t icon{};
    assert(app_assets_find(active.assets,active.assets_size,"a",&icon));
    now+=86400;
    auto updated=package("io.metalio.app",9);updated[88]='2';updated[104]='b';
    fail="app1";install(updated,false);assert(Copy(1,e) && e.version[0]=='1');fail.clear();
    for (int i=0;i<64;i++) install(updated);
    restart();
    unsigned char pixel[4]{};
    assert(app_icon_runs(&icon,pixel) && pixel[0]==7 && active.script[0]=='a');
    assert(Copy(1,e) && e.version[0]=='2' && e.script[0]=='b' && e.installed_at==first);
    assert(app_assets_find(e.assets,e.assets_size,"a",&icon) && icon.palette[0]==9);
    assert(Copy(0,e) && !e.installed_at);
    now=1;install(package("io.metalio.unsynced"));now=first;restart();
    install(package("io.metalio.unsynced",5));restart();assert(Copy(2,e) && !e.installed_at);
    blobs["first1"][0]='x';restart();assert(Copy(1,e) && !e.installed_at);
    blobs["first1"].resize(3);restart();assert(Copy(1,e) && !e.installed_at);
    std::ifstream input(argv[1],std::ios::binary);
    Blob v2(std::istreambuf_iterator<char>(input),{});
    assert(v2.size()>127);
    auto bad=v2;bad[109]=39;install(bad,false);
    bad=v2;bad[117]='9';install(bad,false);
    install(v2);
    restart();
    assert(Copy(3,e) && e.v2 && e.action_count==1 && !strcmp(e.actions[0],"action.smart-home"));
    assert(!strcmp(e.script,"return 42") && !strcmp(e.id,"io.metalio.smart-home"));
    install(package("io.metalio.smart-home"));
    assert(Copy(3,e) && !e.v2 && !e.action_count);
    auto full=package("io.metalio.smart-home",9);
    full.insert(full.begin()+104,kLimit-full.size(),'x');
    install(full); restart();
    assert(Copy(3,e) && e.package_bytes==32768 && e.assets_size && e.script[0]=='x');
    assert(app_assets_find(e.assets,e.assets_size,"a",&icon) && icon.palette[0]==9);
    full.push_back('x'); install(full,false);
    puts("catalog OK: legacy, metadata, failed writes, unsynced clock, cold reload, 64 live updates");
}
