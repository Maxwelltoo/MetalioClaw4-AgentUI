// g++ -std=c++17 terminal/tests/remote_exposure.cc -o /tmp/exposure && /tmp/exposure
#include "../../main/display/agent_ui/apps/camera/remote_exposure.h"
#include <cassert>
using namespace agent_ui::camera;

int main() {
    const uint8_t bgr[] = {10, 20, 80};
    auto rgb = PreviewMeans::Sample(bgr, 1, 1);
    assert(rgb.r == 80 && rgb.g == 20 && rgb.b == 10);
    RemoteExposure warm, fast, dim, dark, drift, gap, late;
    for (int ms = 0; ms <= 10000; ms += 40) {
        int level = ms < 4000 ? 13 : ms < 5000 ? 13 + (ms-4000)/10 : 113;
        bool ready = warm.Ready(ms, {level,level,level});
        if (ms < 5500) assert(!ready);
        if (ms >= 5600) assert(ready);
        assert(fast.Ready(ms, {80,90,100}) == (ms >= 1000));
        assert(dim.Ready(ms, {30,30,30}) == (ms >= 5500));
        assert(dark.Ready(ms, {13,13,13}) == (ms >= 8500));
        int change = (ms/40)%40;
        assert(drift.Ready(ms, {100+change,100,160-3*change}) == (ms >= 8500));
        if (ms < 1000 || ms >= 1600)
            assert(gap.Ready(ms, {100,100,100}) == (ms >= 2200));
        if (ms >= 7800) assert(late.Ready(ms, {0,0,0}) == (ms >= 8800));
    }
}
