#include "pairing.h"
#include "daemon_link.h"
#ifdef METALIO_BOARD_CHECKS
#include "diagnostics/board_check.h"
#endif

#include <atomic>
#include <cstdio>
#include <cstring>
#include <unistd.h>

#include "driver/usb_serial_jtag.h"
#include "esp_event.h"
#include "esp_log.h"
#include "nvs.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/idf_additions.h"
#include "esp_heap_caps.h"
#include "ssid_manager.h"
#include "wifi_connection_ownership.h"
#include "wifi_station.h"

namespace agent_ui::terminal {
namespace {
constexpr char kTag[] = "PairingWifi";
constexpr char kPair[] = "M2PAIR1:";
constexpr size_t kPrefixSize = sizeof(kPair) - 1;
constexpr size_t kKeySize = 32;
constexpr size_t kLineSize = kPrefixSize + 2 * kKeySize;
portMUX_TYPE key_lock = portMUX_INITIALIZER_UNLOCKED;
uint8_t session_key[kKeySize]{};
bool paired = false;
std::atomic<uint32_t> station_ip{0};
std::atomic<bool> started{false};

void Clear(void* p, size_t len) {
    volatile uint8_t* bytes = static_cast<volatile uint8_t*>(p);
    while (len--) *bytes++ = 0;
}

// The settings screen destroys and re-creates its netif. Never keep a pointer
// across callbacks or dereference it on the USB task during a handover.
void NetworkEvent(void*, esp_event_base_t base, int32_t id, void* data) {
    if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP && data) {
        const auto* event = static_cast<const ip_event_got_ip_t*>(data);
        if (event->esp_netif && event->esp_netif == esp_netif_get_handle_from_ifkey("WIFI_STA_DEF")) {
            station_ip.store(event->ip_info.ip.addr);
        }
    } else if ((base == IP_EVENT && id == IP_EVENT_STA_LOST_IP) ||
               (base == WIFI_EVENT && (id == WIFI_EVENT_STA_DISCONNECTED || id == WIFI_EVENT_STA_STOP))) {
        station_ip.store(0);
        InvalidateMediaSession();
    }
}

int Hex(uint8_t ch) {
    if (ch >= '0' && ch <= '9') return ch - '0';
    if (ch >= 'a' && ch <= 'f') return ch - 'a' + 10;
    if (ch >= 'A' && ch <= 'F') return ch - 'A' + 10;
    return -1;
}

// Only a physical USB command can persist or revoke the development key.
bool Remember(const uint8_t* key) {
    nvs_handle_t h;
    if (nvs_open("m2_debug",NVS_READWRITE,&h)!=ESP_OK) return false;
    auto rc=key ? nvs_set_blob(h,"key",key,kKeySize) : nvs_erase_key(h,"key");
    if (!key && rc==ESP_ERR_NVS_NOT_FOUND) rc=ESP_OK;
    if (rc==ESP_OK) rc=nvs_commit(h);
    nvs_close(h);
    return rc==ESP_OK;
}
bool Accept(const uint8_t* line, size_t size) {
    if (size==8 && !memcmp(line,"M2FORGET",8)) {
        if (!Remember(nullptr)) return false;
        portENTER_CRITICAL(&key_lock);
        paired=false;Clear(session_key,sizeof(session_key));
        portEXIT_CRITICAL(&key_lock);
        return true;
    }
    if (size == 5 && !std::memcmp(line, "M2IP?", 5)) return true;
    if (size == 8 && !memcmp(line, "MLRESET!", 8)) return ConfigureLink(nullptr);
    if (size == 80 && !memcmp(line, "MLLINK1:", 8)) {
        uint8_t config[36]{};
        bool valid = true, nonzero = false;
        for (size_t i = 0; i < sizeof(config); ++i) {
            int hi = Hex(line[8+2*i]), lo = Hex(line[9+2*i]);
            if (hi < 0 || lo < 0) { valid = false; break; }
            config[i] = hi * 16 + lo;
            if (i >= 4 && config[i]) nonzero = true;
        }
        bool ok = valid && nonzero && ConfigureLink(config);
        Clear(config, sizeof(config));
        return ok;
    }
    if (size!=kLineSize) return false;
    const bool persist=!memcmp(line,"M2SAVE1:",kPrefixSize);
    if (!persist && std::memcmp(line,kPair,kPrefixSize)) return false;
    uint8_t candidate[kKeySize]{};
    unsigned nonzero = 0;
    for (size_t i = 0; i < kKeySize; ++i) {
        const int hi = Hex(line[kPrefixSize + 2 * i]);
        const int lo = Hex(line[kPrefixSize + 2 * i + 1]);
        if (hi < 0 || lo < 0) {
            Clear(candidate, sizeof(candidate));
            return false;
        }
        candidate[i] = static_cast<uint8_t>((hi << 4) | lo);
        nonzero |= candidate[i];
    }
    if (nonzero && persist && !Remember(candidate)) nonzero=0;
    if (nonzero) {
        portENTER_CRITICAL(&key_lock);
        std::memcpy(session_key, candidate, kKeySize);
        paired = true;
        portEXIT_CRITICAL(&key_lock);
    }
    Clear(candidate, sizeof(candidate));
    return nonzero != 0;
}

void Reply() {
    esp_ip4_addr_t ip{};
    ip.addr = station_ip.load();
    char reply[32];
    const int n = std::snprintf(reply, sizeof(reply), "\nM2_IP=" IPSTR "\n", IP2STR(&ip));
    // One console write, serialized with the IDF VFS TX lock. Never echo RX.
    if (n > 0 && n < static_cast<int>(sizeof(reply))) (void)::write(STDOUT_FILENO, reply, n);
}

void PairTask(void*) {
    uint8_t chunk[64];
    uint8_t line[81];  // USB-only daemon pairing includes 4 address bytes.
    size_t used = 0;
    bool discard = false;
    TickType_t last_rx = 0;
    for (;;) {
        // The existing console is USB Serial/JTAG. Keep the default VFS and
        // its write lock. Do not install a second ISR, switch the VFS backend,
        // run a REPL, or use an echoing line editor. PairTask is the sole RX reader.
        const int n = usb_serial_jtag_is_driver_installed()
            ? usb_serial_jtag_read_bytes(chunk, sizeof(chunk), 0)
            : static_cast<int>(::read(STDIN_FILENO, chunk, sizeof(chunk)));
        const TickType_t now = xTaskGetTickCount();
        if ((used || discard) && now - last_rx >= pdMS_TO_TICKS(1500)) {
            Clear(line, sizeof(line));
            used = 0;
            discard = false;
        }
        if (n > 0) last_rx = now;
        for (int i = 0; i < n; ++i) {
            const uint8_t ch = chunk[i];
            chunk[i] = 0;
            if (ch == '\n') {
                if (used && line[used - 1] == '\r') --used;
#ifdef METALIO_BOARD_CHECKS
                if (!discard) diagnostics::AcceptCommand(line, used);
#endif
                const bool accepted = !discard && Accept(line, used);
                Clear(line, sizeof(line));
                used = 0;
                discard = false;
                if (accepted) Reply();
            } else if (used < sizeof(line)) {
                line[used++] = ch;
            } else {
                discard = true;
            }
        }
        vTaskDelay(pdMS_TO_TICKS(20));
    }
}
}  // namespace

