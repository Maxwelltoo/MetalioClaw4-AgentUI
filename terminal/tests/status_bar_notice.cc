// g++ -std=c++17 -Wall -Wextra -Werror -Imain/display/agent_ui terminal/tests/status_bar_notice.cc -o /tmp/test-notice && /tmp/test-notice
#include "core/status_bar_notice.h"

#include <cassert>
#include <cstdio>
#include <initializer_list>

using namespace agent_ui;

int main() {
    constexpr StatusBarNoticeContext app{true, false, false, false};
    constexpr StatusBarNoticeContext home{true, false, false, true};
    constexpr StatusBarNotice first{true, 11, 0, 1};
    constexpr StatusBarNotice more{true, 12, 1, 1};
    constexpr StatusBarNotice less{true, 13, 1, 0};
    constexpr StatusBarNotice replacement{true, 14, 0, 1};
    constexpr StatusBarNotice cleared{true, 15, 0, 0};
    auto hidden = [](StatusBarNoticePresentation p) {
        assert(!p.count && !p.warning && !p.vibrate);
    };

    StatusBarNoticePolicy policy;
    hidden(policy.Update({}, app));
    hidden(policy.Update({true, 10, 0, 0}, app));
    auto result = policy.Update(first, app);
    assert(result.vibrate && result.count == 1 && !result.warning);
    assert(policy.CanOpen(first, app));
    assert(!policy.Update(first, app).vibrate);
    assert(!policy.CanOpen(more, app));  // Not drawn yet.
    result = policy.Update(more, app);
    assert(result.vibrate && result.count == 2 && result.warning);
    result = policy.Update(less, app);
    assert(!result.vibrate && result.count == 1 && result.warning);
    assert(!policy.Update(less, app).vibrate);
    result = policy.Update(replacement, app);
    assert(result.vibrate && result.count == 1 && !result.warning);
    hidden(policy.Update(cleared, app));
    assert(!policy.CanOpen(cleared, app));
    result = policy.Update({true, 16, 0, 10}, app);
    assert(result.vibrate && result.count == 10);
    result = policy.Update({true, 17, 999, 999}, app);
    assert(result.vibrate && result.count == 10 && result.warning);
    result = policy.Update({true, 18, 997, 999}, app);
    assert(!result.vibrate && result.count == 10);  // Compare actual totals even above 9+.

    for (StatusBarNoticeContext quiet : {StatusBarNoticeContext{false, false, false, false},
                                         StatusBarNoticeContext{true, true, false, false},
                                         StatusBarNoticeContext{true, false, true, false},
                                         StatusBarNoticeContext{true, true, true, false}}) {
        StatusBarNoticePolicy bar;
        assert(bar.Update(first, app).vibrate);
        assert(!bar.CanOpen(first, quiet));  // Lock during a pending click.
        hidden(bar.Update(more, quiet));
        assert(!bar.CanOpen(more, quiet));
        result = bar.Update(more, app);
        assert(result.count == 2 && !result.vibrate && result.warning);
        assert(bar.CanOpen(more, app));
    }

    StatusBarNoticePolicy link;
    result = link.Update(first, home);
    assert(result.count == 1 && !result.vibrate && link.CanOpen(first, home));
    assert(!link.Update(first, app).vibrate);
    for (StatusBarNotice stale : {StatusBarNotice{false, 11, 0, 1},
                                  StatusBarNotice{false, 12, 1, 1},
                                  StatusBarNotice{true, 0, 1, 1}, StatusBarNotice{}}) {
        assert(!link.CanOpen(stale, app));
        hidden(link.Update(stale, app));
        result = link.Update(first, app);
        assert(result.count == 1 && !result.vibrate);
    }
    hidden(link.Update({false, 12, 1, 1}, app));
    assert(link.Update(more, app).vibrate);
    assert(!link.Update(more, app).vibrate);
    hidden(link.Update({true, 0, 0, 0}, app));
    assert(link.Update(replacement, app).vibrate);
    std::puts("status bar notices OK: revisions, reads, overflow, privacy, stale taps and reconnects");
}
