#include "terminal_bindings.h"
#include "data_object.h"
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#define CHECK(x) do { if (!(x)) { fprintf(stderr, "line %d: %s (%s)\n", __LINE__, #x, terminal_bindings_error()); exit(1); } } while (0)

static int blocks, replies, reads;
static lv_obj_t *editing;
static void keyboard(lv_obj_t *field, bool show) {
    if (show) editing=field;
    else if (editing==field) editing=NULL;
}
static const char *battery(terminal_snapshot_t *out) {
    if (++reads == 2) return "stale";
    out->fields[out->count++] = (terminal_field_t){"level", 73, TERMINAL_INTEGER};
    out->fields[out->count++] = (terminal_field_t){"charging", 0, TERMINAL_BOOLEAN};
    return NULL;
}
static void *resize(void *p, size_t n) {
    if (!n) { if (p) --blocks; free(p); return NULL; }
    int fresh = !p;
    void *result = realloc(p, n);
    if (result && fresh) ++blocks;
    return result;
}
static const char *respond(unsigned n) {
    CHECK(n == 0);
    ++replies;
    return "host response";
}
static void flush(lv_display_t *d, const lv_area_t *area, uint8_t *pixels) {
    (void)area; (void)pixels;
    lv_display_flush_ready(d);
}
static int polls, released;
static void *begin(void) { polls = 0; return &polls; }
static bool poll_job(void *job, terminal_snapshot_t *out, const char **error) {
    CHECK(job == &polls && !*error);
    if (++polls < 2) return false;
    out->fields[out->count++] = (terminal_field_t){"total_kib", 4000000, TERMINAL_INTEGER};
    out->fields[out->count++] = (terminal_field_t){"free_kib", 3100000, TERMINAL_INTEGER};
    return true;
}
static void release(void *job) { CHECK(job == &polls); ++released; }
static const char *device(terminal_snapshot_t *out) {
    out->fields[out->count++] = (terminal_field_t){"width", 320, TERMINAL_INTEGER};
    out->fields[out->count++] = (terminal_field_t){"height", 240, TERMINAL_INTEGER};
    out->fields[out->count++] = (terminal_field_t){"storage", 1, TERMINAL_BOOLEAN};
    return NULL;
}
static int nas_reads, subscribed, unsubscribed, started, ended;
static bool subscribe(const char *name, bool enable) {
    CHECK(!strcmp(name, "nas.status"));
    if (enable) ++subscribed; else ++unsubscribed;
    CHECK(subscribed - unsubscribed == (int)enable);
    return true;
}
static int op;
static bool bad_text;
static cJSON *fixture;
static void *remote_begin(const char *name, const char *text, size_t n) {
    CHECK(started == ended);
    if (!strcmp(name, "session.send")) {
        CHECK(text && n == 128 && !memcmp(text, "你好", 6));
        op = 1;
    } else {
        CHECK(!text && !n);
        if (!strncmp(name, "data.", 5)) {
            op = 5;
            if (!strcmp(name, "data.test")) {
                const char raw[] = "{\"rows\":[{\"title\":\"今天\",\"x\":0.5,\"ok\":true}]}";
                fixture = terminal_parse_object(raw, sizeof(raw)-1);
            } else {
                char path[128], buf[3073];
                snprintf(path, sizeof(path), "apps/%s/fixture.json", name+5);
                FILE *file = fopen(path, "rb");
                CHECK(file);
                size_t n = fread(buf, 1, sizeof(buf), file);
                fclose(file);
                while (n && buf[n-1] <= ' ') --n;
                fixture = terminal_parse_object(buf,n);
            }
            CHECK(fixture);
        } else if (!strcmp(name, "session.recv")) op = 2;
        else { CHECK(!strcmp(name, "rpc.system.uptime")); op = 3; }
    }
    ++started;
    return &op;
}
static bool remote_poll(void *job, terminal_snapshot_t *out, const char **error) {
    CHECK(job == &op && !*error && started == ended + 1);
    if (bad_text) memset(out->text, 'x', sizeof(out->text));
    else if (op == 2) strcpy(out->text, "你好🌐");
    if (op == 5) out->object = fixture;
    if (op == 3) out->fields[out->count++] = (terminal_field_t){"seconds", 75, TERMINAL_INTEGER};
    return true;
}
static void remote_release(void *job) { CHECK(job == &op && ++ended == started); cJSON_Delete(fixture); fixture = NULL; }
static void test_remote(lv_obj_t *parent, const terminal_host_t *host) {
    const char script[] =
        "local l=require('lvgl');l.init();l.create_screen():load();local t=require('terminal');"
        "local cb=function() error('unexpected') end;"
        "assert(not t.subscribe('other'));assert(t.subscribe('nas.status'));assert(t.subscribe('nas.status'));"
        "assert(not t.request('session.recv','x',cb));assert(not t.request('session.send',cb));"
        "assert(not t.request('battery.read','x',cb));assert(not t.request('session.recv\\0x',cb));"
        "local text='你好';for i=1,122 do text=text..'a' end;"
        "for _,x in ipairs({false,7,'',text..'a','a\\0b','\\x80','\\xc0\\x80','\\xe0\\x80\\x80',"
        "'\\xed\\xa0\\x80','\\xf4\\x90\\x80\\x80','\\xf0\\x90','\\xc2x'}) do "
        "local ok,err=t.request('session.send',x,cb);assert(not ok and err=='invalid_argument') end;"
        "assert(t.request('session.send',text,function(d,e) assert(not e and d and not d.text);"
        "assert(t.request('session.recv',function(v,r) assert(not r and v.text=='你好🌐');"
        "assert(t.request('rpc.system.uptime',function(u,err) assert(not err and u.seconds==75);t.exit() end)) end)) end));"
        "local ok,e=t.request('battery.read',cb);assert(not ok and e=='busy')";
    CHECK(terminal_bindings_start(parent, script, strlen(script), host, NULL, 0));
    terminal_bindings_stop(); terminal_bindings_stop();
    CHECK(ended == 1 && unsubscribed == 1 && !blocks);
    CHECK(terminal_bindings_start(parent, script, strlen(script), host, NULL, 0));
    for (int n = 0; n < 3; ++n) { lv_tick_inc(20); lv_timer_handler(); }
    CHECK(ended == 4 && unsubscribed == 2 && !blocks && !*terminal_bindings_error());
    const char timeout[] = "local l=require('lvgl');l.init();l.create_screen():load();local t=require('terminal');"
        "assert(t.request('session.recv',function(v,e) assert(not v and e=='timeout');t.exit() end))";
    CHECK(terminal_bindings_start(parent, timeout, strlen(timeout), host, NULL, 0));
    lv_tick_inc(5000); lv_timer_handler();
    CHECK(ended == 5 && !blocks && !*terminal_bindings_error());
    bad_text = true;
    const char invalid[] = "local l=require('lvgl');l.init();l.create_screen():load();local t=require('terminal');"
        "assert(t.request('session.recv',function(v,e) assert(not v and e=='invalid_text');t.exit() end))";
    CHECK(terminal_bindings_start(parent, invalid, strlen(invalid), host, NULL, 0));
    lv_tick_inc(20); lv_timer_handler();
    CHECK(ended == 6 && !blocks && !*terminal_bindings_error());
    bad_text = false;
    const char broken[] = "assert(require('terminal').subscribe('nas.status'));error('boot')";
    CHECK(!terminal_bindings_start(parent, broken, strlen(broken), host, NULL, 0));
    CHECK(unsubscribed == 3 && !blocks);
}
static const char *nas(terminal_snapshot_t *out) {
    CHECK(subscribed == unsubscribed + 1);
    if (++nas_reads == 1) return "offline";
    if (nas_reads == 3) return "stale";
    out->fields[out->count++] = (terminal_field_t){"age_s", 3, TERMINAL_INTEGER};
    out->fields[out->count++] = (terminal_field_t){"cpu", 92, TERMINAL_INTEGER};
    return NULL;
}
int main(int argc, char **argv) {
    lv_init();
    lv_display_t *d = lv_display_create(320, 240);
    static uint32_t pixels[320 * 20];
    lv_display_set_buffers(d, pixels, NULL, sizeof(pixels), LV_DISPLAY_RENDER_MODE_PARTIAL);
    lv_display_set_flush_cb(d, flush);
    lv_obj_t *parent = lv_screen_active();
    const terminal_async_t ops = {begin, poll_job, release};
    const terminal_capability_t providers[] = {{"battery.read", battery, NULL},
        {"device.info", device, NULL}, {"storage.info", NULL, &ops}, {"nas.status", nas, NULL}};
    terminal_host_t host = {.resize=resize, .reply=respond, .capabilities=providers, .count=4};
    const char script[] = "local lv=require('lvgl');lv.init();local s=lv.create_screen();s:load();"
        "assert(require('terminal').request(function(v) assert(v=='host response') end))";
    for (int i = 0; i < 30; ++i) {
        CHECK(terminal_bindings_start(parent, script, strlen(script), &host, NULL, 0));
        CHECK(!terminal_bindings_start(parent, script, strlen(script), NULL, NULL, 0));
        lv_tick_inc(300);
        lv_timer_handler();
        CHECK(terminal_bindings_alive() && replies == i + 1);
        terminal_bindings_stop();
        CHECK(!blocks && !lv_obj_get_child_count(parent));
    }
    CHECK(!terminal_bindings_start(parent, "!", 1, &host, NULL, 0));
    CHECK(!blocks && !lv_obj_get_child_count(parent));
    const char offline[] = "assert(not require('terminal').request(function() end));require('terminal').exit()";
    CHECK(terminal_bindings_start(parent, offline, strlen(offline), NULL, NULL, 0));
    CHECK(!terminal_bindings_alive());
    const char request[] =
        "local l=require('lvgl');l.init();l.create_screen():load();local t=require('terminal');"
        "local ok,e=t.request('missing',function()end);assert(not ok and e=='unsupported');"
        "assert(t.request('battery.read',function(d,err) "
        "assert(d.level==73 and d.charging==false and d.current_ma==nil and not err);"
        "assert(t.request('battery.read',function(v,r) assert(not v and r=='stale'); t.exit() end)) end));"
        "ok,e=t.request('battery.read',function()end);assert(not ok and e=='busy')";
    CHECK(terminal_bindings_start(parent, request, strlen(request), &host, NULL, 0));
    terminal_bindings_stop();
    lv_tick_inc(20); lv_timer_handler();
    CHECK(reads == 0 && !blocks);
    CHECK(terminal_bindings_start(parent, request, strlen(request), &host, NULL, 0));
    CHECK(reads == 0);
    lv_tick_inc(20); lv_timer_handler();
    CHECK(reads == 1 && terminal_bindings_alive());
    lv_tick_inc(20); lv_timer_handler();
    CHECK(reads == 2 && !terminal_bindings_alive() && !blocks && !*terminal_bindings_error());
    const char delayed[] =
        "local l=require('lvgl');l.init();l.create_screen():load();local t=require('terminal');"
        "assert(t.request('storage.info',function(v,e) assert(v.free_kib==3100000 and not e); t.exit() end))";
    CHECK(terminal_bindings_start(parent, delayed, strlen(delayed), &host, NULL, 0));
    lv_tick_inc(20); lv_timer_handler();
    CHECK(polls == 1 && released == 0 && terminal_bindings_alive());
    terminal_bindings_stop();
    CHECK(released == 1 && !blocks);
    CHECK(terminal_bindings_start(parent, delayed, strlen(delayed), &host, NULL, 0));
    for (int i = 0; i < 2; ++i) { lv_tick_inc(20); lv_timer_handler(); }
    CHECK(released == 2 && !blocks && !*terminal_bindings_error());
    const char timeout[] =
        "local l=require('lvgl');l.init();l.create_screen():load();local t=require('terminal');"
        "assert(t.request('storage.info',function(v,e) assert(not v and e=='timeout'); t.exit() end))";
    CHECK(terminal_bindings_start(parent, timeout, strlen(timeout), &host, NULL, 0));
    lv_tick_inc(5100); lv_timer_handler();
    CHECK(released == 3 && polls == 0 && !blocks && !*terminal_bindings_error());
    const char legacy[] = "local t=require('terminal');assert(not t.subscribe('nas.status'));"
        "assert(not t.request('session.recv',function() end));t.exit()";
    CHECK(terminal_bindings_start(parent, legacy, strlen(legacy), &host, NULL, 0));
    CHECK(!blocks);
    const terminal_remote_t remote = {subscribe, remote_begin, remote_poll, remote_release};
    host.remote = &remote;
    test_remote(parent, &host);
    host.keyboard=keyboard;
    const char input[]="local l=require('lvgl');l.init();local s=l.create_screen();s:load();"
      "local f=l.textarea(s,{text='abc',w=240,h=110});assert(f:get_text()=='abc');"
      "f:set_text('编辑');assert(f:get_text()=='编辑');assert(f:focus(true));f:focus(false);f:focus(true)";
    CHECK(terminal_bindings_start(parent,input,strlen(input),&host,NULL,0));
    CHECK(editing && !strcmp(lv_textarea_get_text(editing),"编辑"));
    terminal_bindings_stop();
    CHECK(!editing && !blocks);
    const char nested[] = "local l=require('lvgl');l.init();l.create_screen():load();local t=require('terminal');"
        "assert(not t.request('data../abc',function() end));"
        "assert(t.request('data.test',function(v,e) local r=v.rows[1];assert(r.title=='今天' and r.x==0.5 and r.ok);t.exit() end))";
    CHECK(terminal_bindings_start(parent, nested, strlen(nested), &host, NULL, 0));
    lv_tick_inc(6000); lv_timer_handler();
    CHECK(!blocks && !*terminal_bindings_error() && !fixture);
    const char *bad[] = {"{}x", "[]", "{\"x\":null}", "{\"k\":[[[[[[1]]]]]]}", "{\"k\":\"\\u0000\"}"};
    for (unsigned i=0;i<sizeof(bad)/sizeof(*bad);++i) CHECK(!terminal_parse_object(bad[i],strlen(bad[i])));
    for (int i = 1; i < argc; ++i) {
        FILE *file = fopen(argv[i], "rb");
        CHECK(file);
        char source[65537];
        size_t len = fread(source, 1, sizeof(source), file);
        CHECK(feof(file) && !ferror(file) && len < sizeof(source));
        fclose(file);
        CHECK(terminal_bindings_start(parent, source, len, &host, NULL, 0));
        for (int n = 0; n < 4; ++n) { lv_tick_inc(20); lv_timer_handler(); }
        if (strstr(argv[i], "nas-monitor")) {
            for (int n = 0; n < 3; ++n) {
                lv_tick_inc(1050); lv_timer_handler();
                lv_tick_inc(20); lv_timer_handler();
            }
            CHECK(nas_reads == 4);
        }
        CHECK(terminal_bindings_alive());
        terminal_bindings_stop();
        CHECK(!blocks && !lv_obj_get_child_count(parent));
    }
    CHECK(subscribed == unsubscribed);
    lv_deinit();
    return 0;
}
