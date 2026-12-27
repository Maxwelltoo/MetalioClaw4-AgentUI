#include "daemon_link.h"
#include "clock_sync.h"
#include <cstdlib>
#include <ctime>
#include <sys/time.h>
#include "nas_snapshot.h"
#include "data_object.h"
#include "data_request.h"
#include "board.h"
#include "ui_dispatcher.h"
#include "agent_ui/apps/standby/standby_view.h"
#include "esp_timer.h"
#include "esp_random.h"
#include "esp_heap_caps.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/task.h"
#include "lwip/sockets.h"
#include <fcntl.h>
#include <cerrno>
#include "esp_log.h"
#include "nvs.h"
#include "psa/crypto.h"
#include <new>
#include <algorithm>
#include <vector>
#include <string>
#include "voice_audio.h"
#include "media_driver.h"
#include "media_protocol.h"
#include "photo_trace.h"
#include "playback_driver.h"
#include "health_wire.h"
#include "media_ui.h"
#include "agent_ui/apps/external_apps/external_magnetic_service.h"
#include "boards/metalio-claw-4/sc7a20_motion.h"
#include "metalio_app_api.h"

namespace agent_ui::terminal {
namespace {
constexpr size_t kConfig = 36;
constexpr int64_t kPoll = 15000000;
const std::atomic<uint32_t>* station;
TaskHandle_t worker;
std::atomic<bool> paired{false}, failed{false};
std::atomic<unsigned> last_reply{0};
std::atomic<unsigned> revision{0}, subscription{0};
// Publish the counters, generation and timestamp as one sample to the LVGL task.
portMUX_TYPE notice_lock = portMUX_INITIALIZER_UNLOCKED;
NoticeState notices{};
unsigned notice_generation = 0;
uint32_t notice_ip = 0;
int64_t notice_time = 0;
void PublishNotices(NoticeState sample, unsigned generation, uint32_t ip) {
    const auto now = esp_timer_get_time();
    portENTER_CRITICAL(&notice_lock);
    notices = sample;
    notice_generation = generation;
    notice_ip = ip;
    notice_time = now;
    portEXIT_CRITICAL(&notice_lock);
}
char action_app_id[48]{};
struct Job {
    std::atomic<int> refs{2};
    std::atomic<bool> ready{false}, cancelled{false};
    uint8_t op = 0, len = 0, message[128]{};
    int64_t deadline = 0;
    const char* error = "offline";
    terminal_snapshot_t result{};
    cJSON* parsed = nullptr;
    ~Job() { cJSON_Delete(parsed); }
    void Drop() { if (refs.fetch_sub(1) == 1) delete this; }
};
std::atomic<Job*> pending{nullptr};
void Clear(uint8_t* p, size_t size) {
    volatile uint8_t* b = p;
    while (size--) *b++ = 0;
}
struct Link {
    mbedtls_svc_key_id_t key{};
    ~Link() { if (configured) psa_destroy_key(key); }
    sockaddr_in host{};
    bool configured = false;
    void Load() {
        if (configured) psa_destroy_key(key);
        configured = false;
        nvs_handle_t nvs;
        if (nvs_open("metalio_link", NVS_READONLY, &nvs) != ESP_OK) return;
        uint8_t buf[kConfig]{};
        size_t n = sizeof(buf);
        auto rc = nvs_get_blob(nvs, "config", buf, &n);
        nvs_close(nvs);
        if (rc == ESP_OK && n == kConfig) {
            host.sin_family = AF_INET;
            host.sin_port = htons(18793);
            memcpy(&host.sin_addr, buf, 4);
            psa_key_attributes_t attrs = PSA_KEY_ATTRIBUTES_INIT;
            psa_set_key_type(&attrs, PSA_KEY_TYPE_AES);
            psa_set_key_bits(&attrs, 256);
            psa_set_key_usage_flags(&attrs, PSA_KEY_USAGE_ENCRYPT | PSA_KEY_USAGE_DECRYPT);
            psa_set_key_algorithm(&attrs, PSA_ALG_GCM);
            configured = psa_import_key(&attrs, buf+4, 32, &key) == PSA_SUCCESS;
            psa_reset_key_attributes(&attrs);
        }
        Clear(buf, sizeof(buf));
    }
};
struct VoiceJob;
std::atomic<const char*> media_stage{"startup"};
std::atomic<uint32_t> media_last_ok{0};
bool telemetry = true; // Only accessed by the LAN worker on its own heartbeats.
struct Connection;
bool VoiceExchange(Connection&,const Link&,VoiceJob&,const uint8_t*);
struct Connection {
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    int64_t sent_us = 0;
    ~Connection() { if (fd >= 0) close(fd); }
    // Bound media connect independently of the TCP SYN retransmission budget.
    bool ConnectMedia(const Link& link) {
        if (fd < 0 || fd >= LWIP_SELECT_MAXNFDS) return false;
        const int flags = fcntl(fd, F_GETFL, 0);
        if (flags < 0 || fcntl(fd, F_SETFL, flags | O_NONBLOCK) < 0) return false;
        if (connect(fd, reinterpret_cast<const sockaddr*>(&link.host), sizeof(link.host)) != 0) {
            if (errno != EINPROGRESS) return false;
            fd_set writable;
            FD_ZERO(&writable);
            FD_SET(fd, &writable);
            timeval limit{1, 500000};
            if (select(fd + 1, nullptr, &writable, nullptr, &limit) != 1) return false;
            int error = 0;
            socklen_t len = sizeof(error);
            if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &len) || error) return false;
        }
        return fcntl(fd, F_SETFL, flags) == 0;
    }
    bool Transfer(uint8_t* bytes, size_t n, bool sending = false) {
        while (n) {
            int count = sending ? send(fd, bytes, n, 0) : recv(fd, bytes, n, 0);
            if (count <= 0) return false;
            bytes += count;
            n -= count;
        }
        return true;
    }
    bool Exchange(const Link& link, uint8_t op, Job* job, uint8_t* data, VoiceJob* voice=nullptr) {
        if (fd < 0) return false;
        timeval timeout{1, 500000};
        if (op == clock_sync::kOp) timeout = {0, 500000};
        sockaddr_in local{};
        local.sin_family = AF_INET;
        local.sin_addr.s_addr = station->load();
        if (!local.sin_addr.s_addr || bind(fd, reinterpret_cast<sockaddr*>(&local), sizeof(local)) ||
            setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)) ||
            setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout)) ||
            (op == media::kPollOp ? !ConnectMedia(link) :
             connect(fd, reinterpret_cast<const sockaddr*>(&link.host), sizeof(link.host)) != 0)) return false;
        uint8_t aad[28], wire[172];
        if (!Transfer(aad, 16)) return false;
        esp_fill_random(wire, 12);
        memcpy(aad+16, wire, 12);
        uint8_t req[144] = {1, op, 255, 0, 2, 208, 2, 208}; // Claw 4, 720 x 720
        BatterySnapshot b{};
        if (Board::GetInstance().GetBatterySnapshot(b) && b.has_data && b.fresh) {
            req[2] = b.level;
            req[3] = b.charging;
        }
        if (job) {
            if (job->cancelled || esp_timer_get_time() >= job->deadline) return false;
            req[8] = job->len;
            memcpy(req+9, job->message, job->len);
        } else if ((op == 0 || op == 1) && telemetry) {
            const uint32_t last = media_last_ok.load();
            req[8] = HealthSample(req+9, last ? uint32_t(esp_timer_get_time()/1000000)-last : UINT32_MAX,
                                  media_stage.load(), b);
        }
        size_t n = 0;
        if (psa_aead_encrypt(link.key, PSA_ALG_GCM, wire, 12, aad, 16, req, sizeof(req), wire+12, 160, &n) != PSA_SUCCESS || n != 160) return false;
        if (op == clock_sync::kOp) sent_us = esp_timer_get_time();
        if (!Transfer(wire, sizeof(wire), true)) return false;
        if (voice) return VoiceExchange(*this,link,*voice,aad);
        // Only a metric request can start a bounded, cold Linux collector.
        const bool large = op == 5 || op == 6;
        if (op == 1 || large || op == 10) {
            timeout = {op == 10 ? 16 : 15, 0};
            if (setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout))) return false;
        }
        // Large replies belong to the LAN worker. Short exchanges also run on the media task.
        static EXT_RAM_BSS_ATTR uint8_t large_packet[3077+28];
        uint8_t short_packet[144+28];
        auto* packet = large ? large_packet : short_packet;
        size_t size = large ? 3077 : 144;
        if (!Transfer(packet, size+28)) return false;
        return psa_aead_decrypt(link.key, PSA_ALG_GCM, packet, 12, aad, sizeof(aad), packet+12, size+16, data, size, &n) == PSA_SUCCESS &&
               n == size && data[0] == 1 && data[1] == op && data[2] <= 4 && (large || data[3] <= 128);
    }
};
#include "voice_link.inc"
#include "media_link.inc"
NoticeState ParseNotices(const uint8_t* data) {
    const size_t bytes = data[3] * 256u + data[4];
    cJSON* root = terminal_parse_object(reinterpret_cast<const char*>(data + 5), bytes);
    if (!root) return {};
    NoticeState sample{};
    auto counter = [root](const char* key, unsigned& dest) {
        auto* item = cJSON_GetObjectItemCaseSensitive(root, key);
        if (!cJSON_IsNumber(item) || item->valueint < 0 || item->valueint > 999 ||
                item->valueint != item->valuedouble) return false;
        dest = static_cast<unsigned>(item->valueint);
        return true;
    };
    const auto* rev = cJSON_GetObjectItemCaseSensitive(root, "revision");
    if (counter("waiting", sample.waiting) && counter("running", sample.running) &&
        counter("unread", sample.unread) && cJSON_IsString(rev) && strlen(rev->valuestring) == 16 &&
        strspn(rev->valuestring, "0123456789abcdef") == 16) {
        sample.revision = strtoull(rev->valuestring, nullptr, 16);
        sample.available = true;
    }
    cJSON_Delete(root);
    return sample;
}
void Complete(Job& job, const uint8_t* data) {
    static constexpr const char* errors[] = {nullptr, "unavailable", "denied", "empty", "busy"};
    job.error = errors[data[2]];
    if (job.error) return;
    if (job.op >= 5) {
        const bool small = job.op == 10;
        const size_t bytes = small ? data[3] : data[3]*256 + data[4];
        if (bytes > (small ? 128u : 3072u)) { job.error = "invalid_reply"; return; }
        job.parsed = terminal_parse_object(reinterpret_cast<const char*>(data+(small ? 4 : 5)), bytes);
        job.result.object = job.parsed;
        if (!job.parsed) job.error = "invalid_reply";
    } else if (job.op == 2 && data[3] == 4) {
        uint32_t seconds;
        memcpy(&seconds, data+4, 4);
        job.result.fields[job.result.count++] = {"seconds", ntohl(seconds), TERMINAL_INTEGER};
    } else if (job.op == 4 && data[3] && !memchr(data+4, 0, data[3])) {
        memcpy(job.result.text, data+4, data[3]);
    } else if (job.op != 3 || data[3]) job.error = "invalid_reply";
}
// The network worker never touches LVGL. Existing localtime_r consumers receive
// Taiwan time; all deadlines, age checks and polling keep using esp_timer.
bool ApplyClock(const uint8_t (&reply)[144], int64_t elapsed) {
    int64_t utc_us = 0;
    if (!clock_sync::Decode(reply, sizeof(reply), elapsed, utc_us)) return false;
    static bool zone_set = false;
    if (!zone_set) {
        if (setenv("TZ", clock_sync::kTimezone, 1)) return false;
        tzset();
        zone_set = true;
    }
    timeval current{};
    if (!gettimeofday(&current, nullptr)) {
        const int64_t delta = utc_us - (int64_t(current.tv_sec)*1000000 + current.tv_usec);
        if (delta > -200000 && delta < 200000) return true;
    }
    timeval tv{};
    tv.tv_sec = utc_us / 1000000;
    tv.tv_usec = utc_us % 1000000;
    return settimeofday(&tv, nullptr) == 0;
}
void Run(void*) {
    Link link;
    unsigned loaded = ~0u, previous = 0;
    int64_t next = 0, notices_next = 0;
    clock_sync::Schedule sync;
    uint32_t last_ip = 0;
    int64_t outage = -1;
    bool lost_wifi = false;
    for (;;) {
        CheckMediaHealth();
        auto r = revision.load();
        if (loaded != r) {
            telemetry = true;
            link.Load(); loaded=r; next=0; notices_next=0; sync.Reset();
            last_reply=0; failed=false; paired=link.configured;
        }
        auto sub = subscription.load();
        if (sub != previous) { previous = sub; next = 0; }
        Job* job = pending.exchange(nullptr);
        auto now = esp_timer_get_time();
        const uint32_t ip = station->load();
        if (last_ip != ip) {
            telemetry = true;
            if (!ip) { lost_wifi = true; HealthEvent(kHealthWifiDown, 0); }
            else if (lost_wifi) { lost_wifi = false; HealthEvent(kHealthWifiUp, 0); }
        }
        if (last_ip != ip) { PublishNotices({}, r, ip); sync.Reset(); next = 0; notices_next = 0; last_ip = ip; last_reply=0; failed=false; }
        bool online = link.configured && ip && !StandbyView::IsScreenOff();
        if (online && (job || now >= next)) {
            uint8_t op = job ? job->op : (sub & 1);
            static EXT_RAM_BSS_ATTR uint8_t reply[3077];
            const bool valid = Connection().Exchange(link, op, job, reply) && revision.load() == r;
            if (valid) {
                last_reply=1u+unsigned(esp_timer_get_time()/1000000);
                failed=false; sync.connected=true;
            } else if (!job) failed=true;
            if (!job && valid && reply[2] == 2) telemetry = false;
            if (!valid && !job) {
                sync.Reset();
                if (outage < 0) { outage = now; HealthEvent(kHealthLanFailure, op); }
            } else if (valid && outage >= 0) {
                HealthEvent(kHealthLanRecovery, (now - outage) / 1000000);
                outage = -1;
            }
            if (job) {
                if (valid) Complete(*job, reply);
                // A tail receipt has four separators. Plain window polls must not
                // start an extra round trip every second. Refresh after deletion too.
                const auto* msg = job->message;
                if (op == 6 && !job->error && job->len >= 7 &&
                    (!memcmp(msg, "delete ", 7) || (!memcmp(msg, "window ", 7) &&
                     std::count(msg, msg + job->len, ' ') == 4))) notices_next = 0;
            } else {
                next = now + (valid && !reply[2] ? kPoll : 5000000);
                if (valid && op == 1 && !reply[2] && reply[3] == 21) {
                    auto at = esp_timer_get_time();
                    uint8_t sample[21];
                    memcpy(sample, reply+4, sizeof(sample));
                    UiDispatcher::Post([sample, at, sub, r] {
                        if (subscription.load() == sub && revision.load() == r) nas.Accept(sample, sizeof(sample), at);
                    });
                }
            }
        }
        if (job) { job->ready.store(true); job->Drop(); }
        if (online && !job && now >= notices_next) {
            notices_next = now + 15000000;
            Job notice{};
            notice.op = 6;
            notice.len = 7;
            notice.deadline = now + 17000000;
            memcpy(notice.message, "notices", 7);
            static EXT_RAM_BSS_ATTR uint8_t notice_reply[3077];
            if (Connection().Exchange(link, 6, &notice, notice_reply) &&
                revision.load() == r && !notice_reply[2]) {
                PublishNotices(ParseNotices(notice_reply), r, ip);
            } else {
                PublishNotices({}, r, ip);
            }
        }
        if (!online) { PublishNotices({}, r, ip); next = 0; notices_next = 0; sync.Reset(); }
        // Give application requests priority and finish their callbacks before
        // sending an optional clock probe. An older daemon replies DENIED.
        if (sync.Ready(esp_timer_get_time()) && !pending.load() && revision.load()==r &&
            station->load()==ip && !StandbyView::IsScreenOff()) {
            uint8_t clock_reply[144]{};
            Connection probe;
            const bool valid = probe.Exchange(link,clock_sync::kOp,nullptr,clock_reply) &&
                               revision.load()==r && station->load()==ip;
            const auto received = esp_timer_get_time();
            const bool synced = valid && ApplyClock(clock_reply,received-probe.sent_us);
            sync.Snooze(received,synced,valid && clock_reply[2]==2);
        }
        ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(1000));
    }
}
bool Subscribe(const char* name, bool enabled) {
    if (!worker || strcmp(name, "nas.status")) return false;
    unsigned value = subscription.load();
    if (bool(value & 1) != enabled) subscription.fetch_add(1);
    xTaskNotifyGive(worker);
    return true;
}
void* Begin(const char* name, const char* text, size_t len) {
    char payload[128];
    if (!worker || len > 128 || (len && !text)) return nullptr;
    int op = !strcmp(name, "rpc.system.uptime") ? 2 : !strcmp(name, "session.send") ? 3 : !strcmp(name, "session.recv") ? 4 : !strncmp(name, "action.", 7) ? 10 : 0;
    if (!strcmp(name, "agent.inbox") && len) op = 6;
    else if (!strncmp(name, "data.", 5)) {
        op = 5;
        len = terminal_data_request(payload, name+5, text, len);
        if (!len) return nullptr;
        text = payload;
    } else if (!op || (op == 3 || op == 10) != (len > 0)) return nullptr;
    if (op == 10) {
        // One application namespace per action. Never trust identity fields in Lua JSON.
        if (strncmp(action_app_id,"io.metalio.",11) || strcmp(action_app_id+11,name+7)) return nullptr;
        const size_t slug = strlen(name+7);
        if (!slug || slug>31 || len>96) return nullptr;
        payload[0] = static_cast<char>(slug);
        memcpy(payload+1,name+7,slug);
        memcpy(payload+1+slug,text,len);
        text = payload;
        len += 1+slug;
    }
    auto* job = new (std::nothrow) Job;
    if (!job) return nullptr;
    job->op = op;
    job->len = len;
    job->deadline = esp_timer_get_time() + (op >= 5 ? 17000000 : 4500000);
    if (len) memcpy(job->message, text, len);
    Job* empty = nullptr;
    if (!pending.compare_exchange_strong(empty, job)) { delete job; return nullptr; }
    xTaskNotifyGive(worker);
    return job;
}
bool Poll(void* handle, terminal_snapshot_t* out, const char** error) {
    auto& job = *static_cast<Job*>(handle);
    if (!job.ready.load()) return false;
    *error = job.error;
    *out = job.result;
    return true;
}
void Release(void* handle) {
    auto* job = static_cast<Job*>(handle);
    job->cancelled = true;
    job->Drop();
}
}  // namespace
#include "voice_control.inc"
const terminal_remote_t remote{Subscribe, Begin, Poll, Release};
NoticeState ReadNotices() {
    portENTER_CRITICAL(&notice_lock);
    auto sample = notices;
    const unsigned generation = notice_generation;
    const uint32_t ip = notice_ip;
    const auto stamp = notice_time;
    portEXIT_CRITICAL(&notice_lock);
    sample.available = sample.available && station && ip && ip == station->load() &&
        generation == revision.load() && esp_timer_get_time() - stamp < 45000000 &&
        ReadHealth().state == ServiceState::Online && !StandbyView::IsScreenOff();
    return sample;
}
LinkHealth ReadHealth() {
    unsigned stamp=last_reply.load();
    unsigned age=stamp ? 1u+unsigned(esp_timer_get_time()/1000000)-stamp : 0;
    auto state=!paired.load() ? ServiceState::Unpaired :
        (!station || !station->load()) ? ServiceState::NoNetwork :
        failed.load() || age>=45 ? ServiceState::Offline :
        !stamp ? ServiceState::Connecting : ServiceState::Online;
    return {state,age,stamp!=0};
}
void SetActionAppId(const char* app_id) {
    memset(action_app_id,0,sizeof(action_app_id));
    if (app_id && strlen(app_id)<sizeof(action_app_id)) strcpy(action_app_id,app_id);
}
void InvalidateMediaSession() {
    revision.fetch_add(1, std::memory_order_acq_rel);
    paired.store(false, std::memory_order_release);
}
void StartLink(const std::atomic<uint32_t>* ip) {
    station = ip;
    xTaskCreateWithCaps(Run, "metalio_link", 8192, nullptr, 3, &worker, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    StartMediaLink();
}
bool ConfigureLink(const uint8_t* config) {
    if (config && !(config[0] == 10 || (config[0] == 192 && config[1] == 168) ||
                    (config[0] == 172 && (config[1] & 240) == 16))) return false;
    nvs_handle_t store;
    if (nvs_open("metalio_link", NVS_READWRITE, &store) != ESP_OK) return false;
    // An address change with the same paired NAS keeps its permissions.
    // Clear both new and legacy settings before publishing any different peer.
    uint8_t previous[kConfig]{};
    size_t size = sizeof(previous);
    const bool same_peer = config && nvs_get_blob(store, "config", previous, &size) == ESP_OK &&
                           size == kConfig && !memcmp(previous + 4, config + 4, kConfig - 4);
    Clear(previous, sizeof(previous));
    if (!same_peer && !ResetMediaPolicy()) {
        nvs_close(store);
        return false;
    }
    auto rc = config ? nvs_set_blob(store, "config", config, kConfig) : nvs_erase_key(store, "config");
    if (!config && rc == ESP_ERR_NVS_NOT_FOUND) rc = ESP_OK;
    if (rc == ESP_OK) rc = nvs_commit(store);
    nvs_close(store);
    if (rc == ESP_OK) revision.fetch_add(1);
    if (!same_peer) FinishMediaPolicyReset();
    if (rc != ESP_OK) return false;
    if (worker) xTaskNotifyGive(worker);
    UiDispatcher::Post([] { nas = {}; });
    return true;
}
}  // namespace agent_ui::terminal
