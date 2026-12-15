#pragma once
#include <array>
#include <cstdio>
#include <mutex>
#include <cstdint>

// NU1680 v1.4 sections 6.1-6.3. Single writer on the Wxcho task.
class NuMonitor {
    struct Frame {
        unsigned ms=0;
        int flags=-1,status=-1,id=-1,option=-1,limit=-1,threshold=-1,set=-1;
        int iout=-1,pin=-1,rect=-1,ntc=-1;
    };
    std::mutex lock_;
    Frame latest_{};
    std::array<Frame,12> history_{};
    unsigned count_=0;
    bool online_=false;
    int last_status_=-1;
    int id_=-1;
public:
    void lost() { online_=false; id_=-1; }
    template<class Read> bool poll(unsigned ms,Read read,bool fast) {
        Frame f;
        f.ms=ms;
        // INT_FLAG is clear-on-read and must precede every other register.
        f.flags=read(0x06);
        if (f.flags>=0) {
            f.status=read(0x03);
            if (id_<0) {
                int hi=read(0),lo=read(1);
                if (hi>=0 && lo>=0) id_=(hi<<8)|lo;
            }
            f.id=id_;
        }
        const bool event=!online_ || f.flags!=0 || f.status!=last_status_;
        if (fast && !event) return id_==0x1680;
        if (f.id==0x1680 && f.status>=0) {
            auto adc=[&](int addr) {
                // Reject torn samples if the high byte rolls during the conversion.
                for(int i=0;i<2;++i) {
                    int h=read(addr+1),l=read(addr);
                    if (h<0 || l<0) return -1;
                    if (read(addr+1)==h) return (h<<2)|(l&3);
                }
                return -1;
            };
            f.rect=adc(0x34); f.iout=adc(0x30); f.ntc=adc(0x38); f.pin=adc(0x32);
            f.option=read(0x15); f.limit=read(0x1e); f.threshold=read(0x1f); f.set=read(0x1d);
        }
        online_=true; last_status_=f.status;
        std::lock_guard guard(lock_);
        latest_=f;
        if (event) { history_[count_%history_.size()]=f; ++count_; }
        return f.id==0x1680 && f.status>=0;
    }
    size_t report(char* out,size_t cap) {
        std::lock_guard guard(lock_);
        size_t n=0;
        auto append=[&](const Frame& f) {
            int len=snprintf(out+n,cap-n,"%u %d %d %d %d %d %d %d %d %d %d %d\n",f.ms,f.flags,f.status,f.id,f.option,f.limit,f.threshold,f.set,f.iout,f.pin,f.rect,f.ntc);
            if (len<=0 || size_t(len)>=cap-n) return false;
            n+=len;return true;
        };
        if (!append(latest_)) return 0;
        for(unsigned i=count_>history_.size()?count_-history_.size():0;i<count_;++i)
            if (!append(history_[i%history_.size()])) return 0;
        return n;
    }
};
