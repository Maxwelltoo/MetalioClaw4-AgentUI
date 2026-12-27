#include "dev_server.h"
#include "boards/common/IOExpander.hpp"
#include "photo_trace.h"
#include "board.h"
#include "standby_monitor.h"
#include "cx25601n.h"
#include "catalog.h"
#include "nas_snapshot.h"
#include "esp_timer.h"
#include "esp_system.h"
extern "C" int metalio_wireless_status();
extern "C" size_t metalio_nu_report(char*,size_t);
extern "C" size_t metalio_rx_report(char*,size_t,bool);
#include "terminal_host/view_api.h"
#include "pairing.h"
#include "ui_dispatcher.h"
#include "esp_heap_caps.h"
#include "esp_random.h"
#include "esp_log.h"
#include "nvs.h"
#include "psa/crypto.h"
#include "lwip/sockets.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include <atomic>
#include <cstring>
#include <cstdlib>
#include <cstdio>
#include <ctime>

namespace agent_ui {
namespace {
constexpr size_t limit = 12288, chunk = 16384;
// Incoming installs use one complete record. Only outgoing frames are chunked.
constexpr size_t requestMax = catalog::kLimit + 5 + 16;
constexpr size_t responseMax = 4 + chunk + 16;
constexpr size_t wireCapacity = requestMax > responseMax ? requestMax : responseMax;
constexpr int port = 8792;
std::atomic<bool> invalid{false};
SemaphoreHandle_t finished;
TerminalResult result{};
uint8_t *plain, *wire;
uint32_t boot_id;
char op[12];
int x,y;
size_t length;
void Done() { xSemaphoreGive(finished); }
void Dispatch() {
    if (plain[0] == 7) {
        result.ok = terminal::nas.Accept(plain + 5, length, esp_timer_get_time());
        strcpy(result.detail, result.ok ? "updated" : "bad sample");
        return Done();
    }
    RunTerminalCommand(op, reinterpret_cast<char*>(plain+5), length, x, y, &result, Done);
}

bool Save(const void* data,size_t n) {
    nvs_handle_t store;
    if (nvs_open("m2_app",NVS_READWRITE,&store)!=ESP_OK) return false;
    esp_err_t err=n ? nvs_set_blob(store,"active",data,n) : nvs_erase_key(store,"active");
    if (!n && err==ESP_ERR_NVS_NOT_FOUND) err=ESP_OK;
    if (err==ESP_OK) err=nvs_commit(store);
    nvs_close(store);
    return err==ESP_OK;
}
void Invalidate() { if (invalid.exchange(false) && !Save(nullptr,0)) invalid=true; }
bool Transfer(int fd, void *buf, size_t len, bool sending) {
    auto *p=static_cast<uint8_t*>(buf);
    while (len) {
        int n=sending ? send(fd,p,len,0) : recv(fd,p,len,0);
        if (n<=0) return false;
        p+=n; len-=n;
    }
    return true;
}
// Each connection gets one device-generated challenge. Counter 0 is for the
// request; 1..N are ordered response records. Record type is authenticated.
struct Session {
    mbedtls_svc_key_id_t key{};
    uint8_t nonce[12]{};
    ~Session() { psa_destroy_key(key); }
    bool Open(int fd) {
        uint8_t secret[32];
        if (!terminal::CopySessionKey(secret)) return false;
        psa_key_attributes_t a=PSA_KEY_ATTRIBUTES_INIT;
        psa_set_key_type(&a,PSA_KEY_TYPE_AES);
        psa_set_key_bits(&a,256);
        psa_set_key_usage_flags(&a,PSA_KEY_USAGE_ENCRYPT|PSA_KEY_USAGE_DECRYPT);
        psa_set_key_algorithm(&a,PSA_ALG_GCM);
        auto rc=psa_import_key(&a,secret,sizeof(secret),&key);
        psa_reset_key_attributes(&a);
        for (volatile uint8_t* p=secret;p<secret+sizeof(secret);++p) *p=0;
        esp_fill_random(nonce,11);
        return rc==PSA_SUCCESS && Transfer(fd,nonce,11,true);
    }
    bool Send(int fd, const void *data,size_t n) {
        if (n>chunk || ++nonce[11]==0) return false;
        size_t used=0;
        if (psa_aead_encrypt(key,PSA_ALG_GCM,nonce,12,nullptr,0,static_cast<const uint8_t*>(data),n,wire+4,chunk+16,&used)!=PSA_SUCCESS) return false;
        uint32_t size=htonl(used); memcpy(wire,&size,4);
        return Transfer(fd,wire,used+4,true);
    }
};
// Owned entirely by Server. No free-form logs, payloads, addresses or credentials.
char (*history)[192];
unsigned events=0;
char boot_event[48]{};
void Snapshot(char* buf, bool periodic=false) {
        auto ticket = periodic ? standby_log::Poll() : standby_log::Ticket{};
        BatterySnapshot b{};
        bool fresh=Board::GetInstance().GetBatterySnapshot(b) && b.has_data && b.fresh;
        uint8_t reg=0;
        bool enabled=false;
        uint32_t input=0,charge=0,target=0;
        int status=cx25601n_read_reg(0x1e,&reg)==ESP_OK ? reg : -1;
        standby_log::Sample(ticket, b, fresh, status);
        int en=cx25601n_is_charge_enabled(&enabled)==ESP_OK ? int(enabled) : -1;
        int iin=cx25601n_get_iindpm_ma(&input)==ESP_OK ? int(input) : -1;
        int ichg=cx25601n_get_ichg_ma(&charge)==ESP_OK ? int(charge) : -1;
        int vreg=cx25601n_get_vreg_mv(&target)==ESP_OK ? int(target) : -1;
        snprintf(buf,144,"%u %u %d %d %d %d %d %d %d %d %d %d %d %d",
            (unsigned)b.generation,(unsigned)b.age_ms,fresh?b.level:-1,
            fresh && b.voltage_valid?b.voltage_mv:-1,
            fresh && b.current_valid && b.current_sample_fresh?int(b.current_ma):65536,
            fresh?int(b.charging):-1,fresh?int(b.discharging):-1,
            fresh && b.external_power_valid?int(b.external_power):-1,status,en,iin,ichg,vreg,metalio_wireless_status());
}
void Event(const char* name,int rc,bool sample=false) {
    auto* buf=history[events%64];
    int len=snprintf(buf,48,"%u %u %s %d ",events+1,unsigned(esp_timer_get_time()/1000),name,rc);
    if (sample) Snapshot(buf+len, true);
    ++events;
}
void Serve(int fd) {
    Session s;
    uint32_t size;
    if (!s.Open(fd) || !Transfer(fd,&size,4,false)) return;
    size=ntohl(size);
    if (size<21 || size>requestMax || !Transfer(fd,wire,size,false)) return;
    size_t n=0;
    if (psa_aead_decrypt(s.key,PSA_ALG_GCM,s.nonce,12,nullptr,0,wire,size,plain,catalog::kLimit+5,&n)!=PSA_SUCCESS || n<5) return;
    constexpr const char* names[]={"status","open","close","deploy","click","snapshot","reset","nas","install","drawer","power","logs","receiver","clock","peripherals","standby"};
    if (plain[0]>=sizeof(names)/sizeof(names[0])) return;
    if (plain[0]==15) {
        if (n!=5 || plain[1] || plain[2] || plain[3] || plain[4]) return;
        // Use unused install scratch, never the task stack or the output frame.
        static_assert(chunk + sizeof(standby_log::Log) <= catalog::kLimit);
        auto* copy = new (plain + chunk) standby_log::Log{};
        auto* out = reinterpret_cast<char*>(plain);
        const int head = snprintf(out, chunk, "1 0 %u 0 0 0 0 ", unsigned(boot_id));
        if (head <= 0 || size_t(head) >= chunk) return;
        const auto bytes = standby_log::Report(out+head, chunk-head, *copy);
        if (bytes) s.Send(fd, out, head+bytes);
        return;
    }
    if (plain[0]==14) {
        if (n!=5 || plain[1] || plain[2] || plain[3] || plain[4]) return;
        IOExpander::OutputSnapshot sample{};
        IOExpander::getInstance().sampleOutputs(sample);
        char* out = reinterpret_cast<char*>(plain);
        int used = snprintf(out, chunk, "1 0 %u 0 0 0 0 1 %lld", unsigned(boot_id),
                            static_cast<long long>(sample.uptime_ms));
        if (used <= 0 || used >= int(chunk)) return;
        for (const auto& line : sample.lines) {
            const int len = snprintf(out+used, chunk-used, " %d %d %d %lld %u %u",
                                     int(line.target), int(line.written), int(line.readback),
                                     static_cast<long long>(line.active_ms),
                                     unsigned(line.transitions), unsigned(line.failures));
            if (len <= 0 || len >= int(chunk)-used) return;
            used += len;
        }
        s.Send(fd, out, used);
        return;
    }
    if (plain[0]==13) {
        if (n!=5 || plain[1] || plain[2] || plain[3] || plain[4]) return;
        const time_t now=time(nullptr);
        tm local{};
        char stamp[32]="unsynced",buf[128];
        if (localtime_r(&now,&local) && local.tm_year>=125)
            strftime(stamp,sizeof(stamp),"%Y-%m-%dT%H:%M:%S",&local);
        int len=snprintf(buf,sizeof(buf),"1 0 %u 0 0 0 0 %lld %s %lld",(unsigned)boot_id,
                         (long long)now,stamp,(long long)(esp_timer_get_time()/1000000));
        if (len>0 && len<int(sizeof(buf))) s.Send(fd,buf,len);
        return;
    }
    if (plain[0]==12) {
        if (n!=5 || plain[1] || plain[2]>2 || plain[3] || plain[4]) return;
        const unsigned mode=plain[2];
        char* out=reinterpret_cast<char*>(plain);
        size_t head=snprintf(out,64,"1 0 %u 0 0 0 0 ",(unsigned)boot_id);
        size_t bytes=mode==2 ? metalio_nu_report(out+head,catalog::kLimit-head) :
            metalio_rx_report(out+head,catalog::kLimit-head,mode==1);
        if (bytes) s.Send(fd,plain,head+bytes);
        return;
    }
    if (plain[0]==10) {
        if (n!=5 || plain[1] || plain[2] || plain[3] || plain[4]) return;
        char buf[256];
        int count=snprintf(buf,sizeof(buf),"1 0 %u 0 0 0 0 ",(unsigned)boot_id);
        Snapshot(buf+count);
        s.Send(fd,buf,strlen(buf));
        return;
    }
    if (plain[0]==11) {
        if (n!=5 || plain[1] || plain[2] || plain[3] || plain[4]) return;
        size_t used=snprintf(reinterpret_cast<char*>(plain),256,"1 0 %u 0 0 0 0 ",(unsigned)boot_id);
        // Preserve reset cause even after periodic power samples evict boot.
        if (events > 64)
            used += snprintf(reinterpret_cast<char*>(plain) + used, 50, "%s\n", boot_event);
        for (unsigned i=events>64?events-63:0;i<events;i++) {
            size_t len=strlen(history[i%64]);
            if (used+len+1>chunk) break;
            memcpy(plain+used,history[i%64],len);used+=len;plain[used++]='\n';
        }
        // The logs response must fit one outgoing record, not the larger install buffer.
        used += photo_trace::Append(reinterpret_cast<char*>(plain) + used, chunk - used);
        s.Send(fd,plain,used);
        return;
    }
    strcpy(op,names[plain[0]]); x=plain[1]*256+plain[2]; y=plain[3]*256+plain[4]; length=n-5;
    if (plain[0]==8) {
        if (x || y) return;
    } else if (length>limit) return;
    else if (plain[0] == 7) {
        if (length != 21 || x || y) return;
    } else if ((plain[0]==3) != (length>0) || memchr(plain+5,0,length)) return;
    Invalidate();
    result={};
    if (plain[0]==8) {
        const char* err=catalog::Install(plain+5,length);
        result.ok=!err;
        strcpy(result.detail,err ? err : "installed");
    } else {
        if (!UiDispatcher::Post(Dispatch)) return;
        // Never reuse buffers until the LVGL owner has finished with them.
        xSemaphoreTake(finished,portMAX_DELAY);
    }
    if (result.ok && (plain[0]==3 || plain[0]==6)) {
        if (invalid.load() || !Save(plain+5,length)) {
            result.ok=false; strcpy(result.detail,"not persisted");
        }
    }
    Event(op,result.ok);
    Invalidate();
    char meta[256];
    snprintf(meta,sizeof(meta),"%d %u %u %u %u %u %u %s",result.ok, (unsigned)result.size,(unsigned)boot_id,
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM),result.detail);
    if (s.Send(fd,meta,strlen(meta))) {
        for(size_t off=0;off<result.size;off+=chunk) {
            if (!s.Send(fd,result.rgb+off,result.size-off>chunk ? chunk : result.size-off)) break;
        }
    }
    free(result.rgb); result.rgb=nullptr;
}
void Server(void*) {
    plain=static_cast<uint8_t*>(heap_caps_malloc(catalog::kLimit+5,MALLOC_CAP_SPIRAM));
    wire=static_cast<uint8_t*>(heap_caps_malloc(wireCapacity,MALLOC_CAP_SPIRAM));
    finished=xSemaphoreCreateBinary();
    history=static_cast<char (*)[192]>(heap_caps_calloc(64,192,MALLOC_CAP_SPIRAM));
    boot_id=esp_random();
    if (!history || !plain || !wire || !finished || psa_crypto_init()!=PSA_SUCCESS) { ESP_LOGE("M2","init failed"); vTaskDelete(nullptr); return; }
    nvs_handle_t store;
    if (nvs_open("m2_app",NVS_READONLY,&store)==ESP_OK) {
        length=limit;
        bool loaded=nvs_get_blob(store,"active",plain,&length)==ESP_OK;
        nvs_close(store);
        if (loaded && UiDispatcher::Post([](){SetInitialScript(reinterpret_cast<char*>(plain),length); Done();})) xSemaphoreTake(finished,portMAX_DELAY);
    }
    catalog::Load();
    (void)photo_trace::Storage();  // Keep the one-time allocation out of capture measurements.
    Event("boot",esp_reset_reason());
    memcpy(boot_event,history[0],sizeof(boot_event));
    terminal::StartPairingWifi();
    sockaddr_in addr{};addr.sin_family=AF_INET;addr.sin_port=htons(port);addr.sin_addr.s_addr=htonl(INADDR_ANY);
    int sock=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);
    if (sock<0 || bind(sock,reinterpret_cast<sockaddr*>(&addr),sizeof(addr)) || listen(sock,2)) {
        ESP_LOGE("M2","listen failed");if(sock>=0)close(sock);vTaskDelete(nullptr);return;
    }
    ESP_LOGI("M2","M2_LISTEN");
    standby_log::Start();
    int64_t next=0;
    while(true) {
        if (esp_timer_get_time()>=next) {
            Event("power",0,true);
            next=esp_timer_get_time()+5000000;
        }
        Invalidate();
        fd_set fds; FD_ZERO(&fds);FD_SET(sock,&fds);timeval tv{1,0};
        if(select(sock+1,&fds,nullptr,nullptr,&tv)<=0) continue;
        int fd=accept(sock,nullptr,nullptr);if(fd<0) continue;
        timeval timeout{5,0};setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&timeout,sizeof(timeout));setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&timeout,sizeof(timeout));
        Serve(fd);close(fd);
    }
}
}
void InvalidateSavedScript() { invalid=true; }
void StartDeveloperServer() {
    if(xTaskCreate(Server,"dev_link",10240,nullptr,4,nullptr)!=pdPASS) ESP_LOGE("M2","no stack");
}
}
