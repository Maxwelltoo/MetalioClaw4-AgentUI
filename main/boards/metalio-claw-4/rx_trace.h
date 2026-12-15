#pragma once
#include <array>
#include <cstdio>
#include <mutex>
#include <cstdint>

// One producer on the existing receiver task. All bus accesses happen outside the lock.
class RxTrace {
    struct Sample {
        int ack=-1, usb=-1, qi=-1;
        bool same(const Sample& b) const { return ack==b.ack && usb==b.usb && qi==b.qi; }
    };
    struct Event { unsigned ms; Sample pins; };
    std::mutex lock_;
    std::array<Event,64> events_{};
    unsigned changes_=0, polls_=0, errors_=0, last_=0, sessions_=0;
    int64_t until_=0;
    int before_[2]={-1,-1}, after_[2]={-1,-1};
    Sample pins_{};
public:
    void config(int pre1e,int pre15,int post1e,int post15) {
        std::lock_guard guard(lock_);
        ++sessions_;
        before_[0]=pre1e; before_[1]=pre15;
        after_[0]=post1e; after_[1]=post15;
    }
    void sample(int64_t ms,int ack,int usb,int qi) {
        std::lock_guard guard(lock_);
        last_=unsigned(ms); ++polls_;
        if (ack<0 || usb<0 || qi<0) ++errors_;
        Sample next{ack,usb,qi};
        if (!changes_ || !next.same(pins_)) {
            events_[changes_%events_.size()]={last_,next};
            ++changes_; pins_=next;
        }
    }
    bool fast(int64_t ms) {
        std::lock_guard guard(lock_);
        return ms<until_;
    }
    size_t report(char* dst,size_t size,int64_t ms,bool arm) {
        std::lock_guard guard(lock_);
        if (arm) until_=ms+120000;
        int n=snprintf(dst,size,"%u %u %u %u %u %u %d %d %d %d\n",last_,polls_,errors_,changes_,sessions_,
            ms<until_?unsigned(until_-ms):0,before_[0],before_[1],after_[0],after_[1]);
        if (n<0 || size_t(n)>=size) return 0;
        size_t used=n;
        for (unsigned i=changes_>events_.size()?changes_-events_.size():0;i<changes_;++i) {
            const auto& e=events_[i%events_.size()];
            n=snprintf(dst+used,size-used,"%u %d %d %d\n",e.ms,e.pins.ack,e.pins.usb,e.pins.qi);
            if (n<0 || size_t(n)>=size-used) return 0;
            used+=n;
        }
        return used;
    }
};
