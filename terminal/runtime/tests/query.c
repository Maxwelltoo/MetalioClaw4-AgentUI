// Native Lua -> production op5 framing -> test_queries.py -> production JSON parser.
#include "terminal_bindings.h"
#include "data_request.h"
#include "data_object.h"
#include <stdio.h>
#include <stdlib.h>
#define CHECK(x) do { if (!(x)) { fprintf(stderr, "query:%d: %s (%s)\n", __LINE__, #x, terminal_bindings_error()); exit(1); } } while (0)
static cJSON *reply;
static bool active;
static void *begin(const char *name, const char *text, size_t n) {
    char wire[128];
    CHECK(!active && !strncmp(name,"data.",5));
    size_t len=terminal_data_request(wire,name+5,text,n);
    CHECK(len && len<=128);
    putchar((int)len);
    CHECK(fwrite(wire,1,len,stdout)==len && !fflush(stdout));
    active=true;
    return &active;
}
static bool poll(void *job, terminal_snapshot_t *out, const char **why) {
    CHECK(job==&active && active);
    static const char *errors[]={NULL,"unavailable","denied","empty","busy"};
    int status=getchar();
    CHECK(status>=0 && status<=4);
    *why=errors[status];
    char buf[3074];
    CHECK(fgets(buf,sizeof(buf),stdin));
    size_t n=strlen(buf);
    CHECK(n && buf[n-1]=='\n');
    if (!*why) {
        reply=terminal_parse_object(buf,n-1);
        CHECK(reply);
        out->object=reply;
    }
    return true;
}
static void release(void *job) {
    CHECK(active && job==&active);
    cJSON_Delete(reply); reply=NULL; active=false;
}
static void flush(lv_display_t *d,const lv_area_t *a,uint8_t *p) {
    (void)a; (void)p; lv_display_flush_ready(d);
}
int main(int argc, char **argv) {
    CHECK(argc==2 || argc==3);
    FILE *f=fopen(argv[1],"rb");CHECK(f);
    char script[32769];
    size_t size=fread(script,1,sizeof(script),f);
    CHECK(feof(f) && !ferror(f) && size<sizeof(script));fclose(f);
    lv_init();
    lv_display_t *d=lv_display_create(720,720);
    static uint32_t pixels[720*20];
    lv_display_set_buffers(d,pixels,NULL,sizeof(pixels),LV_DISPLAY_RENDER_MODE_PARTIAL);
    lv_display_set_flush_cb(d,flush);
    const terminal_remote_t remote={NULL,begin,poll,release};
    terminal_host_t host={.remote=&remote};
    CHECK(terminal_bindings_start(lv_screen_active(),script,size,&host,NULL,0));
    if (argc==3) {
        // Query demo children: header, hint, room, four rows, back, first, next.
        lv_obj_t *root=lv_obj_get_child(lv_screen_active(),0);
        const int demo[]={9,3,7,2,8,7,-1};
        // Panel: header, note, rooms, refresh, back, previous, next, then rows.
        const int panel[]={6,7,4,5,2,7,6,6,3,4,4,-1};
        const int *buttons=!strcmp(argv[2],"smart-home") ? panel : demo;
        for(unsigned i=0;buttons[i]>=0;i++) {
            for(int n=0;n<4;n++){lv_tick_inc(20);lv_timer_handler();}
            CHECK(terminal_bindings_alive() && !active);
            lv_obj_t *b=lv_obj_get_child(root,buttons[i]);
            CHECK(b && !lv_obj_has_flag(b,LV_OBJ_FLAG_HIDDEN));
            lv_obj_send_event(b,LV_EVENT_CLICKED,NULL);
        }
    }
    for(int i=0;i<100 && terminal_bindings_alive();++i){lv_tick_inc(20);lv_timer_handler();}
    CHECK(!*terminal_bindings_error() && !active && !terminal_bindings_alive());
    return 0;
}
