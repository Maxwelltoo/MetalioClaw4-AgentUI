#include "standby_log.h"
#include <cassert>
#include <cstdio>
using namespace standby_log;

int main() {
    Log log;
    bool direct = false;
    auto read = [&](int ms, Reading r) {
        auto id = log.Due(ms, direct);
        assert(id);
        log.Accept(id, {ms, 0, 0, 0}, r);
    };
    constexpr Reading battery{true,false,4000,-100,0};
    constexpr Reading usb{true,true,4100,500,1};
    log.Change(Phase::Awake,{0,0,0,0});
    assert(!log.Due(1900,direct));
    read(5000,usb);
    read(10000,{true,false,4100,696,0});
    read(15000,{true,false,4100,-30,8});
    read(20000,battery);
    read(25000,{true,false,3800,-200,0});
    assert(!direct && log.At(0).external==1 && log.At(0).suspect==2);
    assert(log.At(1).covered==5000 && log.At(1).ma_ms2==-1500000);
    assert(log.At(1).uw_ms2==-5800000000LL && log.At(1).min_ma==-200);
    read(30000,{});
    read(35000,battery);
    read(45000,battery);
    assert(log.At(1).covered==5000 && log.At(1).invalid==1);
    auto id=log.Due(50000,direct);
    log.Change(Phase::Transition,{50001,0,0,0});
    assert(!log.Due(50002,direct));
    log.Change(Phase::Grace,{50002,0,0,0});
    log.Accept(id,{55000,0,0,0},battery);
    assert(!log.At(3).attempts);
    read(55000,battery);
    assert(direct && !log.Due(80000,direct));
    for (int t=85000;t<650000;t+=30000) read(t,battery);
    assert(log.At(3).covered==570000);
    log.Change(Phase::Offline,{650002,0,0,0});
    read(655000,battery);
    read(685000,battery);
    read(725000,battery);
    read(755000,battery);
    assert(log.At(4).covered==60000);
    log.Update({756000,50000000,95,3});
    log.Update({756001,50000000,95,3});
    char buf[16384];
    assert(!log.Report(buf,10,"0123456789abcdef"));
    assert(log.Report(buf,sizeof buf,"0123456789abcdef"));
    puts(buf);
    log.Change(Phase::Transition,{760000,51000000,99,4});
    log.Change(Phase::Awake,{761000,51000000,99,4});
    assert(log.At(4).sleep_us==51000000 && log.At(4).entries==99 && log.At(4).rejected==4);
    read(766000,battery);
    read(771000,usb);
    assert(log.At(6).covered==0 && log.At(7).external==1);
    for (int i=0;i<200;++i) log.Change(i%2?Phase::Awake:Phase::Grace,{780000+i,52000000,100,4});
    assert(log.Count()==48 && log.At(0).seq==161 && log.At(47).seq==208);
    assert(log.Report(buf,sizeof buf,"0123456789abcdef"));
}
