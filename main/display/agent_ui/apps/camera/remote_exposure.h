#pragma once

#include <cstdint>
#include <cstdlib>

namespace agent_ui::camera {

// Remote capture only. Sample the packed RGB565 stream in place.
struct PreviewMeans {
    int r, g, b;
    int luma() const { return (77*r + 150*g + 29*b) / 256; }

    static PreviewMeans Sample(const uint8_t* data, int width, int height) {
        int r = 0, g = 0, b = 0;
        for (int y = 0; y < 16; ++y) {
            for (int x = 0; x < 20; ++x) {
                const auto* pixel = data + 2 * (((2*y+1)*height/32)*width + (2*x+1)*width/40);
                const int v = pixel[0] | (pixel[1] << 8);
                b += (v & 31) * 255 / 31;
                g += ((v >> 5) & 63) * 255 / 63;
                r += (v >> 11) * 255 / 31;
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
        const int age = elapsed - first_;
        if (age < 800) return false;
        // Count from stream start so sensor setup time cannot consume the
        // exposure budget. Allow dim scenes to settle without waiting forever.
        if (age >= 3200) return true;
        if (elapsed - since_ < 440) return false;
        return sample.luma() >= 32 || (age >= 1800 && sample.luma() >= 23);
    }
private:
    PreviewMeans anchor_{};
    int first_ = -1, last_ = -1, since_ = 0;
};

}  // namespace agent_ui::camera
