// Media polling is kept separate from the normal LAN worker. It owns its
// connection, a bounded PSRAM media buffer, and no LVGL objects.
#include "media_driver.h"
#include "media_protocol.h"
#include "media_ui.h"
#include "agent_ui/apps/external_apps/external_magnetic_service.h"
#include "boards/metalio-claw-4/sc7a20_motion.h"
#include "metalio_app_api.h"
#include "esp_heap_caps.h"
#include "freertos/task.h"

TaskHandle_t media_worker = nullptr;
void CheckMediaHealth() {
    static uint32_t last_check = 0;
    const uint32_t now = esp_timer_get_time() / 1000000;
    if (now - last_check < 15) return;
    last_check = now;
    if (!station || !station->load() || StandbyView::IsActive() || StandbyView::IsScreenOff()) return;
    const auto age = now - media_last_ok.load();
    static bool stale = false;
    const auto stage = health_detail::Stage(media_stage.load());
    const bool overdue = age >= 60 || (age >= 15 && stage <= 7);
    if (overdue && !stale) {
        HealthEvent(kHealthMediaStale, age);
        ESP_LOGW("media_health", "stage=%s poll_age=%u", media_stage.load(), unsigned(age));
    }
    stale = overdue;
}
std::atomic<uint32_t> media_generation{0};
uint8_t media_owner{};
bool MediaStill(uint32_t generation);

bool MediaCaptureCancelled() {
    return !MediaStill(media_generation.load(std::memory_order_acquire)) || MediaUiCancelled();
}

int16_t MediaClamp(int32_t value) {
    return static_cast<int16_t>(std::max<int32_t>(-32768, std::min<int32_t>(32767, value)));
}

void MediaSensors(media::Vector& tilt, uint8_t& flags) {
    flags = 0;
    Sc7a20Sample acceleration{};
    if (Sc7a20MotionService::GetInstance().ReadAcceleration(&acceleration)) {
        tilt.valid = true;
        tilt.x = acceleration.x_mg;
        tilt.y = acceleration.y_mg;
        tilt.z = acceleration.z_mg;
        flags |= 4;
    }
    auto* service = MagneticService::Existing();
    if (service != nullptr && service->Available()) flags |= 8;
}

bool MediaMagnetic(media::Vector& magnetic) {
    auto* service = MagneticService::Existing();
    if (service == nullptr || !service->Available()) return false;
    metalio_app_magnetic_sample_ex_t sample{};
    if (service->Read(&media_owner, &sample) != 0 || !sample.valid || sample.overflow ||
        static_cast<uint32_t>(esp_timer_get_time() / 1000) - sample.timestamp_ms > 100) return false;
    magnetic.valid = true;
    // Protocol units are 0.1 uT, exactly 100 nT per LSB.
    magnetic.x = MediaClamp(sample.x_nanotesla / 100);
    magnetic.y = MediaClamp(sample.y_nanotesla / 100);
    magnetic.z = MediaClamp(sample.z_nanotesla / 100);
    return true;
}

bool MediaStill(uint32_t generation) {
    return paired.load(std::memory_order_acquire) && station && station->load() &&
           revision.load() == generation &&
           !StandbyView::IsActive() && !StandbyView::IsScreenOff();
}

