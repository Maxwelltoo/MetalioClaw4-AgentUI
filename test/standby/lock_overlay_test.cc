// Headless LVGL 9.3 regression. From the firmware root, pass the source
// tree used to build the native archive, e.g.:
// c++ -std=c++17 -DLV_CONF_SKIP -I managed_components/lvgl__lvgl test/standby/lock_overlay_test.cc ../out/runtime-native55/libnative_lvgl.a -o /tmp/lock-test && /tmp/lock-test
#include "../../main/display/agent_ui/apps/standby/lock_overlay.h"
#include <cassert>
#include <cstdio>

namespace {
using namespace agent_ui::lock_overlay;
lv_indev_data_t sample{};
lv_indev_t* pointer;
int presses, moves, releases, intercepted;

lv_obj_t* Box(lv_obj_t* parent, int x, int y, int size) {
    lv_obj_t* obj = lv_obj_create(parent);
    lv_obj_remove_style_all(obj);
    lv_obj_set_size(obj, size, size);
    lv_obj_set_pos(obj, x, y);
    lv_obj_remove_flag(obj, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_add_flag(obj, LV_OBJ_FLAG_CLICKABLE);
    return obj;
}
void Read(int x, bool down) {
    sample.point = {x, 654};
    sample.state = down ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED;
    lv_tick_inc(20);
    lv_indev_read(pointer);
}
void Swipe() {
    lv_obj_update_layout(lv_layer_top());
    lv_obj_update_layout(lv_layer_sys());
    lv_obj_update_layout(lv_screen_active());
    for (int x = 82; x <= 602; x += 40) Read(x, true);
    Read(602, false);
}
void Event(lv_event_t* event) {
    switch (lv_event_get_code(event)) {
        case LV_EVENT_PRESSED: ++presses; break;
        case LV_EVENT_PRESSING: ++moves; break;
        case LV_EVENT_RELEASED: ++releases; break;
        default: break;
    }
}
void Check(bool fixed) {
    presses = moves = releases = intercepted = 0;
    auto* source = lv_screen_active();
    auto* blocker = Box(lv_layer_top(), 0, 0, 720);
    lv_obj_set_style_bg_opa(blocker, LV_OPA_TRANSP, 0);
    lv_obj_add_event_cb(blocker, [](lv_event_t*) { ++intercepted; }, LV_EVENT_PRESSED, nullptr);
    auto* lock = fixed ? Create(720, 50, lv_color_black()) : Box(source, 0, 0, 720);
    auto* thumb = Box(lock, 34, 606, 96);
    lv_obj_add_event_cb(thumb, Event, LV_EVENT_ALL, nullptr);
    lv_obj_move_foreground(lock);
    Swipe();
    assert(presses == int(fixed));
    auto* black = Box(lock, 0, 0, 720);
    assert(!ThumbHit(thumb));
    lv_obj_delete(black);
    lv_obj_move_foreground(blocker);
    assert(ThumbHit(thumb) == fixed);
    Swipe();
    std::printf("%s presses=%d moves=%d releases=%d intercepted=%d\n",
                fixed ? "system" : "screen", presses, moves, releases, intercepted);
    assert(presses == (fixed ? 2 : 0) && releases == presses);
    assert(intercepted == (fixed ? 0 : 2));
    assert(!fixed || moves > 2);
    if (fixed) {
        assert(WatchSource(&source));
        auto* previous = source;
        lv_screen_load(lv_obj_create(nullptr));
        lv_obj_delete(previous);
        assert(!source && ThumbHit(thumb));
        UnwatchSource(&source);
        source = lv_screen_active();
        assert(WatchSource(&source));
        UnwatchSource(&source);
    }
    lv_obj_delete(lock);
    Swipe();
    assert(intercepted == (fixed ? 1 : 3));
    lv_obj_delete(blocker);
}
} // namespace
int main() {
    lv_init();
    auto* d = lv_display_create(720, 720);
    static uint32_t pixels[720 * 16];
    lv_display_set_buffers(d, pixels, nullptr, sizeof pixels, LV_DISPLAY_RENDER_MODE_PARTIAL);
    lv_display_set_flush_cb(d, [](lv_display_t* disp, const lv_area_t*, uint8_t*) { lv_display_flush_ready(disp); });
    pointer = lv_indev_create();
    lv_indev_set_type(pointer, LV_INDEV_TYPE_POINTER);
    lv_indev_set_read_cb(pointer, [](lv_indev_t*, lv_indev_data_t* data) { *data = sample; });
    Check(false);
    Check(true);
    lv_deinit();
}
