#include "terminal_bindings.h"
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#define CHECK(x) do { if (!(x)) { fprintf(stderr, "line %d: %s (%s)\n", __LINE__, #x, terminal_bindings_error()); exit(1); } } while (0)

static int blocks, replies, reads;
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
int main(int argc, char **argv) {
    lv_init();
    lv_display_t *d = lv_display_create(320, 240);
    static uint32_t pixels[320 * 20];
    lv_display_set_buffers(d, pixels, NULL, sizeof(pixels), LV_DISPLAY_RENDER_MODE_PARTIAL);
    lv_display_set_flush_cb(d, flush);
    lv_obj_t *parent = lv_screen_active();
    const terminal_capability_t providers[] = {{"battery.read", battery}};
    const terminal_host_t host = {resize, respond, providers, 1};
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
    for (int i = 1; i < argc; ++i) {
        FILE *file = fopen(argv[i], "rb");
        CHECK(file);
        char source[65537];
        size_t len = fread(source, 1, sizeof(source), file);
        CHECK(feof(file) && !ferror(file) && len < sizeof(source));
        fclose(file);
        CHECK(terminal_bindings_start(parent, source, len, &host, NULL, 0));
        lv_tick_inc(20); lv_timer_handler();
        CHECK(terminal_bindings_alive());
        terminal_bindings_stop();
        CHECK(!blocks && !lv_obj_get_child_count(parent));
    }
    lv_deinit();
    return 0;
}
