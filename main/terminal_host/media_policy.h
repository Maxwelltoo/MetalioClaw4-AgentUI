#pragma once

#include <array>
#include <cstdint>

namespace agent_ui::terminal::media_policy {
enum class Choice : uint8_t { Deny, Ask, Allow };
constexpr uint8_t kPhoto = 1, kRecord = 2, kPlayback = 16, kVibration = 32;
constexpr uint8_t kCaptureMask = kPhoto | kRecord, kReminderMask = kPlayback | kVibration;
constexpr uint8_t AutoBit(uint8_t kind) {
    return kind == 1 ? kPhoto : kind == 2 ? kRecord : kind == 4 ? kPlayback : kind == 5 ? kVibration : 0;
}
constexpr uint16_t DenyBit(uint8_t bit) { return (bit & kCaptureMask ? bit : bit >> 2) << 8; }
constexpr Choice Get(uint16_t flags, uint8_t bit) {
    const bool allow = flags & bit, deny = flags & DenyBit(bit);
    return allow == deny ? Choice::Ask : allow ? Choice::Allow : Choice::Deny;
}
constexpr uint16_t Set(uint16_t flags, uint8_t bit, Choice choice) {
    return (flags & ~(bit | DenyBit(bit))) |
           (choice == Choice::Allow ? bit : choice == Choice::Deny ? DenyBit(bit) : 0);
}
// Legacy ask never grants unattended output. Capture keeps all three choices.
constexpr uint16_t Effective(uint16_t flags) {
    for (auto bit : {kPlayback, kVibration}) {
        if (Get(flags, bit) != Choice::Allow) flags = Set(flags, bit, Choice::Deny);
    }
    return flags;
}
constexpr uint16_t Migrate(uint8_t capture, uint8_t reminder) {
    return ((capture & ~kCaptureMask) ? 0 : capture) | ((reminder & ~kReminderMask) ? 0 : reminder);
}

using Peer = std::array<uint8_t, 16>;
// NVS checks the blob CRC. Reserve zero identity exclusively for a pairing reset.
struct Record {
    uint8_t version = 1, allow = 0, deny = 0, reserved = 0;
    Peer peer{};
};
static_assert(sizeof(Record) == 20);
inline uint16_t Restore(const Record& record, const Peer& peer, bool legacy_present) {
    if (record.version != 1 || record.reserved || peer == Peer{} || record.peer != peer ||
        (record.allow & ~(kCaptureMask | kReminderMask)) || (record.deny & ~15) ||
        ((record.allow & kCaptureMask) & record.deny) || (((record.allow & kReminderMask) >> 2) & record.deny))
        return 0;
    // Old firmware wrote preferences again after downgrade. Keep explicit denials,
    // but don't resurrect an automatic permission it may have revoked.
    return (record.deny << 8) | (legacy_present ? 0 : record.allow);
}
}  // namespace agent_ui::terminal::media_policy
