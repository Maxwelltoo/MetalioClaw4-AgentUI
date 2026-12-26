#pragma once

#include <cstdint>
#include <cstdlib>

namespace agent_ui::camera {

// Remote capture only. Sample the BGR888 preview without allocating a frame.
struct PreviewMeans {
    int r, g, b;
    int luma() const { return (77*r + 150*g + 29*b) / 256; }

    static PreviewMeans Sample(const uint8_t* data, int width, int height) {
        int r = 0, g = 0, b = 0;
        for (int y = 0; y < 16; ++y) {
            for (int x = 0; x < 20; ++x) {
                const auto* pixel = data + 3 * (((2*y+1)*height/32)*width + (2*x+1)*width/40);
                b += pixel[0];
                g += pixel[1];
                r += pixel[2];
            }
        }
        return {r/320, g/320, b/320};
    }
};

class RemoteExposure {
public:
    // Milliseconds since starting the camera, not since requesting permission.
    bool Ready(int elapsed, PreviewMeans sample) {
        if (first_ < 0) first_ = elapsed;
        // Compare to a fixed baseline so slow AE/AWB drift accumulates.
        if (last_ < 0 || elapsed - last_ > 250 ||
            std::abs(sample.r - anchor_.r) > 5 || std::abs(sample.g - anchor_.g) > 5 ||
            std::abs(sample.b - anchor_.b) > 5) {
            anchor_ = sample;
            since_ = elapsed;
        }
        last_ = elapsed;
        if (elapsed - first_ < 1000) return false;
        // The two underexposed JPEGs averaged 13/255. Only allow early
        // release for clearly illuminated, stable frames. Bound dark scenes.
        if (elapsed >= 8500) return true;
        if (elapsed - since_ < 600) return false;
        return sample.luma() >= 45 || (elapsed >= 5500 && sample.luma() >= 25);
    }
private:
    PreviewMeans anchor_{};
    int first_ = -1, last_ = -1, since_ = 0;
};

}  // namespace agent_ui::camera
