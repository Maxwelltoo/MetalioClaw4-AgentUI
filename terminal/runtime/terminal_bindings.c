/* SPDX-License-Identifier: Apache-2.0 */
#include "widgets.h"
#include "controls_data.h"
#include "data_object.h"
#include "terminal_bindings.h"
#include "lua.h"
#include "lauxlib.h"
#include "lualib.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { MAX_EVENTS = 8, VM_LIMIT = 128 * 1024 };
typedef struct {
    int ref;
    widget_arg_t arg;
    int value;
} queued_event_t;
typedef struct {
    terminal_host_t host;
    lua_State *L;
    lv_timer_t *timer;
    unsigned head, queued, sequence;
    queued_event_t events[MAX_EVENTS];
    int request;
    uint32_t requested_at, last_tick, interval;
    int periodic;
    const terminal_capability_t *provider;
    void *job;
    bool exit_requested, closing, subscribed, structured, querying;
    size_t used;
    const char *source;
    size_t length;
} session_t;
static session_t app;
static char last_error[192];

static void *default_resize(void *ptr, size_t size)
{
    if (!size) { free(ptr); return NULL; }
    return realloc(ptr, size);
}

static void *vm_alloc(void *ud, void *ptr, size_t old, size_t size)
{
    session_t *s = ud;
    if (!ptr) old = 0;
    if (!size) { s->host.resize(ptr, 0); s->used -= old; return NULL; }
    if (size > VM_LIMIT - (s->used - old)) return NULL;
    void *p = s->host.resize(ptr, size);
    if (p) s->used = s->used - old + size;
    return p;
}

static void limit(lua_State *L, lua_Debug *debug)
{
    (void)debug;
    luaL_error(L, "Lua instruction budget exceeded");
}

