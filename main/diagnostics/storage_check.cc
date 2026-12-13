#include "SdCardManager.hpp"
#include "esp_random.h"
#include "esp_timer.h"
#include <fcntl.h>
#include <unistd.h>
#include <memory>

namespace diagnostics {
bool CheckStorage() {
    auto& sd = SdCardManager::GetInstance();
    if (!sd.IsMounted() && !sd.Mount()) {
        ESP_LOGI("BoardCheck", "storage mount failed");
        return false;
    }
    uint_least64_t capacity = 0, available = 0;
    auto* card = sd.GetCard();
    if (!card || esp_vfs_fat_info(sd.kMountPoint, &capacity, &available) != ESP_OK) return false;
    ESP_LOGI("BoardCheck", "storage card_bytes=%llu volume_bytes=%llu free_bytes=%llu",
             (unsigned long long)card->csd.capacity * card->csd.sector_size,
             (unsigned long long)capacity, (unsigned long long)available);
    constexpr int bytes = 1024 * 1024;
    constexpr int block = 8192;
    if (available < 2 * bytes) return false;
    auto buf = std::unique_ptr<uint8_t[]>(new(std::nothrow) uint8_t[block]);
    if (!buf) return false;
    const auto seed = esp_random();
    char path[48];
    snprintf(path, sizeof(path), "/sdcard/%08lx.TMP", (unsigned long)seed);
    int fd = open(path, O_CREAT | O_EXCL | O_WRONLY, 0600);
    if (fd < 0) return false;
    auto pattern = [seed](uint32_t i) { return uint8_t(((i ^ seed) * 2654435761u) >> 24); };
    const auto start = esp_timer_get_time();
    bool ok = true;
    for (int i = 0; ok && i < bytes; i += block) {
        for (int j = 0; j < block; ++j) buf[j] = pattern(i+j);
        ok = write(fd, buf.get(), block) == block;
    }
    ok = fsync(fd) == 0 && ok;
    ok = close(fd) == 0 && ok;
    const auto written = esp_timer_get_time();
    if (ok) {
        sd.Unmount();
        if (!sd.Mount()) return false;
        fd = open(path, O_RDONLY);
        ok = fd >= 0;
    } else fd = -1;
    const auto reading = esp_timer_get_time();
    for (int i = 0; ok && i < bytes; i += block) {
        ok = read(fd, buf.get(), block) == block;
        for (int j = 0; ok && j < block; ++j) ok = buf[j] == pattern(i+j);
    }
    if (fd >= 0) {
        ok = ok && read(fd, buf.get(), 1) == 0;
        ok = close(fd) == 0 && ok;
    }
    const auto done = esp_timer_get_time();
    bool cleaned = unlink(path) == 0;
    ESP_LOGI("BoardCheck", "storage verified=%d bytes=%d write_us=%lld read_us=%lld cleaned=%d",
             ok, bytes, (long long)(written-start), (long long)(done-reading), cleaned);
    return ok && cleaned;
}
}
