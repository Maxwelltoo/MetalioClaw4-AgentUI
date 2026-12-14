// UI-thread-only controller. Recording never starts a cloud transaction by itself.
const char* SpeechControl(const char* action,const char* value,const char** text) {
    enum Mode { Idle, Armed, Recording, Captured, Waiting, Playing };
    static Mode mode=Idle;
    static int64_t started=0;
    static std::string transcript;
    auto cancel=[&]{
        if (transfer) transfer->header.cancelled=true;
        VoiceCancel();mode=Idle;transcript.clear();
    };
    if (!strcmp(action,"cancel") || StandbyView::IsScreenOff()) cancel();
    else if (!strcmp(action,"record") || !strcmp(action,"arm") || !strcmp(action,"speak")) transcript.clear();
    if (!strcmp(action,"tick") && mode!=Armed && !(transfer && transfer->header.cancelled)) return "idle";
    if (transfer && transfer->done.load()) {
        auto* job=transfer;transfer=nullptr;
        bool valid=mode==Waiting && !job->header.cancelled && job->generation==revision.load();
        if (valid) {
            mode=Idle;
            if (job->ok && job->header.op==7) transcript=std::move(job->text);
            else if (job->ok && VoicePlay(std::move(job->pcm))) mode=Playing;
            else { delete job;return "error"; }
        }
        delete job;
    }
    if (!strcmp(action,"cancel") || StandbyView::IsScreenOff()) return "idle";
    if (mode==Playing && !VoicePlaying()) mode=Idle;
    if (mode==Recording && esp_timer_get_time()-started>=15000000) mode=Captured;
    if (!strcmp(action,"arm")) {
        if (mode!=Idle || !VoiceArm(true)) return "unavailable";
        mode=Armed;
    } else if (!strcmp(action,"record") || (mode==Armed && VoiceTriggered())) {
        if (mode!=Armed && mode!=Idle) return "busy";
        if (mode==Armed) VoiceArm(false);
        if (!VoiceRecord()) { cancel();return "unavailable"; }
        started=esp_timer_get_time();mode=Recording;
    } else if (!strcmp(action,"finish")) {
        if (mode!=Recording && mode!=Captured) return "idle";
        if (!StartSpeech(nullptr)) { cancel();return "error"; }
        mode=Waiting;
    } else if (!strcmp(action,"speak")) {
        if (mode!=Idle || !value || strlen(value)!=12 || !StartSpeech(value)) return "unavailable";
        mode=Waiting;
    }
    if (!transcript.empty() && text) { *text=transcript.c_str();return "result"; }
    const char* names[]={"idle","armed","recording","captured","waiting","playing"};
    return names[mode];
}