static void enqueue(int ref, widget_arg_t arg, int value)
{
    if (app.closing || app.exit_requested) return;
    // Coalesce previews within one gesture, never across a pending commit.
    if (ref<0) {
        for (unsigned i=app.queued;i>0;--i) {
            queued_event_t *e=&app.events[(app.head+i-1)%MAX_EVENTS];
            if (e->ref==ref) { e->value=value; return; }
            if (e->ref>0 && arg!=UI_SIGNAL) break;
        }
        if (app.queued>=MAX_EVENTS-1) return; // Leave room for release.
    }
    if (app.queued==MAX_EVENTS) return;
    app.events[(app.head+app.queued)%MAX_EVENTS]=(queued_event_t){ref,arg,value};
    ++app.queued;
}
static void on_delete(void) { app.exit_requested = true; }
static int ok(lua_State *L) { lua_pushboolean(L, 1); return 1; }
static int reject(lua_State *L, const char *reason)
{
    lua_pushboolean(L, 0);
    lua_pushstring(L, reason);
    return 2;
}
static bool valid_text(const char *text, size_t len)
{
    if (!len || len > 128) return false;
    const unsigned char *p = (const unsigned char *)text, *end = p + len;
    while (p < end) {
        unsigned c = *p++;
        if (!c) return false;
        if (c < 0x80) continue;
        if (c < 0xc2 || c > 0xf4) return false;
        int n = c < 0xe0 ? 1 : c < 0xf0 ? 2 : 3;
        if (end - p < n) return false;
        // Exclude overlong sequences, surrogates and values beyond U+10FFFF.
        if ((c == 0xe0 && *p < 0xa0) || (c == 0xed && *p >= 0xa0) ||
            (c == 0xf0 && *p < 0x90) || (c == 0xf4 && *p >= 0x90)) return false;
        while (n--) if ((*p++ & 0xc0) != 0x80) return false;
    }
    return true;
}
static int subscribe(lua_State *L)
{
    size_t len;
    const char *name = luaL_checklstring(L, 1, &len);
    if (app.exit_requested) return reject(L, "busy");
    if (lua_gettop(L) != 1 || len != sizeof("nas.status") - 1 || memcmp(name, "nas.status", len)
        || !app.host.remote || !app.host.remote->subscribe) return reject(L, "unsupported");
    if (!app.subscribed) app.subscribed = app.host.remote->subscribe("nas.status", true);
    return app.subscribed ? ok(L) : reject(L, "busy");
}
static int start_request(lua_State *L, int callback, const terminal_capability_t *provider,
                         const terminal_remote_t *remote, const char *name,
                         const char *text, size_t text_len, bool querying)
{
    lua_pushvalue(L, callback);
    app.request = luaL_ref(L, LUA_REGISTRYINDEX);
    app.querying = querying;
    app.structured = name && (!strncmp(name, "data.", 5) || !strncmp(name, "action.", 7) || !strcmp(name, "agent.inbox"));
    if (remote || (provider && provider->async_ops)) {
        app.job = remote ? remote->begin(name, text, text_len) : provider->async_ops->begin();
        if (!app.job) {
            luaL_unref(L, LUA_REGISTRYINDEX, app.request);
            app.request = LUA_NOREF;
            return reject(L, "busy");
        }
    }
    app.provider = provider;
    app.requested_at = lv_tick_get();
    return ok(L);
}
#include "query.inc"
static int request(lua_State *L)
{
    const terminal_capability_t *provider = NULL;
    const terminal_remote_t *remote = NULL;
    const char *name = NULL, *text = NULL;
    size_t text_len = 0;
    int callback = lua_gettop(L);
    if (callback < 1 || callback > 3 || !lua_isfunction(L, callback)) return reject(L, "invalid_argument");
    if (app.exit_requested || app.request != LUA_NOREF) return reject(L, "busy");
    if (callback > 1) {
        size_t len;
        name = luaL_checklstring(L, 1, &len);
        if (memchr(name, 0, len)) return reject(L, "unsupported");
        bool inbox = !strcmp(name, "agent.inbox");
        if (inbox && !app.host.inbox) return reject(L, "denied");
        bool action = len > 7 && !memcmp(name, "action.", 7);
        if (action && (len > 38 || strspn(name+7, "abcdefghijklmnopqrstuvwxyz0123456789-") != len-7))
            return reject(L, "invalid_argument");
        if (action) {
            bool declared = false;
            for (size_t i = 0; i < app.host.action_count; ++i)
                if (app.host.actions[i] && !strcmp(app.host.actions[i], name)) { declared = true; break; }
            if (!declared) return reject(L, "denied");
        }
        bool send = inbox || !strcmp(name, "session.send") || action;
        if (send) {
            if (callback != 3 || lua_type(L, 2) != LUA_TSTRING) return reject(L, "invalid_argument");
            text = lua_tolstring(L, 2, &text_len);
            if (!valid_text(text, text_len)) return reject(L, "invalid_argument");
        } else if (callback == 3) return reject(L, "invalid_argument");
        bool structured = len > 5 && len <= 36 && !memcmp(name, "data.", 5);
        if (structured && strspn(name+5, "abcdefghijklmnopqrstuvwxyz0123456789-") != len-5)
            return reject(L, "invalid_argument");
        if (structured || send || !strcmp(name, "rpc.system.uptime") || !strcmp(name, "session.recv")) {
            remote = app.host.remote;
            if (!remote || !remote->begin || !remote->poll || !remote->release) return reject(L, "unsupported");
        } else {
            for (size_t i = 0; i < app.host.count; ++i) {
                const terminal_capability_t *entry = &app.host.capabilities[i];
                if ((entry->read || entry->async_ops) && !strcmp(entry->name, name)) {
                    provider = entry;
                    break;
                }
            }
            if (!provider) return reject(L, "unsupported");
        }
    } else if (!app.host.reply) return reject(L, "unsupported");
    return start_request(L, callback, provider, remote, name, text, text_len, false);
}
static bool due(void)
{
    return app.request != LUA_NOREF && lv_tick_elaps(app.requested_at) >= (app.provider || app.job ? 1U : 250U);
}
static void release_job(void);
static void push_node(lua_State *L, const cJSON *v)
{
    if (cJSON_IsBool(v)) lua_pushboolean(L, cJSON_IsTrue(v));
    else if (cJSON_IsString(v)) lua_pushstring(L, v->valuestring);
    else if (cJSON_IsNumber(v)) {
        double n = v->valuedouble;
        if (n >= -2147483648.0 && n <= 2147483647.0 && n == (int32_t)n) lua_pushinteger(L, (int32_t)n);
        else lua_pushnumber(L, n);
    } else {
        lua_newtable(L);
        int index = 0;
        for (const cJSON *child = v->child; child; child = child->next) {
            push_node(L, child);
            if (child->string) lua_setfield(L, -2, child->string);
            else lua_rawseti(L, -2, ++index);
        }
    }
}
static void reply_snapshot(lua_State *L, const terminal_snapshot_t *data, const char *error)
{
    if (!error && app.querying) error = query_error(data->object);
    if (data->count > sizeof(data->fields) / sizeof(data->fields[0])) error = "overflow";
    if (!error && data->text[0]) {
        const char *end = memchr(data->text, 0, sizeof(data->text));
        if (!end || !valid_text(data->text, end - data->text)) error = "invalid_text";
    }
    if (error) {
        lua_pushnil(L);
        lua_pushstring(L, error);
    } else {
        if (data->object) push_node(L, data->object);
        else lua_createtable(L, 0, (int)data->count);
        for (size_t i = 0; i < data->count; ++i) {
            const terminal_field_t *field = &data->fields[i];
            if (field->type == TERMINAL_BOOLEAN) lua_pushboolean(L, field->value != 0);
            else lua_pushinteger(L, field->value);
            lua_setfield(L, -2, field->key);
        }
        if (data->text[0]) {
            lua_pushstring(L, data->text);
            lua_setfield(L, -2, "text");
        }
        lua_pushnil(L);
    }
    if (app.job) release_job();
    app.provider = NULL;
    lua_call(L, 2, 0);
}
static int every(lua_State *L)
{
    lua_Integer ms = luaL_checkinteger(L, 1);
    luaL_checktype(L, 2, LUA_TFUNCTION);
    if (ms < (app.host.inbox ? 150 : 1000) || ms > 60000 || app.interval) return reject(L, "invalid timer");
    lua_pushvalue(L, 2);
    app.periodic = luaL_ref(L, LUA_REGISTRYINDEX);
    app.last_tick = lv_tick_get();
    app.interval = (uint32_t)ms;
    return ok(L);
}
static bool periodic_due(void)
{
    return app.interval && lv_tick_elaps(app.last_tick) >= app.interval;
}
static int request_exit(lua_State *L) { app.exit_requested = true; return ok(L); }
/* Split on UTF-8 boundaries without enabling the full Lua string library. */
static int chunks(lua_State *L)
{
    size_t len;
    const char *text = luaL_checklstring(L, 1, &len);
    lua_Integer bytes = luaL_checkinteger(L, 2);
    if (bytes < 32 || bytes > 128 || len > 1024) return luaL_error(L, "chunk bounds");
    lua_newtable(L);
    for (int i = 1; len; ++i) {
        size_t n = len < (size_t)bytes ? len : (size_t)bytes;
        while (n && n < len && ((unsigned char)text[n] & 0xc0) == 0x80) --n;
        if (!valid_text(text, n)) return luaL_error(L, "invalid UTF-8");
        lua_pushlstring(L, text, n);
        lua_rawseti(L, -2, i);
        text += n;
        len -= n;
    }
    return 1;
}
static int voice(lua_State *L)
{
    const char *text = NULL;
    const char *action = luaL_checkstring(L, 1);
    const char *value = luaL_optstring(L, 2, NULL);
    if (!app.host.voice || !app.host.inbox || app.exit_requested) { lua_pushliteral(L, "unavailable"); return 1; }
    const char *state = app.host.voice(action, value, &text);
    lua_pushstring(L, state);
    if (!text) return 1;
    lua_pushstring(L, text);
    return 2;
}
static int fits(lua_State *L)
{
    size_t n;
    const unsigned char *p = (const unsigned char *)luaL_checklstring(L, 1, &n);
    size_t count = 0;
    bool content = false;
    for (size_t i = 0; i < n; ++i) {
        if ((p[i] & 0xc0) != 0x80) ++count;
        if (p[i] > 32) content = true;
    }
    lua_pushboolean(L, content && count <= 256 && n <= 1024);
    return 1;
}
const uint8_t *terminal_assets(size_t *size)
{
    *size = app.host.assets_size;
    return app.host.assets;
}
void terminal_style_button(lv_obj_t *obj)
{
    if (app.host.button) app.host.button(obj);
}
const lv_font_t *terminal_icon_font(void)
{
    return app.host.icon_font ? app.host.icon_font : LV_FONT_DEFAULT;
}
const lv_font_t *terminal_font(int index)
{
    return app.host.font ? app.host.font(index) : LV_FONT_DEFAULT;
}
static int theme(lua_State *L)
{
    static const char *names[] = {"bg","card","raised","text","muted","accent","ink","warning","danger","green"};
    static const uint32_t fallback[] = {0x101211,0x191c1a,0x222624,0xf3f2ed,0xa2a59f,0xff6d00,0x101211,0xf0b449,0xff5b51,0x5bdba0};
    const uint32_t *colors = app.host.palette ? app.host.palette : fallback;
    lua_createtable(L,0,10);
    for (size_t i=0; i<sizeof(names)/sizeof(*names); ++i) {
        lua_pushinteger(L,colors[i]);
        lua_setfield(L,-2,names[i]);
    }
    return 1;
}
static int set_ring(lua_State *L)
{
    static const char *const states[] = {"idle","working","recording","waiting","error",NULL};
    int mode = luaL_checkoption(L,1,NULL,states);
    if (app.host.ring && !app.exit_requested) app.host.ring(mode);
    return 0;
}
static int keyboard_visible(lua_State *L)
{
    lua_pushboolean(L,app.host.keyboard_visible && app.host.keyboard_visible());
    return 1;
}
static int contains(lua_State *L)
{
    const char *text=luaL_checkstring(L,1), *part=luaL_checkstring(L,2);
    lua_pushboolean(L,strstr(text,part)!=NULL);
    return 1;
}
// Parse a trailing ASCII percentage, never a number in the window name.
static int percent(lua_State *L)
{
    size_t n;
    const char *p=luaL_checklstring(L,1,&n);
    if (n>=2 && n<=256 && p[n-1]=='%') {
        size_t begin=n-1;
        while (begin && p[begin-1]!=' ') --begin;
        size_t i=begin;
        unsigned v=0;
        while (i<n-1 && p[i]>='0' && p[i]<='9' && v<=100) v=v*10+(p[i++]-'0');
        bool valid=i>begin && v<=100;
        if (i<n-1 && p[i]=='.') {
            ++i; valid=valid && i<n-1;
            for (;i<n-1;i++) if (p[i]<'0' || p[i]>'9' || (v==100 && p[i]!='0')) valid=false;
        }
        if (valid && i==n-1) {lua_pushinteger(L,v);return 1;}
    }
    lua_pushnil(L); return 1;
}
// The collector emits signed integral lows and highs in the form "16 ~ 25 C".
static int temperatures(lua_State *L)
{
    size_t n; const char *p=luaL_checklstring(L,1,&n);
    int lo,hi,used=0;
    if (n<=24 && sscanf(p,"%4d ~ %4d C%n",&lo,&hi,&used)==2 && used==(int)n &&
        lo>=-100 && hi<=100 && lo<=hi) {
        lua_pushinteger(L,lo);lua_pushinteger(L,hi);return 2;
    }
    lua_pushnil(L);return 1;
}
static int foreground(lua_State *L)
{
    lua_pushboolean(L,!app.host.foreground || app.host.foreground());
    return 1;
}
static const luaL_Reg terminal_api[] = {
    {"foreground",foreground},
    {"percent",percent}, {"temperatures",temperatures},
    {"theme",theme}, {"ring",set_ring}, {"keyboard_visible",keyboard_visible}, {"contains",contains},
    {"fits", fits},
    {"voice", voice},
    {"chunks", chunks},
    {"subscribe", subscribe}, {"every", every}, {"request", request}, {"query", query}, {"exit", request_exit}, {NULL, NULL}
};
static int module(lua_State *L)
{
    const char *name = luaL_checkstring(L, 1);
    if (!strcmp(name,"controls")) {
        lua_getfield(L,LUA_REGISTRYINDEX,name);
        if (lua_isnil(L,-1)) {
            lua_pop(L,1);
            if (luaL_loadbufferx(L,(const char *)controls_source,sizeof(controls_source),"=controls","t")!=LUA_OK)
                return lua_error(L);
            lua_call(L,0,1);
            lua_pushvalue(L,-1);
            lua_setfield(L,LUA_REGISTRYINDEX,name);
        }
        return 1;
    }
    if (strcmp(name, "lvgl") && strcmp(name, "terminal")) return luaL_error(L, "unknown module");
    lua_getfield(L, LUA_REGISTRYINDEX, name);
    return 1;
}
static int boot(lua_State *L)
{
    /* Small deterministic Lua surface. Keep IO, package, debug and loaders closed. */
    luaL_requiref(L, "_G", luaopen_base, 1);
    lua_pop(L, 1);
    luaL_requiref(L, LUA_STRLIBNAME, luaopen_string, 1);
    lua_pop(L, 1);
    luaL_requiref(L, LUA_TABLIBNAME, luaopen_table, 1);
    lua_pop(L, 1);
    luaL_requiref(L, LUA_MATHLIBNAME, luaopen_math, 1);
    lua_pop(L, 1);
    luaL_requiref(L, LUA_UTF8LIBNAME, luaopen_utf8, 1);
    lua_pop(L, 1);
    const char *omit[] = {"dofile", "loadfile", "load", "pcall", "xpcall", "setmetatable", "collectgarbage", NULL};
    for (int i = 0; omit[i]; i++) { lua_pushnil(L); lua_setglobal(L, omit[i]); }
    widgets_register(L);
    luaL_newlib(L, terminal_api); lua_setfield(L, LUA_REGISTRYINDEX, "terminal");
    lua_pushcfunction(L, module); lua_setglobal(L, "require");
    if (luaL_loadbufferx(L, app.source, app.length, "=terminal", "t") != LUA_OK) return lua_error(L);
    lua_call(L, 0, 0);
    if (!widgets_loaded() && !app.exit_requested) return luaL_error(L, "missing screen:load()");
    return 0;
}