bool MediaTransfer(const Link& link, const media::Request& request, uint8_t result,
                   uint8_t* data, size_t bytes, const media::Vector& tilt,
                   const media::Vector& magnetic, uint32_t generation, bool download = false) {
    Connection socket;
    if (socket.fd < 0 || !MediaStill(generation)) return false;
    timeval timeout{2, 0};
    if (setsockopt(socket.fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)) ||
        setsockopt(socket.fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout))) return false;
    sockaddr_in local{};
    local.sin_family = AF_INET;
    local.sin_addr.s_addr = station->load();
    if (!local.sin_addr.s_addr || bind(socket.fd, reinterpret_cast<sockaddr*>(&local), sizeof(local)) ||
        !socket.ConnectMedia(link)) return false;

    uint8_t challenge[16], nonce[12], aad[28], request_body[144]{};
    if (!socket.Transfer(challenge, sizeof(challenge))) return false;
    esp_fill_random(nonce, sizeof(nonce));
    memcpy(aad, challenge, 16);
    memcpy(aad + 16, nonce, 12);
    request_body[0] = 1;
    request_body[1] = download ? media::kDownloadOp : media::kResultOp;
    request_body[2] = 255; // Battery is not part of the media contract.
    request_body[3] = 0;
    const size_t body_size = media::Result(request_body + 9, request, result,
                                           static_cast<uint32_t>(bytes), tilt, magnetic);
    request_body[8] = static_cast<uint8_t>(body_size);
    if (download) {
        request_body[8] = sizeof(request.ticket);
        memset(request_body + 9 + sizeof(request.ticket), 0, body_size - sizeof(request.ticket));
    }
    size_t encrypted = 0;
    uint8_t packet[144 + 28]{};
    if (psa_aead_encrypt(link.key, PSA_ALG_GCM, nonce, sizeof(nonce), challenge, 16,
                         request_body, sizeof(request_body), packet + 12,
                         sizeof(packet) - 12, &encrypted) != PSA_SUCCESS || encrypted != 160) return false;
    memcpy(packet, nonce, 12);
    if (!socket.Transfer(packet, sizeof(packet), true)) return false;

    constexpr size_t block = 4096;
    static EXT_RAM_BSS_ATTR uint8_t encrypted_block[block + 28];
    if (download) {
        const auto deadline = esp_timer_get_time() + 10000000;
        auto receive = [&](uint32_t sequence, uint8_t* dst, size_t count) {
            if (MediaCaptureCancelled() || esp_timer_get_time() >= deadline ||
                !socket.Transfer(encrypted_block, count + 28)) return false;
            uint8_t block_aad[33];
            memcpy(block_aad, aad, sizeof(aad));
            block_aad[28] = 'R';
            uint32_t be = htonl(sequence);
            memcpy(block_aad + 29, &be, sizeof(be));
            size_t n = 0;
            return psa_aead_decrypt(link.key, PSA_ALG_GCM, encrypted_block, 12, block_aad,
                                    sizeof(block_aad), encrypted_block + 12, count + 16,
                                    dst, count, &n) == PSA_SUCCESS && n == count;
        };
        uint32_t amount = 0;
        if (!receive(0, reinterpret_cast<uint8_t*>(&amount), sizeof(amount)) ||
            ntohl(amount) != request.amount) return false;
        for (size_t at = 0; at < bytes; at += block)
            if (!receive(1 + at / block, data + at, std::min(block, bytes - at))) return false;
        return !MediaCaptureCancelled();
    }
    if (!result && bytes) {
        for (size_t at = 0, sequence = 0; at < bytes; at += block, ++sequence) {
            if (!MediaStill(generation) || MediaUiCancelled()) return false;
            const size_t count = std::min(block, bytes - at);
            uint8_t block_aad[33];
            memcpy(block_aad, aad, sizeof(aad));
            block_aad[28] = 'U';
            const uint32_t be = htonl(static_cast<uint32_t>(sequence));
            memcpy(block_aad + 29, &be, sizeof(be));
            esp_fill_random(encrypted_block, 12);
            size_t written = 0;
            if (psa_aead_encrypt(link.key, PSA_ALG_GCM, encrypted_block, 12, block_aad,
                                 sizeof(block_aad), data + at, count, encrypted_block + 12,
                                 sizeof(encrypted_block) - 12, &written) != PSA_SUCCESS ||
                written != count + 16 || !socket.Transfer(encrypted_block, count + 28, true)) return false;
        }
    }

    uint8_t receipt[32], plain[4], receipt_aad[33];
    if (!socket.Transfer(receipt, sizeof(receipt))) return false;
    memcpy(receipt_aad, aad, sizeof(aad));
    receipt_aad[28] = 'R';
    const uint32_t zero = 0;
    memcpy(receipt_aad + 29, &zero, sizeof(zero));
    size_t plain_size = 0;
    return psa_aead_decrypt(link.key, PSA_ALG_GCM, receipt, 12, receipt_aad,
                            sizeof(receipt_aad), receipt + 12, 20, plain, sizeof(plain),
                            &plain_size) == PSA_SUCCESS && plain_size == sizeof(plain) &&
           (plain[0] == 0 && plain[1] == 0 && plain[2] == 0 && plain[3] == 1);
}

