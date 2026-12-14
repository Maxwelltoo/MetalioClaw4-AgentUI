// Included next to Connection so voice never exports the paired key to Lua.
struct VoiceJob {
    Job header;
    std::vector<int16_t> pcm;
    std::atomic<bool> done{false};
    bool ok=false;
    unsigned generation=0;
    std::string text;
};
VoiceJob* transfer=nullptr;  // Only the LVGL thread owns/reaps this handle.
TaskHandle_t speech_worker=nullptr;
std::atomic<VoiceJob*> queued_voice{nullptr};

bool VoiceExchange(Connection& socket,const Link& link,VoiceJob& v,const uint8_t* prefix) {
    constexpr size_t block=4096;
    static EXT_RAM_BSS_ATTR uint8_t packet[block+28];
    uint8_t aad[33];
    memcpy(aad,prefix,28);
    auto active=[&]{return !v.header.cancelled && revision.load()==v.generation && esp_timer_get_time()<v.header.deadline;};
    auto tag=[&](char direction,uint32_t seq){
        aad[28]=direction;
        uint32_t be=htonl(seq);memcpy(aad+29,&be,4);
    };
    if (v.header.op==7) {
        auto* src=reinterpret_cast<const uint8_t*>(v.pcm.data());
        size_t total=v.pcm.size()*2;
        for (size_t at=0;at<total;at+=block) {
            if (!active()) return false;
            tag('U',at/block);
            size_t size=std::min(block,total-at),written=0;
            esp_fill_random(packet,12);
            if (psa_aead_encrypt(link.key,PSA_ALG_GCM,packet,12,aad,sizeof(aad),src+at,size,packet+12,block+16,&written)!=PSA_SUCCESS ||
                written!=size+16 || !socket.Transfer(packet,size+28,true)) return false;
        }
        std::vector<int16_t>().swap(v.pcm);
    }
    timeval timeout{1,0};
    if (setsockopt(socket.fd,SOL_SOCKET,SO_RCVTIMEO,&timeout,sizeof(timeout))) return false;
    auto get=[&](uint32_t seq,uint8_t* dst,size_t bytes){
        tag('R',seq);
        size_t at=0,n=0;
        while (at<bytes+28 && active()) {
            int got=recv(socket.fd,packet+at,bytes+28-at,0);
            if (got<0 && (errno==EWOULDBLOCK || errno==EAGAIN || errno==EINTR)) continue;
            if (got<=0) return false;
            at+=got;
        }
        return at==bytes+28 && active() && psa_aead_decrypt(link.key,PSA_ALG_GCM,packet,12,aad,sizeof(aad),packet+12,bytes+16,dst,bytes,&n)==PSA_SUCCESS && n==bytes;
    };
    uint32_t size=0;
    if (!get(0,reinterpret_cast<uint8_t*>(&size),4)) return false;
    size=ntohl(size);
    if (!size) return false;
    uint8_t* dst;
    if (v.header.op==7) {
        if (size>1024) return false;
        v.text.resize(size);dst=reinterpret_cast<uint8_t*>(v.text.data());
    } else {
        if (size>960000 || size%2 || heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM)<size+65536) return false;
        v.pcm.resize(size/2);dst=reinterpret_cast<uint8_t*>(v.pcm.data());
    }
    for (size_t at=0;at<size;at+=block) if (!get(1+at/block,dst+at,std::min<size_t>(block,size-at))) return false;
    return active();
}

void SpeechTask(void*) {
    while (true) {
        ulTaskNotifyTake(pdTRUE,portMAX_DELAY);
        VoiceJob* v=queued_voice.exchange(nullptr);
        if (!v) continue;
        Link link;link.Load();
        if (link.configured && !v->header.cancelled && station->load()) {
            v->ok=Connection().Exchange(link,v->header.op,&v->header,nullptr,v);
        }
        if (link.configured) psa_destroy_key(link.key);
        v->done.store(true);
    }
}

bool StartSpeech(const char* ref) {
    if (transfer || !station || !station->load()) return false;
    if (!speech_worker && xTaskCreateWithCaps(SpeechTask,"metalio_voice",12288,nullptr,3,&speech_worker,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT)!=pdPASS) return false;
    auto* job=new(std::nothrow) VoiceJob;
    if (!job) return false;
    if (ref) {
        job->header.op=8;job->header.len=12;memcpy(job->header.message,ref,12);
    } else {
        if (!VoiceFinish(job->pcm) || job->pcm.size()<1600 || job->pcm.size()>240000) { delete job;return false; }
        job->header.op=7;job->header.len=4;
        uint32_t size=htonl(job->pcm.size()*2);memcpy(job->header.message,&size,4);
    }
    job->generation=revision.load();
    job->header.deadline=esp_timer_get_time()+60000000LL;
    transfer=job;queued_voice.store(job);xTaskNotifyGive(speech_worker);
    return true;
}