// A pending job without a local provider belongs to the remote transport.
static void release_job(void)
{
    if (app.provider) app.provider->async_ops->release(app.job);
    else app.host.remote->release(app.job);
    app.job = NULL;
}
static int dispatch(lua_State *L)
{
    if (app.queued) {
        queued_event_t event=app.events[app.head];
        lua_rawgeti(L, LUA_REGISTRYINDEX, abs(event.ref));
        app.head = (app.head + 1) % MAX_EVENTS;
        --app.queued;
        if (event.arg==UI_NUMBER) lua_pushinteger(L,event.value);
        if (event.arg==UI_BOOLEAN) lua_pushboolean(L,event.value);
        lua_call(L, event.arg==UI_SIGNAL ? 0 : 1, 0);
    }
    if (!app.exit_requested && periodic_due()) {
        app.last_tick = lv_tick_get();
        lua_rawgeti(L, LUA_REGISTRYINDEX, app.periodic);
        lua_call(L, 0, 0);
    }
    if (!app.exit_requested && due()) {
        terminal_snapshot_t data = {0};
        const char *error = NULL;
        bool snapshot = app.provider || app.job;
        if (app.job) {
            bool (*poll)(void *, terminal_snapshot_t *, const char **) =
                app.provider ? app.provider->async_ops->poll : app.host.remote->poll;
            if (lv_tick_elaps(app.requested_at) >= (app.structured ? 18000U : 5000U)) error = "timeout";
            else if (!poll(app.job, &data, &error)) return 0;
        } else if (app.provider) error = app.provider->read(&data);
        lua_rawgeti(L, LUA_REGISTRYINDEX, app.request);
        luaL_unref(L, LUA_REGISTRYINDEX, app.request);
        app.request = LUA_NOREF;
        if (snapshot) reply_snapshot(L, &data, error);
        else {
            lua_pushstring(L, app.host.reply(app.sequence++));
            lua_call(L, 1, 0);
        }
    }
    return 0;
}
static bool invoke(lua_CFunction fn)
{
    lua_State *L = app.L;
    lua_sethook(L, limit, LUA_MASKCOUNT, 50000);
    lua_pushcfunction(L, fn);
    int status = lua_pcall(L, 0, 0, 0);
    lua_sethook(L, NULL, 0, 0);
    if (status == LUA_OK) return true;
    const char *msg = lua_type(L, -1) == LUA_TSTRING ? lua_tostring(L, -1) : "Lua callback failed";
    snprintf(last_error, sizeof(last_error), "%s", msg);
    return false;
}
static void tick(lv_timer_t *timer)
{
    if (timer != app.timer || app.closing) return;
    if (!app.exit_requested && (app.queued || due() || periodic_due())) {
        if (!invoke(dispatch)) app.exit_requested = true;
    }
    if (app.exit_requested) terminal_bindings_stop();
}
void terminal_bindings_stop(void)
{
    if (app.closing || !app.L) return;
    app.closing = true;
    if (app.host.ring) app.host.ring(0);
    if (app.host.voice) app.host.voice("cancel", NULL, NULL);
    if (app.timer) lv_timer_delete(app.timer);
    if (app.job) release_job();
    if (app.subscribed) app.host.remote->subscribe("nas.status", false);
    widgets_detach();
    lua_close(app.L);
    memset(&app, 0, sizeof(app));
}
bool terminal_bindings_alive(void) { return app.L && !app.closing && !app.exit_requested; }
const char *terminal_bindings_error(void) { return last_error; }

