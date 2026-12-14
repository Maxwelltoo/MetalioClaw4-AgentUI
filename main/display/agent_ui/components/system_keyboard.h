#pragma once

#include "render_snapshot_buffer.h"
#include "lvgl.h"

namespace agent_ui {

class Keyboard {
public:
    static Keyboard& Get();

    void Initialize();
    void Bind(lv_obj_t* textarea, const char* field_name = nullptr,
              lv_keyboard_mode_t mode = LV_KEYBOARD_MODE_TEXT_LOWER);
    void Show(lv_obj_t* textarea, const char* field_name = nullptr,
              lv_keyboard_mode_t mode = LV_KEYBOARD_MODE_TEXT_LOWER);
    void Hide();
    bool visible() const;
    bool Targets(lv_obj_t* field) const {
        return keyboard_ && field && lv_keyboard_get_textarea(keyboard_) == field;
    }
#ifdef METALIO_DEV_SERVER
    lv_obj_t* OverlayFor(lv_obj_t* screen) const;
    bool ClickKey(lv_obj_t* screen, int x, int y);
#endif

private:
    Keyboard() = default;
    static void FocusCallback(lv_event_t* event);
    static void KeyboardCallback(lv_event_t* event);
    static void KeyPressedCallback(lv_event_t* event);
    static void RenderCacheCallback(lv_event_t* event);
    static void RootDeletedCallback(lv_event_t* event);
#if LV_USE_IME_PINYIN
    void InitializePinyin();
    void ResetPinyin();
    void SetChinese(bool enabled);
    bool MatchesComposition() const;
    static void ToggleLanguage(lv_event_t* event);
    static void ValidateCandidate(lv_event_t* event);
    static void AfterPinyinKey(lv_event_t* event);
    static void FieldEvent(lv_event_t* event);
    lv_obj_t* ime_ = nullptr;
    lv_obj_t* candidates_ = nullptr;
    lv_obj_t* language_ = nullptr;
    lv_obj_t* language_label_ = nullptr;
    uint32_t composition_end_ = 0;
    bool chinese_ = false;
#endif
    void ApplyTheme();
    void RefreshRenderCache();
    void ReleaseRenderCache();

    lv_obj_t* root_ = nullptr;
    lv_obj_t* keyboard_ = nullptr;
    RenderSnapshotBuffer render_snapshot_;
    bool render_cache_ready_ = false;
    bool taking_snapshot_ = false;
    lv_keyboard_mode_t cached_mode_ = LV_KEYBOARD_MODE_TEXT_LOWER;
};

}  // namespace agent_ui
