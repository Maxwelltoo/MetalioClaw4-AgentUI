#pragma once

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstddef>

namespace standby_log {

enum class Phase : unsigned { Awake, Grace, Offline, Transition };
struct Clock {
    int64_t ms, sleep_us;
    uint32_t entries, rejected;
};
struct Reading {
    bool ok, external;
    int mv, ma, status;  // CX25601N STATUS1 (same read as periodic power log)
};
struct Segment {
    unsigned seq;
    Phase phase;
    int64_t start, end;
    unsigned attempts, valid, external, suspect, invalid;
    int64_t covered, ma_ms2, uw_ms2, sleep_us;
    uint32_t entries, rejected;
    int min_mv, max_mv, min_ma, max_ma;
};

// One record per contiguous phase and supply type. All times are monotonic.
// The caller serializes access, but never holds that lock while touching I2C.
class Log {
public:
    static constexpr unsigned capacity = 48;
    void Change(Phase phase, Clock now) {
        if (!seq_ || Last().phase != phase) Begin(phase, now);
    }
    // Return a ticket so a slow gauge read cannot straddle a wake or retry.
    unsigned Due(int64_t ms, bool& direct) const {
        if (!seq_ || Last().phase == Phase::Transition || ms < next_) return 0;
        direct = Last().phase != Phase::Awake;
        return seq_;
    }
    void Accept(unsigned ticket, Clock now, Reading r) {
        if (!ticket || ticket != seq_ || now.ms < next_) return;
        const bool bad = !r.ok || r.status < 0 || r.mv < 2000 || r.mv > 5000 ||
                         r.ma <= -32768 || r.ma >= 32767;
        const bool external = r.external || (r.status & 7) != 0;
        // VBUS class zero alone cannot establish battery operation. Also
        // exclude charging, zero current, OTG and inconsistent indications.
        const bool suspect = (r.status & 0x18) != 0 || r.ma >= 0;
        const bool battery = !bad && !external && !suspect;
        if (!bad && ((battery && (Last().external || Last().suspect)) ||
                     (!battery && Last().valid))) Begin(Last().phase, now);
        auto& row = Last();
        next_ = now.ms + (row.phase == Phase::Awake ? 0 : 29000);
        ++row.attempts;
        if (!battery) {
            if (bad) ++row.invalid;
            else if (external) ++row.external;
            else ++row.suspect;
            prev_ms_ = -1;
            return;
        }
        const auto dt = now.ms - prev_ms_;
        const int max_gap = row.phase == Phase::Awake ? 8000 : 40000;
        if (prev_ms_ >= 0 && dt > 0 && dt < max_gap) {
            row.covered += dt;
            row.ma_ms2 += (prev_.ma + r.ma) * dt;
            row.uw_ms2 += (prev_.ma * prev_.mv + r.ma * r.mv) * dt;
        }
        row.min_mv = row.valid ? std::min(row.min_mv, r.mv) : r.mv;
        row.max_mv = row.valid ? std::max(row.max_mv, r.mv) : r.mv;
        row.min_ma = row.valid ? std::min(row.min_ma, r.ma) : r.ma;
        row.max_ma = row.valid ? std::max(row.max_ma, r.ma) : r.ma;
        ++row.valid;
        prev_ms_ = now.ms;
        prev_ = r;
    }
    void Update(Clock now) {
        if (!seq_) return;
        auto& row = Last();
        row.end = now.ms;
        row.sleep_us = now.sleep_us - origin_.sleep_us;
        row.entries = now.entries - origin_.entries;
        row.rejected = now.rejected - origin_.rejected;
    }
    unsigned Count() const { return std::min(seq_, capacity); }
    const Segment& At(unsigned i) const { return rows_[(seq_ - Count() + i) % capacity]; }
    size_t Report(char* dst, size_t size, const char* elf) const {
        if (!seq_) return 0;
        int n = snprintf(dst, size, "1 %.16s %lld %u", elf, (long long)Last().end, Count());
        if (n <= 0 || size_t(n) >= size) return 0;
        for (unsigned i = 0; i < Count(); ++i) {
            const auto& r = At(i);
            const int len = snprintf(dst+n, size-n,
                "\n%u %u %lld %lld %u %u %u %u %u %lld %lld %lld %lld %u %u %d %d %d %d",
                r.seq, unsigned(r.phase), (long long)r.start, (long long)r.end,
                r.attempts, r.valid, r.external, r.suspect, r.invalid,
                (long long)r.covered, (long long)r.ma_ms2, (long long)r.uw_ms2,
                (long long)r.sleep_us, unsigned(r.entries), unsigned(r.rejected),
                r.min_mv, r.max_mv, r.min_ma, r.max_ma);
            if (len <= 0 || size_t(len) >= size-n) return 0;
            n += len;
        }
        return n;
    }
private:
    void Begin(Phase phase, Clock now) {
        Update(now);
        origin_ = now;
        ++seq_;
        auto& row = Last();
        row = {};
        row.seq = seq_;
        row.phase = phase;
        row.start = row.end = now.ms;
        prev_ms_ = -1;
        next_ = now.ms + 2000;  // Let rails and the gauge settle after a transition.
    }
    Segment& Last() { return rows_[(seq_-1) % capacity]; }
    const Segment& Last() const { return rows_[(seq_-1) % capacity]; }
    Segment rows_[capacity]{};
    unsigned seq_ = 0;
    Clock origin_{};
    int64_t next_ = 0, prev_ms_ = -1;
    Reading prev_{};
};
}  // namespace standby_log