bool terminal_bindings_start(lv_obj_t *parent, const char *script, size_t len,
                             const terminal_host_t *host, char *error, size_t error_size)
{
    if (error && error_size) error[0] = 0;
    if (app.L) {
        if (error && error_size) snprintf(error, error_size, "session active");
        return false;
    }
    last_error[0] = 0;
    if (!parent || !script || !len || len > 65536) {
        snprintf(last_error, sizeof(last_error), "invalid parent or source length");
        goto fail;
    }
    app.host = host ? *host : (terminal_host_t){0};
    if (!app.host.resize) app.host.resize = default_resize;
    app.request = LUA_NOREF;
#if LUA_VERSION_NUM >= 505
    app.L = lua_newstate(vm_alloc, &app, luaL_makeseed(NULL));
#else
    app.L = lua_newstate(vm_alloc, &app);
#endif
    if (!app.L) goto oom;
    if (!widgets_attach(parent, enqueue, on_delete)) goto oom;
    widgets_keyboard(app.host.keyboard);
    app.source = script; app.length = len;
    if (!invoke(boot)) goto fail;
    app.source = NULL;
    if (app.exit_requested) { terminal_bindings_stop(); return true; }
    app.timer = lv_timer_create(tick, 10, NULL);
    if (app.timer) return true;
oom:
    snprintf(last_error, sizeof(last_error), "Lua allocation failed");
fail:
    terminal_bindings_stop();
    if (error && error_size) snprintf(error, error_size, "%s", last_error);
    return false;
}
