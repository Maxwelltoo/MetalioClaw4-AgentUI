"""Run the production speaker route and codec startup with fake time and GPIO."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

MAIN = Path(__file__).resolve().parents[2] / 'main'
STUBS = {
    'freertos/FreeRTOS.h': '#include <cstdint>\n', 'freertos/event_groups.h': '',
    'driver/i2s_std.h': 'using i2s_chan_handle_t = void*;\n',
    'driver/i2s_common.h': '#define ESP_ERROR_CHECK(x) ((void)0)\n', 'board.h': '',
    'esp_log.h': '#define ESP_LOGI(...) ((void)0)\n#define ESP_LOGW(...) ((void)0)\n',
    'settings.h': '''
inline int saved = -999;
struct Settings {
    Settings(const char*, bool) {}
    int GetInt(const char* key, int def) {
        return key[7]=='v' && saved != -999 ? saved : def;
    }
    void SetInt(const char*, int value) { saved = value; }
};
''',
    'IOExpander.hpp': '''
inline bool pa, fail_write;
inline int writes;
struct IOExpander {
    enum class Pin { PA };
    static IOExpander& getInstance() { static IOExpander io; return io; }
    int setLevel(Pin, bool on) {
        if (fail_write) return -1;
        pa = on; ++writes; return 0;
    }
};
''',
    'esp_timer.h': '''
#include <cassert>
constexpr int ESP_OK = 0;
struct esp_timer_create_args_t { void (*callback)(void*); const char* name; };
using esp_timer_handle_t = void (*)(void*);
inline esp_timer_handle_t timer_callback;
inline int64_t now, due;
inline int64_t esp_timer_get_time() { return now; }
inline int esp_timer_create(const esp_timer_create_args_t* args, esp_timer_handle_t* out) {
    timer_callback = *out = args->callback; return ESP_OK;
}
inline int esp_timer_start_once(esp_timer_handle_t, int64_t us) {
    assert(!due && us > 0); due = now + us; return ESP_OK;
}
inline void advance(int64_t us) {
    now += us;
    if (due && now >= due) { due = 0; timer_callback(nullptr); }
}
''',
}

TEST = '''
#include "audio_output_route.h"
#include "audio_codec.h"
#include "esp_timer.h"
#include "IOExpander.hpp"
#include "settings.h"
struct Dummy : AudioCodec {
    int Read(int16_t*, int) override {return 0;}
    int Write(const int16_t*, int n) override {return n;}
};
int main() {
    Dummy first; first.Start(); assert(first.output_volume() == 70);
    first.SetOutputVolume(0);
    Dummy second; second.Start(); assert(second.output_volume() == 0);
    saved = -1; second.Start(); assert(second.output_volume() == 10);
    saved = 101; second.Start(); assert(second.output_volume() == 10);
    AudioOutput_SetCodecChangeHandler([](bool, AudioOutputTarget t, void*) {
        assert(AudioOutput_GetTarget()==t); // handler re-entry
    }, nullptr);
    AudioOutput_SetCodecEnabled(true);
    assert(!pa && !writes);
    bool warm;
    assert(AudioOutput_BeginWrite(0, warm) && !warm && !pa);
    AudioOutput_EndWrite();
    assert(AudioOutput_BeginWrite(40, warm) && warm && pa);
    AudioOutput_EndWrite(); advance(100000);
    assert(AudioOutput_BeginWrite(40, warm) && !warm && pa);
    advance(50000); assert(pa); // old drain fired while writing
    AudioOutput_EndWrite(); advance(120000); assert(pa);
    advance(20000); assert(!pa && writes==2);
    assert(AudioOutput_BeginWrite(40, warm) && pa);
    AudioOutput_NotifyVolumeChanged(0); assert(!pa);
    AudioOutput_EndWrite(); AudioOutput_NotifyVolumeChanged(40); assert(!pa);
    assert(AudioOutput_BeginWrite(40, warm) && pa);
    AudioOutput_EndWrite(); AudioOutput_SetStandby(true); assert(!pa);
    assert(!AudioOutput_BeginWrite(40, warm));
    AudioOutput_SetStandby(false); assert(!pa);
    AudioOutput_SetTarget(AudioOutputTarget::BluetoothSpeaker, false);
    assert(AudioOutput_BeginWrite(40, warm) && !pa); AudioOutput_EndWrite();
    AudioOutput_SetTarget(AudioOutputTarget::LocalSpeaker, false); assert(!pa);
    assert(AudioOutput_BeginWrite(40, warm) && pa);
    AudioOutput_SetTransport(false); assert(!pa); AudioOutput_EndWrite();
    AudioOutput_SetTransport(true); assert(!pa);
    fail_write = true; assert(!AudioOutput_BeginWrite(40, warm) && !pa);
    fail_write = false; assert(AudioOutput_BeginWrite(40, warm) && pa);
    AudioOutput_EndWrite(); fail_write = true;
    AudioOutput_SetCodecEnabled(false); assert(pa);
    fail_write = false; advance(500000); assert(!pa);
}
'''


class PaRoute(unittest.TestCase):
    def test_pa(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for file, text in {**STUBS, 'test.cc': TEST}.items():
                (d/file).parent.mkdir(exist_ok=True)
                (d/file).write_text(text)
            for base, name in [('audio', 'audio_codec'), ('boards/common', 'audio_output_route')]:
                for suffix in ('.cc', '.h'):
                    shutil.copyfile(MAIN/base/(name+suffix), d/(name+suffix))
            subprocess.run(['g++', '-std=c++17', '-I.', 'test.cc', 'audio_codec.cc',
                            'audio_output_route.cc', '-o', 'test'], cwd=d, check=True)
            subprocess.run(['./test'], cwd=d, timeout=4, check=True)


if __name__ == '__main__':
    unittest.main()
