// Included by system_keyboard.cc inside namespace agent_ui, only on K26 builds.
namespace {
#include "pinyin.generated.inc"

bool CanCompose(lv_obj_t* field) {
    return field && !lv_textarea_get_password_mode(field) && !lv_textarea_get_accepted_chars(field);
}
}  // namespace

void Keyboard::InitializePinyin() {
    // Keep the complete overlay inside the bottom 320 px, including candidates.
    lv_obj_set_pos(keyboard_, 0, 56);
    lv_obj_set_height(keyboard_, 262);
    lv_obj_set_style_pad_bottom(keyboard_, 12, LV_PART_MAIN);
    language_ = lv_button_create(root_);
    lv_obj_remove_style_all(language_);
    lv_obj_remove_flag(language_, LV_OBJ_FLAG_CLICK_FOCUSABLE);
    lv_obj_set_size(language_, 96, 48);
    lv_obj_set_pos(language_, 10, 5);
    lv_obj_set_style_radius(language_, 7, 0);
    lv_obj_set_style_bg_opa(language_, LV_OPA_COVER, 0);
    lv_obj_add_event_cb(language_, ToggleLanguage, LV_EVENT_CLICKED, this);
    language_label_ = lv_label_create(language_);
    lv_obj_set_style_text_font(language_label_, fonts::Medium(), 0);
    lv_obj_center(language_label_);

    // One IME per keyboard. LVGL 9.3 owns and deletes its attached keyboard and
    // candidate matrix in its destructor, so never delete it on language changes.
    ime_ = lv_ime_pinyin_create(root_);
    lv_ime_pinyin_set_keyboard(ime_, keyboard_);
    // 9.3's setter lacks const; init_pinyin_dict only reads the table.
    lv_ime_pinyin_set_dict(ime_, const_cast<lv_pinyin_dict_t*>(kSimplified));
    lv_ime_pinyin_set_mode(ime_, LV_IME_PINYIN_MODE_K26);
    candidates_ = lv_ime_pinyin_get_cand_panel(ime_);
    lv_obj_set_align(candidates_, LV_ALIGN_TOP_LEFT);
    lv_obj_set_pos(candidates_, 110, 2);
    lv_obj_set_size(candidates_, metrics::kDisplaySize - 116, 54);
    lv_obj_set_style_pad_all(candidates_, 1, LV_PART_MAIN);
    lv_obj_set_style_text_font(ime_, fonts::Medium(), LV_PART_MAIN);
    lv_obj_set_style_text_font(candidates_, fonts::Medium(), LV_PART_ITEMS);
    lv_obj_add_event_cb(candidates_, ValidateCandidate,
        static_cast<lv_event_code_t>(LV_EVENT_VALUE_CHANGED | LV_EVENT_PREPROCESS), this);
    lv_obj_add_event_cb(keyboard_, AfterPinyinKey, LV_EVENT_VALUE_CHANGED, this);
}

void Keyboard::ResetPinyin() {
    if (!ime_) return;
    // LVGL 9.3 has no public reset. Never leave a stale replacement count or
    // a visible panel when the current prefix no longer matches the dictionary.
    auto* state = reinterpret_cast<lv_ime_pinyin_t*>(ime_);
    state->ta_count = state->py_page = state->cand_num = 0;
    state->cand_str = nullptr;
    std::memset(state->input_char, 0, sizeof(state->input_char));
    composition_end_ = 0;
    lv_obj_add_flag(candidates_, LV_OBJ_FLAG_HIDDEN);
}

void Keyboard::SetChinese(bool enabled) {
    ResetPinyin();
    chinese_ = enabled;
    lv_label_set_text(language_label_, enabled ? "中 / 英" : "英 / 中");
    const auto& colors = Theme::Get().colors();
    lv_obj_set_style_bg_color(language_, lv_color_hex(enabled ? colors.accent_pressed : colors.raised), 0);
    lv_obj_set_style_text_color(language_label_, lv_color_hex(enabled ? colors.accent_ink : colors.text), 0);
}

void Keyboard::ToggleLanguage(lv_event_t* event) {
    auto* self = static_cast<Keyboard*>(lv_event_get_user_data(event));
    if (!CanCompose(lv_keyboard_get_textarea(self->keyboard_))) return;
    self->SetChinese(!self->chinese_);
    if (lv_keyboard_get_mode(self->keyboard_) != LV_KEYBOARD_MODE_TEXT_LOWER) {
        lv_keyboard_set_mode(self->keyboard_, LV_KEYBOARD_MODE_TEXT_LOWER);
        self->RefreshRenderCache();
    }
    PlayHaptic(HapticStrength::Light);
}

void Keyboard::FieldEvent(lv_event_t* event) {
    auto* self = static_cast<Keyboard*>(lv_event_get_user_data(event));
    if (!self->Targets(lv_event_get_target_obj(event))) return;
    if (lv_event_get_code(event) == LV_EVENT_DELETE) self->Hide();
    else self->ResetPinyin();
}

bool Keyboard::MatchesComposition() const {
    auto* field = lv_keyboard_get_textarea(keyboard_);
    auto* state = reinterpret_cast<const lv_ime_pinyin_t*>(ime_);
    if (!chinese_ || !CanCompose(field) || !state->ta_count ||
        state->ta_count >= sizeof(state->input_char) ||
        lv_textarea_get_cursor_pos(field) != composition_end_ ||
        composition_end_ < state->ta_count) return false;
    const auto* start = lv_textarea_get_text(field);
    const auto* end = start;
    for (uint32_t i = 0; i < composition_end_; ++i) {
        if (!*end) return false;
        do { ++end; } while ((*end & 0xc0) == 0x80);
    }
    return end - start >= state->ta_count &&
           std::memcmp(end - state->ta_count, state->input_char, state->ta_count) == 0;
}

void Keyboard::ValidateCandidate(lv_event_t* event) {
    auto* self = static_cast<Keyboard*>(lv_event_get_user_data(event));
    auto* panel = self->candidates_;
    const auto id = lv_buttonmatrix_get_selected_button(panel);
    if (lv_obj_has_flag(panel, LV_OBJ_FLAG_HIDDEN) || !self->MatchesComposition()) {
        self->ResetPinyin();
        lv_event_stop_processing(event);
        return;
    }
    const char* value = lv_buttonmatrix_get_button_text(panel, id);
    if (!value || !*value || *value == ' ') {
        lv_event_stop_processing(event);
        return;
    }
    lv_obj_invalidate(panel);  // 9.3 changes candidate buffers in-place on paging.
    PlayHaptic(HapticStrength::Light);
}

void Keyboard::AfterPinyinKey(lv_event_t* event) {
    auto* self = static_cast<Keyboard*>(lv_event_get_user_data(event));
    auto* state = reinterpret_cast<const lv_ime_pinyin_t*>(self->ime_);
    if (!state->cand_str || !self->MatchesComposition()) {
        lv_obj_add_flag(self->candidates_, LV_OBJ_FLAG_HIDDEN);
    }
}
