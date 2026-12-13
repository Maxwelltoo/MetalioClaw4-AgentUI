#include "board_check.h"
#include "media_check.h"
#include "power_check.h"
#include "board.h"
#include "dual_network_board.h"
#include "nt26_board.h"
#include "esp_attr.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_system.h"
#include "esp_wifi.h"
#include "esp_event.h"
#include "esp_netif.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lwip/sockets.h"
#include <atomic>
#include <cstring>
#include <string_view>

namespace diagnostics {
bool CheckStorage();
namespace {
constexpr char tag[] = "BoardCheck";
constexpr unsigned magic = 0x53714a00;
RTC_NOINIT_ATTR unsigned next_boot;
int cellular;
std::atomic_flag busy = ATOMIC_FLAG_INIT;
void Wait(int ms) { vTaskDelay(pdMS_TO_TICKS(ms)); }
void Memory() {
    constexpr auto ram = MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT;
    constexpr auto dma = ram | MALLOC_CAP_DMA;
    ESP_LOGI(tag,"memory internal=%u largest=%u low=%u dma_block=%u psram=%u psram_low=%u stack=%u",
        unsigned(heap_caps_get_free_size(ram)), unsigned(heap_caps_get_largest_free_block(ram)),
        unsigned(heap_caps_get_minimum_free_size(ram)),unsigned(heap_caps_get_largest_free_block(dma)),
        unsigned(heap_caps_get_free_size(MALLOC_CAP_SPIRAM)), unsigned(heap_caps_get_minimum_free_size(MALLOC_CAP_SPIRAM)),
        unsigned(uxTaskGetStackHighWaterMark(nullptr)));
}
// Confirm routability with a bounded TCP handshake only. No payload or identifiers.
bool Online(const char* ip) {
    int fd=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);
    if(fd<0) return false;
    sockaddr_in addr{};
    addr.sin_family=AF_INET;
    addr.sin_port=htons(443);
    addr.sin_addr.s_addr=inet_addr(ip);
    timeval timeout{3,0};
    setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&timeout,sizeof(timeout));
    bool ok=connect(fd,reinterpret_cast<sockaddr*>(&addr),sizeof(addr))==0;
    close(fd);
    return ok;
}
void CellTask(void*) {
    auto& board=Board::GetInstance();
    ESP_LOGI(tag,"cell start=%d",cellular);
    board.StartNetwork();
    auto* dual=dynamic_cast<DualNetworkBoard*>(&board);
    auto* modem=dual ? dynamic_cast<Nt26Board*>(&dual->GetCurrentBoard()) : nullptr;
    bool ok=false;
    for(int i=0;i<12 && !ok;++i) {
        Wait(1000);
        if (board.IsNetworkConnected()) ok=Online(i%2 ? "1.1.1.1" : "223.5.5.5");
    }
    if(modem && !ok) {
        std::string response;
        int slot=-1, signal=-1, mode=-1;
        auto query=[&](const char* command,const char* prefix,int& out) {
            response.clear();
            if(modem->SendAtCommand(command,response,2000,true)!=ESP_OK) return;
            auto pos=response.find(prefix);
            if(pos!=std::string::npos) sscanf(response.c_str()+pos+strlen(prefix),"%d",&out);
        };
        query("AT+ECSIMCFG?","\"SimSlot\",",slot);
        query("AT+CSQ","+CSQ:",signal);
        query("AT+CFUN?","+CFUN:",mode);
        int reg=modem->GetRegistrationState().stat;
        ESP_LOGI(tag,"radio slot=%d signal=%d mode=%d registration=%d",slot,signal,mode,reg);
    }
    wifi_ap_record_t ap{};
    bool isolated=esp_wifi_sta_get_ap_info(&ap)!=ESP_OK;
    Memory();
    ESP_LOGI(tag,"cell round=%d link=%d wifi_off=%d tcp=%d",cellular,board.IsNetworkConnected(),isolated,ok);
    Wait(1000);
    if(cellular==1 && ok && isolated) next_boot=magic+2;
    esp_restart();
}
std::atomic<int> wifi_phase{0};
void TrackWifi(void*,esp_event_base_t base,int32_t event,void*) {
    if(base==WIFI_EVENT && event==WIFI_EVENT_STA_DISCONNECTED) wifi_phase=1;
    if(base==IP_EVENT && event==IP_EVENT_STA_GOT_IP && wifi_phase==1) wifi_phase=2;
}
bool Wifi() {
    wifi_phase=0;
    if(esp_event_handler_register(WIFI_EVENT,WIFI_EVENT_STA_DISCONNECTED,TrackWifi,nullptr)!=ESP_OK) return false;
    const bool registered=esp_event_handler_register(IP_EVENT,IP_EVENT_STA_GOT_IP,TrackWifi,nullptr)==ESP_OK;
    const int result=registered ? esp_wifi_disconnect() : ESP_FAIL;
    if(result==ESP_OK) {
        for(int i=0;i<450 && wifi_phase!=2;i++) Wait(100);
    }
    esp_event_handler_unregister(WIFI_EVENT,WIFI_EVENT_STA_DISCONNECTED,TrackWifi);
    if(registered) esp_event_handler_unregister(IP_EVENT,IP_EVENT_STA_GOT_IP,TrackWifi);
    ESP_LOGI(tag,"wifi disconnect=%d phase=%d",result,wifi_phase.load());
    return result==ESP_OK && wifi_phase==2;
}
struct Test { const char* name; bool (*call)(); };
bool Cell() { next_boot=magic+1; esp_restart(); }
bool Battery() { Wait(15000); return CheckBattery(); }
bool Report() { ReportBattery(); return true; }
Test tests[]={{"storage",CheckStorage},{"camera",CheckCamera},{"audio",CheckAudio},{"sleep",CheckSleep},
              {"idle",CheckBattery},{"battery",Battery},{"report",Report},{"wifi",Wifi},{"cell",Cell}};
void Run(void* arg) {
    const auto& test=*static_cast<Test*>(arg);
    ESP_LOGI(tag,"begin %s",test.name);
    Memory();
    bool ok=test.call();
    Memory();
    ESP_LOGI(tag,"end %s ok=%d",test.name,ok);
    busy.clear();
    vTaskDelete(nullptr);
}
}
int ConsumeCellularBoot() {
    if(esp_reset_reason()==ESP_RST_SW && (next_boot==magic+1 || next_boot==magic+2)) cellular=next_boot-magic;
    next_boot=0;
    return cellular!=0;
}
bool StartCellularBoot() {
    if(!cellular) return false;
    if(xTaskCreate(CellTask,"cell_check",12288,nullptr,4,nullptr)!=pdPASS) esp_restart();
    return true;
}
void AcceptCommand(const uint8_t* line,size_t size) {
    std::string_view command(reinterpret_cast<const char*>(line),size);
    if(command.substr(0,6)!="CHECK ") return;
    for(auto& test:tests) if(command.substr(6)==test.name) {
        if(busy.test_and_set()) { ESP_LOGI(tag,"busy"); return; }
        if(xTaskCreate(Run,"board_check",12288,&test,4,nullptr)!=pdPASS) {
            busy.clear();
            ESP_LOGI(tag,"worker allocation failed");
        }
        return;
    }
}
}
