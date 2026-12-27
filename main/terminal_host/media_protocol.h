#pragma once
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace agent_ui::terminal::media {
constexpr uint8_t kPollOp = 11, kResultOp = 12, kDownloadOp = 13;
constexpr size_t kMaxPhoto = 512 * 1024, kPcmPerSecond = 32000;
constexpr size_t kLegacyPollBytes = 8, kPollBytes = 9, kResultBytes = 21, kMagBytes = 6;
struct Request {
    uint8_t ticket[8]{};
    uint8_t kind = 0, seconds = 0;
    uint32_t amount = 0;  // Playback bytes or vibration milliseconds.
    size_t Capacity() const { return kind == 1 ? kMaxPhoto : seconds * kPcmPerSecond; }
    bool ValidSize(size_t n) const { return kind == 1 ? n > 0 && n <= kMaxPhoto : n == Capacity(); }
};
inline bool Parse(const uint8_t (&reply)[144], Request& out) {
    if (reply[0] != 1 || reply[1] != kPollOp) return false;
    if (reply[2] == 3 && reply[3] == 0) {
        for (size_t i = 4; i < sizeof(reply); ++i) if (reply[i]) return false;
        out = {};
        return true; // EMPTY: a valid poll with no queued request.
    }
    if (reply[2] != 0) return false;
    const bool reminder = reply[12] == 4 || reply[12] == 5;
    if (reply[3] != (reminder ? 14 : 10)) return false;
    for (size_t i = 4 + reply[3]; i < sizeof(reply); ++i) if (reply[i]) return false;
    uint32_t amount = 0;
    if (reminder) {
        for (size_t i = 14; i < 18; ++i) amount = (amount << 8) | reply[i];
        if (reply[12] == 4) {
            if (!amount || amount % 2 || amount > 30 * kPcmPerSecond ||
                reply[13] != (amount + kPcmPerSecond - 1) / kPcmPerSecond) return false;
        } else if (amount < 50 || amount > 2000 || reply[13]) return false;
    } else if (!((reply[12] == 1 && reply[13] == 0) ||
                 (reply[12] == 2 && reply[13] >= 1 && reply[13] <= 15) ||
                 (reply[12] == 3 && reply[13] == 0))) return false;
    out.amount = amount;
    memcpy(out.ticket, reply + 4, 8);
    out.kind = reply[12]; out.seconds = reply[13];
    return true;
}
struct Vector {
    bool valid = false;
    int16_t x = 0, y = 0, z = 0;
    void Encode(uint8_t* dst) const {
        const int16_t axes[] = {x, y, z};
        for (int i = 0; i < 3; ++i) {
            const uint16_t v = valid ? uint16_t(axes[i]) : 0;
            dst[2*i] = v >> 8; dst[2*i+1] = uint8_t(v);
        }
    }
};
inline size_t Poll(uint8_t (&dst)[kPollBytes], uint16_t policy, uint8_t epoch,
                   const Vector& tilt, bool magnetic, bool extended) {
    dst[0] = (policy & 0x33) | 64 | (tilt.valid ? 4 : 0) | (magnetic ? 8 : 0);
    if (extended) dst[0] |= 128;
    dst[1] = epoch;
    tilt.Encode(dst + 2);
    dst[8] = extended ? (policy >> 8) & 15 : 0;
    return extended ? kPollBytes : kLegacyPollBytes;
}
inline size_t Result(uint8_t* dst, const Request& req, uint8_t result, uint32_t bytes,
                     Vector tilt, const Vector& magnetic) {
    memcpy(dst, req.ticket, 8);
    dst[8] = req.kind;
    dst[9] = result;
    if (result) bytes = 0;
    for (int i = 0; i < 4; ++i) dst[10+i] = uint8_t(bytes >> (24-8*i));
    if (result || req.kind == 2) tilt.valid = false;
    dst[14] = tilt.valid;
    tilt.Encode(dst + 15);
    if (!result && req.kind != 2 && magnetic.valid) {
        magnetic.Encode(dst + kResultBytes);
        return kResultBytes + kMagBytes;
    }
    return kResultBytes;
}
}  // namespace agent_ui::terminal::media