void MediaTask(void*) {
    unsigned delay_ms = 3000;
    int64_t active_until = 0, retry_extension = 0;
    uint32_t last_generation = 0;
    for (;;) {
        if (delay_ms) vTaskDelay(pdMS_TO_TICKS(delay_ms));
        delay_ms = 3000;  // Back off on lock, disconnect or exchange failure.
        const uint32_t generation = revision.load();
        if (!MediaStill(generation)) continue;
        media_stage = "load";
        Link link;
        link.Load();
        if (!link.configured) continue;
        media_stage = "session";
        if (!MediaStill(generation)) continue;
        media_stage = "sensors";
        media::Vector tilt{}, magnetic{};
        uint8_t flags = 0;
        MediaSensors(tilt, flags);
        uint8_t poll_body[media::kPollBytes]{};
        if (generation != last_generation) {
            retry_extension = 0;
            last_generation = generation;
        }
        const bool extended = esp_timer_get_time() >= retry_extension;
        Job poll{};
        poll.op = media::kPollOp;
        poll.len = media::Poll(poll_body, MediaPolicySnapshot(), static_cast<uint8_t>(generation),
                               tilt, (flags & 8) != 0, extended);
        poll.deadline = esp_timer_get_time() + 4000000;
        memcpy(poll.message, poll_body, poll.len);
        uint8_t reply[144]{};
        media_stage = "exchange";
        if (!Connection().Exchange(link, media::kPollOp, &poll, reply)) continue;
        if (!MediaStill(generation)) continue;
        // 0.2.6 rejects the extended poll. Retry only idle polling, never a job.
        if (extended && reply[2] == 2 && reply[3] == 0) {
            retry_extension = esp_timer_get_time() + 60000000;
            delay_ms = 0;
            continue;
        }
        media_stage = "parse";
        media::Request request{};
        if (!media::Parse(reply, request)) continue;
        media_last_ok = esp_timer_get_time() / 1000000;
        media_stage = "idle";
        if (!request.kind) {
            if (esp_timer_get_time() < active_until) delay_ms = 1000;
            continue;
        }
        media_stage = request.kind == 3 ? "magnetic" : "permission";
        struct MagneticLease {
            ~MagneticLease() {
                if (auto* service = MagneticService::Existing()) service->UnloadOwner(&media_owner);
            }
        } lease;
        if (request.kind == 3) {
            // The first read starts the sensor asynchronously.
            const auto deadline = esp_timer_get_time() + 350000;
            while (MediaStill(generation) && !MediaMagnetic(magnetic) && esp_timer_get_time() < deadline)
                vTaskDelay(pdMS_TO_TICKS(10));
            tilt = {};
            MediaSensors(tilt, flags);
            media_stage = "report";
            if (!MediaTransfer(link, request, magnetic.valid ? 0 : 4, nullptr, 0, tilt, magnetic, generation))
                ESP_LOGW("media_health", "sensor report not acknowledged");
            else if (esp_timer_get_time() < active_until)
                delay_ms = 1000;
            media_stage = "release";
            continue;
        }
        const bool reminder = request.kind == 4 || request.kind == 5;
        if (reminder) tilt = {};
        const bool photo = request.kind == 1;
        if (photo) {
            PhotoTraceReset();
            PhotoTrace("request");
        }
        // A long capture can outlive the NAS freshness window. Refresh once
        // immediately, then poll faster only during a short burst of activity.
        const auto refresh = [&] {
            active_until = esp_timer_get_time() + 30000000;
            delay_ms = 0;
        };
        const int permission = AwaitMediaPermission(request.kind, request.seconds);
        if (permission != 0) {
            if (MediaTransfer(link, request, static_cast<uint8_t>(permission), nullptr, 0, tilt, magnetic, generation))
                refresh();
            continue;
        }
        if (reminder) {
            media_stage = "download";
            media_generation.store(generation, std::memory_order_release);
            const size_t bytes = request.kind == 4 ? request.amount : 0;
            auto* pcm = bytes ? static_cast<uint8_t*>(heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)) : nullptr;
            int status = 4;
            if ((!bytes || pcm) && MediaTransfer(link, request, 0, pcm, bytes, {}, {}, generation, true)) {
                media_stage = "output";
                status = bytes ? PlayReminder(pcm, bytes, MediaCaptureCancelled)
                               : VibrateReminder(request.amount, MediaCaptureCancelled);
            } else if (MediaCaptureCancelled()) status = 2;
            if (status == 4) HealthEvent(bytes ? kHealthPlaybackFailure : kHealthMediaFailure, request.kind);
            if (pcm) {
                memset(pcm, 0, bytes);
                heap_caps_free(pcm);
            }
            FinishMediaUi();
            media_stage = "report";
            if (MediaTransfer(link, request, status, nullptr, 0, {}, {}, generation)) refresh();
            continue;
        }
        if (photo) PhotoTrace("allowed");
        media_stage = "capture";
        // CaptureStillJpeg invokes the callback synchronously on this single worker.
        static media::Vector photo_tilt{}, photo_magnetic{};
        photo_tilt = {};
        photo_magnetic = {};
        tilt = {};
        if (request.kind == 1) MediaMagnetic(magnetic);  // Warm up during camera startup.
        else MediaSensors(tilt, flags);
        const size_t capacity = request.Capacity();
        auto* data = static_cast<uint8_t*>(heap_caps_malloc(capacity, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
        size_t written = 0;
        media_generation.store(generation, std::memory_order_release);
        int status = data ? CaptureMedia(request.kind, request.seconds, data, capacity, &written,
                                         MediaCaptureCancelled,
                                         [] {
                                             uint8_t ignored = 0;
                                             MediaSensors(photo_tilt, ignored);
                                             MediaMagnetic(photo_magnetic);
                                         }) : 4;
        if (request.kind == 1) {
            tilt = photo_tilt;
            magnetic = photo_magnetic;
        }
        if (status == 0 && !request.ValidSize(written)) status = 4;
        if (status == 4) HealthEvent(photo ? kHealthCameraFailure : kHealthMediaFailure, request.kind);
        media_stage = "upload";
        if (photo && status == 0) PhotoTrace("upload", int(written));
        if (MediaTransfer(link, request, static_cast<uint8_t>(status), data, status == 0 ? written : 0,
                        tilt, magnetic, generation)) {
            if (photo && status == 0) PhotoTrace("done");
            refresh();
        } else if (MediaStill(generation)) HealthEvent(kHealthMediaFailure, request.kind);
        FinishMediaUi();
        if (data) {
            memset(data, 0, capacity);
            heap_caps_free(data);
        }
    }
}

void StartMediaLink() {
    if (media_worker) return;
    xTaskCreateWithCaps(MediaTask, "metalio_media", 8192, nullptr, 3, &media_worker,
                        MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
}
