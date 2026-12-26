// g++ -std=c++17 terminal/tests/remote_exposure.cc -o /tmp/exposure && /tmp/exposure
#include "../../main/display/agent_ui/apps/camera/remote_exposure.h"
#include <cassert>
using namespace agent_ui::camera;

int main() {
    const uint8_t pixel[] = {0x1f, 0xfc};
    auto rgb = PreviewMeans::Sample(pixel, 1, 1);
    assert(rgb.r == 255 && rgb.g == 129 && rgb.b == 255);
    const uint8_t red[] = {0, 0xf8};
    assert(PreviewMeans::Sample(red, 1, 1).r == 255);
    RemoteExposure warm, fast, dim, dark, drift, gap, late;
    for (int ms = 0; ms <= 10000; ms += 40) {
        int level = ms < 1000 ? 13 : ms < 2000 ? 13 + (ms-1000)/10 : 113;
        bool ready = warm.Ready(ms, {level,level,level});
        if (ms < 2360) assert(!ready);
        if (ms >= 2440) assert(ready);
        assert(fast.Ready(ms, {80,90,100}) == (ms >= 800));
        assert(dim.Ready(ms, {30,30,30}) == (ms >= 1800));
        assert(dark.Ready(ms, {13,13,13}) == (ms >= 3200));
        int change = (ms/40)%40;
        assert(drift.Ready(ms, {100+change,100,160-3*change}) == (ms >= 3200));
        if (ms < 600 || ms >= 1600)
            assert(gap.Ready(ms, {100,100,100}) == (ms >= 2040));
        if (ms >= 6000) assert(late.Ready(ms, {0,0,0}) == (ms >= 9200));
    }
}