bool CopySessionKey(uint8_t out[32]) {
    if (!out) return false;
    portENTER_CRITICAL(&key_lock);
    const bool valid = paired;
    std::memcpy(out, session_key, kKeySize);
    portEXIT_CRITICAL(&key_lock);
    return valid;
}

void StartPairingWifi() {
    if (started.exchange(true)) return;
    // Both upstream components otherwise print saved SSIDs on scan/overwrite.
    esp_log_level_set("WifiStation", ESP_LOG_NONE);
    esp_log_level_set("SsidManager", ESP_LOG_NONE);
    esp_log_level_set("wifi", ESP_LOG_NONE);
    if (esp_netif_init() != ESP_OK ||
        esp_event_handler_register(IP_EVENT, ESP_EVENT_ANY_ID, NetworkEvent, nullptr) != ESP_OK ||
        esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, NetworkEvent, nullptr) != ESP_OK) {
        ESP_LOGE(kTag, "M2 network initialization failed");
        return;
    }
    nvs_handle_t h;
    if (nvs_open("m2_debug",NVS_READONLY,&h)==ESP_OK) {
        size_t len=kKeySize;
        paired=nvs_get_blob(h,"key",session_key,&len)==ESP_OK && len==kKeySize;
        nvs_close(h);
    }
    StartLink(&station_ip);
#if CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG
    if (xTaskCreateWithCaps(PairTask, "pair_usb", 4096, nullptr, 3, nullptr,
                            MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) != pdPASS) {
        ESP_LOGE(kTag, "M2 USB task unavailable");
    }
#endif
    // Use the existing owner's synchronization and reconnect logic. No AP,
    // no provisioning server, no wait for DHCP, no password copied here.
    WifiConnectionOwnership::GetInstance().StartAutomatic([] {
        if (SsidManager::GetInstance().GetSsidList().empty()) {
            ESP_LOGI(kTag, "M2 Wi-Fi setup required in Settings");
            return;
        }
        if (!esp_netif_get_handle_from_ifkey("WIFI_STA_DEF")) WifiStation::GetInstance().Start();
    });
}
}  // namespace agent_ui::terminal
