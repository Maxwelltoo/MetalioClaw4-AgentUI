#pragma once

#include <atomic>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <memory>
#include <vector>

#include "camera_contract.h"

namespace agent_ui::camera {

class CaptureBackend {
public:
    using EventSink = std::function<void(const Event&)>;

    CaptureBackend();
    enum class Mode { Interactive, Remote };
    explicit CaptureBackend(Mode mode);
    ~CaptureBackend();

    void SetEventSink(EventSink sink);
    bool PrepareBuffers();
    void Start(uint32_t generation);
    std::shared_ptr<const PreviewFrame> TakeRemote(uint32_t generation, bool (*cancelled)(), void (*shutter)());
    void Stop();
    void Capture();
    void Resume();
    void SetEffect(EffectStyle style, bool dark_mode);
    void AcknowledgeFrame(uint32_t generation, int buffer_index);

    std::shared_ptr<const PreviewFrame> CurrentFrame(uint32_t generation) const;
    std::shared_ptr<const PreviewFrame> CopyCurrentFrame(uint32_t generation) const;
    uint32_t FrameSequence() const;
    bool WaitForFrame(uint32_t previous, uint32_t timeout_ms, bool (*cancelled)()) const;

private:
    struct Impl;
    std::shared_ptr<Impl> impl_;
};

}  // namespace agent_ui::camera

namespace agent_ui::terminal {
// Synchronous one-shot JPEG bridge for the daemon media worker. The camera
// implementation owns the capture buffers; callers own `out`.
bool CaptureStillJpeg(uint8_t* out, std::size_t capacity, std::size_t* written,
                      bool (*cancelled)(), void (*shutter)());
}  // namespace agent_ui::terminal
