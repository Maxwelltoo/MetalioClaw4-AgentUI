#pragma once

#include "lvgl.h"

namespace agent_ui::lock_overlay {

// The pointer searches sys, top, active screen, bottom, in that order. A
// screen child cannot outrank a transparent clickable object on the top layer.
// Keep the non-interactive status strip visible but capture input over it too.
inline lv_obj_t* Create(int size, int status_height, lv_color_t color) {
    lv_obj_t* root = lv_obj_create(lv_layer_sys());
    lv_obj_remove_style_all(root);
    lv_obj_set_size(root, size, size);
    lv_obj_set_pos(root, 0, 0);
    lv_obj_remove_flag(root, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_add_flag(root, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_t* background = lv_obj_create(root);
    lv_obj_remove_style_all(background);
    lv_obj_set_size(background, size, size - status_height);
    lv_obj_set_pos(background, 0, status_height);
    lv_obj_remove_flag(background, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_remove_flag(background, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_set_style_bg_color(background, color, LV_PART_MAIN);
    lv_obj_set_style_bg_opa(background, LV_OPA_COVER, LV_PART_MAIN);
    return root;
}

inline bool ThumbHit(lv_obj_t* thumb) {
    if (!thumb) return false;
    lv_obj_update_layout(thumb);
    lv_area_t bounds;
    lv_obj_get_coords(thumb, &bounds);
    lv_point_t center{(bounds.x1 + bounds.x2) / 2, (bounds.y1 + bounds.y2) / 2};
    return lv_indev_search_obj(lv_layer_sys(), &center) == thumb;
}

// Navigation can delete the suspended screen while the modal lock survives.
// Unregister on normal unlock so a later deletion cannot clear a new source.
inline void ForgetSource(lv_event_t* event) {
    auto** source = static_cast<lv_obj_t**>(lv_event_get_user_data(event));
    if (*source == lv_event_get_target(event)) *source = nullptr;
}
inline bool WatchSource(lv_obj_t** source) {
    return lv_obj_add_event_cb(*source, ForgetSource, LV_EVENT_DELETE, source) != nullptr;
}
inline void UnwatchSource(lv_obj_t** source) {
    if (*source) lv_obj_remove_event_cb_with_user_data(*source, ForgetSource, source);
}

}  // namespace agent_ui::lock_overlay
