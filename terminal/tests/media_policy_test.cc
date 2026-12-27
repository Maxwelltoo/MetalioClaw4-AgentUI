// g++ -std=c++17 terminal/tests/media_policy_test.cc -o /tmp/media-policy && /tmp/media-policy
#include "../../main/terminal_host/media_policy.h"
#include <cassert>

using namespace agent_ui::terminal::media_policy;

int main() {
    constexpr Peer peer{1}, other{2};
    constexpr uint8_t kinds[] = {1, 2, 4, 5};
    constexpr uint8_t bits[] = {1, 2, 16, 32};
    assert(!AutoBit(3) && !AutoBit(0) && !AutoBit(6));
    for (int i = 0; i < 4; ++i) {
        assert(AutoBit(kinds[i]) == bits[i]);
        assert(DenyBit(bits[i]) == 256 << i);
        assert(Get(0, bits[i]) == Choice::Ask);
        assert(Get(bits[i] | DenyBit(bits[i]), bits[i]) == Choice::Ask);
    }
    for (int c = 0; c < 4; ++c) for (int r = 0; r < 4; ++r)
        assert(Migrate(c, r << 4) == (c | (r << 4)));
    assert(Migrate(7, 49) == 0);
    for (int n = 0; n < 81; ++n) {
        uint16_t flags = 0;
        int value = n;
        for (auto bit : bits) {
            flags = Set(flags, bit, Choice(value % 3));
            value /= 3;
        }
        auto effective = Effective(flags);
        assert(Effective(effective) == effective);
        for (auto bit : bits) {
            auto expected = Get(flags, bit);
            if ((bit & kReminderMask) && expected == Choice::Ask) expected = Choice::Deny;
            assert(Get(effective, bit) == expected);
        }
        Record record{1, uint8_t(flags), uint8_t(flags >> 8), 0, peer};
        assert(Restore(record, peer, false) == flags);
        assert(Restore(record, peer, true) == (flags & 0xf00));
        assert(!Restore(record, other, false));
        assert(!Restore(record, Peer{}, false));
        value = n;
        for (auto bit : bits) {
            assert(Get(flags, bit) == Choice(value % 3));
            value /= 3;
            for (auto choice : {Choice::Ask, Choice::Deny, Choice::Allow}) {
                auto updated = Set(flags, bit, choice);
                assert(Get(updated, bit) == choice);
                assert(!((updated ^ flags) & ~(bit | DenyBit(bit))));
            }
        }
    }
    for (auto bad : {Record{2,1,0,0,peer}, Record{1,1,1,0,peer}, Record{1,16,4,0,peer},
                     Record{1,1,16,0,peer}, Record{1,5,0,0,peer}, Record{1,1,0,1,peer}})
        assert(!Restore(bad, peer, false));
}
