#pragma once

#include <cstdint>

namespace agent_ui {

// The link owns snapshot expiry. No titles, message text or approval tokens enter the bar.
struct StatusBarNotice {
    bool available;
    uint64_t revision;
    unsigned waiting;
    unsigned unread;
};

struct StatusBarNoticeContext {
    bool visible;
    bool locked;
    bool screen_off;
    bool home;
};

struct StatusBarNoticePresentation {
    unsigned count = 0;  // Zero hides the badge, ten means 9+.
    bool warning = false;
    bool vibrate = false;
};

class StatusBarNoticePolicy {
public:
    StatusBarNoticePresentation Update(StatusBarNotice notice, StatusBarNoticeContext context) {
        // A missing snapshot is not an acknowledgement. Reconnecting to the same
        // revision must not replay a haptic, nor should stale data consume one.
        if (!notice.available) return {};
        const unsigned count = notice.waiting + notice.unread;
        if (count != 0 && notice.revision == 0) return {};
        const bool changed = notice.revision != revision_ && count >= count_;
        // A read or a dismissal may change the fingerprint while lowering the
        // count. Consume it silently, just as we do for a change while locked.
        revision_ = notice.revision;
        count_ = count;
        if (!CanOpen(notice, context)) return {};
        return {count > 9 ? 10u : count, notice.waiting != 0, changed && !context.home};
    }

    // Recheck at dispatch: the link or lock state can change between draws.
    bool CanOpen(StatusBarNotice notice, StatusBarNoticeContext context) const {
        return context.visible && !context.locked && !context.screen_off &&
               notice.available && notice.revision != 0 && notice.revision == revision_ &&
               count_ != 0 && count_ == notice.waiting + notice.unread;
    }

private:
    uint64_t revision_ = 0;
    unsigned count_ = 0;
};

}  // namespace agent_ui
