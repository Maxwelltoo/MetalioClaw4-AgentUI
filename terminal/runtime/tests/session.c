#include "terminal_bindings.h"
#include "data_object.h"
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#define CHECK(x) do { if (!(x)) { fprintf(stderr, "line %d: %s (%s)\n", __LINE__, #x, terminal_bindings_error()); exit(1); } } while (0)

static int blocks, replies, reads;
static lv_obj_t *editing;
static int ring_mode;
static void ring(int mode) {ring_mode=mode;}
static bool keyboard_visible(void) {return editing!=NULL;}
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
static int nas_requests, nas_reads, subscribed, unsubscribed, started, ended;
static bool subscribe(const char *name, bool enable) {
    CHECK(!strcmp(name, "nas.status"));
    if (enable) ++subscribed; else ++unsubscribed;
    CHECK(subscribed - unsubscribed == (int)enable);
    return true;
}
static const char *speech_state = "idle";
static const char *fake_voice(const char *action, const char *value, const char **text) {
    (void)value;
    if (!strcmp(action, "cancel")) speech_state="idle";
    if (!strcmp(action, "arm")) speech_state="armed";
    if (!strcmp(action, "speak")) speech_state="playing";
    if (!strcmp(action, "record")) speech_state="recording";
    if (!strcmp(action, "finish")) speech_state="waiting";
    if (!strcmp(action, "poll") && !strcmp(speech_state,"waiting")) {
        *text="转写";
        speech_state="result";
    }
    return speech_state;
}
static void press_key(lv_obj_t *root, int index) {
    lv_obj_t *target=lv_obj_get_child(root,4+index);
    lv_obj_update_layout(root);
    CHECK(target && !lv_obj_has_flag(target,LV_OBJ_FLAG_HIDDEN) && lv_obj_get_x(target)<720 && lv_obj_get_y(target)>=62);
    lv_obj_send_event(target,LV_EVENT_CLICKED,NULL);
    for (int n=0;n<3;n++) {lv_tick_inc(20);lv_timer_handler();}
    CHECK(terminal_bindings_alive());
}
static unsigned parts, allowed, receipts, windows, options, configs;
static bool inbox_offline;
static bool ask;
static int op;
static int reads_home, prepares, confirms;
static bool bad_text;
static cJSON *fixture;
static void *remote_begin(const char *name, const char *text, size_t n) {
    CHECK(started == ended);
    if (!strcmp(name,"data.home-lights") || !strcmp(name,"action.smart-home")) {
        op=5;
        const char *raw;
        if (!strcmp(name,"data.home-lights")) {
            ++reads_home;
            raw="{\"lights\":[{\"entity\":\"light.demo\",\"state\":\"off\"}]}";
        } else if (strstr(text,"prepare")) {
            ++prepares;
            CHECK(n<=96 && strstr(text,"light.demo") && strstr(text,"\"on\":true"));
            raw="{\"status\":\"prepare\",\"nonce\":\"abcdefghijklmnop\",\"summary\":\"ON light.demo\"}";
        } else {
            CHECK(n<=96 && strstr(text,"confirm") && strstr(text,"abcdefghijklmnop"));
            ++confirms;
            raw="{\"status\":\"ok\",\"accepted\":true}";
        }
        fixture=terminal_parse_object(raw,strlen(raw));
        CHECK(fixture);
    } else if (!strcmp(name, "agent.inbox")) {
        op = 5;
        const char *list =
            "{\"waiting\":1,\"unread\":2,\"running\":1,\"more\":true,\"rows\":["
            "{\"ref\":\"def\",\"title\":\"读取工作区日志\",\"state\":\"waiting\",\"unread\":false},"
            "{\"ref\":\"abc\",\"title\":\"检查服务状态\",\"state\":\"end_turn\",\"unread\":true},"
            "{\"ref\":\"ghi\",\"title\":\"分析磁盘用量\",\"state\":\"interrupted\",\"unread\":true},"
            "{\"ref\":\"jkl\",\"title\":\"整理本周报告\",\"state\":\"running\",\"unread\":false}]}";
        const char *history = "{\"ref\":\"abc\",\"first\":2,\"total\":6,\"roles\":[\"user\",\"agent\",\"user\",\"agent\"],\"blocks\":[\"a\\nb\\nc\\nd\\ne\\nf\\ng\\nh\",\"a\\nb\\nc\\nd\\ne\\nf\\ng\\nh\",\"a\\nb\\nc\\nd\\ne\\nf\\ng\\nh\",\"a\\nb\\nc\\nd\\ne\\nf\\ng\\nh\"],\"state\":\"end_turn\",\"op\":\"abcdef0123456789\"}";
        const char *raw = !strncmp(text,"list ",5) ? list : history;
        if (!strncmp(text,"window ",7)) ++windows;
        if (!strcmp(text,"options abc")) {
            ++options;
            raw="{\"profile\":\"codex\",\"configOptions\":[{\"id\":\"reasoning_effort\",\"currentValue\":\"medium\","
                "\"options\":[{\"value\":\"low\"},{\"value\":\"medium\"},{\"value\":\"high\"}]}]}";
        }
        if (!strncmp(text,"config ",7)) { CHECK(!strcmp(text,"config abc reasoning_effort high")); ++configs; }
        CHECK(strncmp(text,"delete ",7));
        if (!strcmp(text,"window abc -1 8 0123456789abcdef")) ++receipts;
        if (!strncmp(text,"part ",5)) {
            CHECK(n<=128);
            if (++parts==1) {
                CHECK(strstr(text," 0 0 "));
                raw="{\"part\":0}";
            } else { CHECK(parts==2 && strstr(text," 1 1 ")); ask=true; }
        }
        if (!strcmp(text,"allow_once abc unique")) { ++allowed;ask=false; }
        if (ask) raw="{\"ref\":\"abc\",\"token\":\"unique\",\"title\":\"Demo\",\"allow\":true,\"state\":\"waiting\",\"blocks\":[\"a\"],\"first\":0,\"total\":1}";
        fixture = terminal_parse_object(raw, strlen(raw));
        CHECK(fixture);
        if (!receipts && raw==history) cJSON_AddStringToObject(fixture,"revision","0123456789abcdef");
    } else if (!strcmp(name, "session.send")) {
        CHECK(text && n == 128 && !memcmp(text, "你好", 6));
        op = 1;
    } else {
        CHECK(!text && !n);
        if (!strncmp(name, "data.", 5)) {
            if (!strcmp(name,"data.nas-monitor")) ++nas_requests;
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
    if (inbox_offline) { *error="offline"; return true; }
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
static void test_scroll(lv_obj_t *parent, const terminal_host_t *host) {
    const char script[] =
        "local l=require('lvgl');l.init();local s=l.create_screen();s:load();"
        "local c=l.container(s,{x=5,y=8,w=220,h=120,scroll='vertical'});"
        "assert(c:height()==120 and c:content_height()==0 and c:scroll_remaining()==0,'empty');"
        "local a=l.label(c,{x=0,y=0,w=80,h=1,text='a'});a:set_size(80,'auto');"
        "local h=a:height();assert(h>1 and c:content_height()==h,'short');"
        "local txt='alpha beta gamma delta epsilon zeta eta theta';a:set_text(txt);"
        "local wrapped=a:height();assert(wrapped>h,'wrap');a:set_size(195,'auto');"
        "assert(a:height()<wrapped,'resize');a:set_size(80,'auto');"
        "local b=l.button(c,{x=0,y=15000,w=80,h=40,text='end'});"
        "assert(c:content_height()==15040 and c:scroll_remaining()==14920,'range');"
        "assert(c:scroll_to(7200) and c:scroll_y()==7200 and not c:scrolling(),'offset');"
        "a:set_text(txt);a:set_size(80,'auto');b:set_pos(0,16000);"
        "assert(c:scroll_remaining()==8720 and c:scroll_y()==7200,'stable');"
        "assert(c:scroll_to_bottom() and c:scroll_y()==15920 and c:scroll_remaining()==0,'end');"
        "assert(c:scroll_to(-1) and c:scroll_y()==0,'top');"
        "assert(c:scroll_to(9999999) and c:scroll_y()==15920,'clamp');"
        "b:on('clicked',function() assert(c:scrolling() and not c:scroll_to_bottom(),'motion');"
        "require('terminal').exit() end)";
    CHECK(terminal_bindings_start(parent, script, strlen(script), host, NULL, 0));
    lv_obj_t *c=lv_obj_get_child(lv_obj_get_child(parent,0),0);
    CHECK(lv_obj_get_scroll_dir(c)==LV_DIR_VER && lv_obj_has_flag(c,LV_OBJ_FLAG_SCROLL_MOMENTUM));
    lv_obj_scroll_to_y(c,0,LV_ANIM_ON);
    CHECK(lv_obj_is_scrolling(c));
    lv_obj_send_event(lv_obj_get_child(c,1),LV_EVENT_CLICKED,NULL);
    lv_tick_inc(20); lv_timer_handler();
    CHECK(!terminal_bindings_alive() && !*terminal_bindings_error() && !blocks && !lv_obj_get_child_count(parent));
}
static lv_indev_data_t pointer;
static void read_pointer(lv_indev_t *dev, lv_indev_data_t *data) {
    (void)dev;
    data->point=pointer.point;
    data->state=pointer.state;
}
static void drag(int x, int y, int dx, int dy) {
    for (int i=0; i<=6; ++i) {
        pointer.point=(lv_point_t){x+i*dx, y+i*dy};
        pointer.state=i<6 ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED;
        lv_tick_inc(35);
        lv_timer_handler();
    }
    for (int i=0;i<5;i++) {lv_tick_inc(20);lv_timer_handler();}
    CHECK(terminal_bindings_alive() && !*terminal_bindings_error());
}
static void test_controls(lv_obj_t *parent, const terminal_host_t *host) {
    const char script[] =
        "local l=require('lvgl');l.init();local s=l.create_screen();"
        "local a=l.slider(s,{x=10,y=30,w=200,h=20,value=0});"
        "local b=l.switch(s,{x=10,y=95,w=90,h=45,value=true});"
        "local label=l.label(s,{y=170,text=''});local n=0;local p=-1;local toggle=0;"
        "s:on('right',function() error('slider triggered gesture') end);"
        "s:on('left',function() error('slider triggered gesture') end);"
        "a:on('preview',function(v) assert(math.type(v)=='integer');p=v end);"
        "a:on('commit',function(v) assert(v==p);n=n+1;label:set_text(n..'='..v) end);"
        "b:on('commit',function(v) toggle=toggle+1;assert(v==(toggle==1));label:set_text(tostring(v)) end);"
        "s:load();a:set_value(10);b:set_value(false);assert(a:get_value()==10 and not b:get_value())";
    CHECK(terminal_bindings_start(parent,script,strlen(script),host,NULL,0));
    lv_obj_update_layout(parent);
    lv_obj_t *out=lv_obj_get_child(lv_obj_get_child(parent,0),2);
    lv_indev_t *dev=lv_indev_create();
    lv_indev_set_type(dev,LV_INDEV_TYPE_POINTER);
    lv_indev_set_read_cb(dev,read_pointer);
    drag(30,40,25,0);
    CHECK(!strcmp(lv_label_get_text(out),"1=85"));
    drag(110,40,0,0);
    CHECK(!strcmp(lv_label_get_text(out),"2=50"));
    for (int i=0;i<=8;++i) {
        pointer.point=(lv_point_t){110+20*(i<=4?i:8-i),40};
        pointer.state=i<8 ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED;
        lv_tick_inc(35);lv_timer_handler();
    }
    for (int i=0;i<5;i++) {lv_tick_inc(20);lv_timer_handler();}
    CHECK(!strcmp(lv_label_get_text(out),"2=50"));
    drag(42,120,0,0);
    CHECK(!strcmp(lv_label_get_text(out),"true"));
    drag(42,120,0,0);
    CHECK(!strcmp(lv_label_get_text(out),"false"));
    lv_indev_delete(dev);
    terminal_bindings_stop();
    CHECK(!blocks && !lv_obj_get_child_count(parent));
}
static void test_scroll_controls(lv_obj_t *parent, const terminal_host_t *host) {
    const char script[] =
        "local l=require('lvgl');assert(l.scroll_controls==true);l.init();local s=l.create_screen();"
        "local v=l.container(s,{w=280,h=170,scroll='vertical'});"
        "local a=l.slider(v,{x=10,y=70,w=200,h=20,value=10});"
        "local b=l.switch(v,{x=10,y=115,w=90,h=45,value=true});"
        "l.label(v,{y=480,w=1,h=1,text=''});local out=l.label(s,{y=190,text=''});"
        "local seq='';local function add(c) seq=seq..c;out:set_text(seq) end;"
        "s:on('left',function() add('L') end);s:on('right',function() add('R') end);"
        "local preview=10;a:on('preview',function(n) preview=n end);"
        "a:on('commit',function(n) assert(n==preview);add('A'..n) end);"
        "b:on('commit',function(on) add(on and 'T' or 'F') end);s:load()";
    CHECK(terminal_bindings_start(parent,script,strlen(script),host,NULL,0));
    lv_obj_update_layout(parent);
    lv_obj_t *root=lv_obj_get_child(parent,0), *out=lv_obj_get_child(root,1);
    lv_obj_t *view=lv_obj_get_child(root,0), *slider=lv_obj_get_child(view,0), *toggle=lv_obj_get_child(view,1);
    lv_indev_t *dev=lv_indev_create();
    lv_indev_set_type(dev,LV_INDEV_TYPE_POINTER);
    lv_indev_set_read_cb(dev,read_pointer);
    // A single diagonal sample may cross both scroll and drag thresholds.
    for (int i=0;i<4;++i) {
        drag(i==2 ? 42 : 110, i==2 ? 137 : 80, i==1 ? 11 : 0, i==3 ? 14 : -13);
        if (i!=3) CHECK(lv_obj_get_scroll_y(view)>0);
        CHECK(!*lv_label_get_text(out) && lv_slider_get_value(slider)==10 && lv_obj_has_state(toggle,LV_STATE_CHECKED));
        for (int n=0;n<120 && lv_obj_is_scrolling(view);n++) {lv_tick_inc(35);lv_timer_handler();}
        CHECK(!lv_obj_is_scrolling(view));
        lv_obj_scroll_to_y(view,0,LV_ANIM_OFF);
        lv_obj_update_layout(parent);
    }
    drag(30,80,25,1);
    CHECK(!strcmp(lv_label_get_text(out),"A85") && lv_obj_get_scroll_y(view)==0);
    drag(110,80,0,0);
    drag(42,137,0,0);
    CHECK(!strcmp(lv_label_get_text(out),"A85A50F"));
    lv_indev_delete(dev);
    terminal_bindings_stop();
    CHECK(!blocks && !lv_obj_get_child_count(parent));
}

static void test_widget_budget(lv_obj_t *parent, const terminal_host_t *host) {
    const char script[] =
        "local l=require('lvgl');l.init();local s=l.create_screen();"
        "local v=l.container(s,{w=280,h=170,scroll='vertical'});local rows={};"
        "for i=1,12 do local o={y=i*144,w=200,h=22};local r={l.label(v,o),l.label(v,o),l.label(v,o),"
        "l.slider(v,o),l.switch(v,o),l.bar(v,o)};rows[i]=r;"
        "r[4]:on('commit',function(n) r[1]:set_text(n) end);r[4]:on('preview',function(n) r[2]:set_text(n) end);"
        "r[5]:on('commit',function(b) r[3]:set_text(tostring(b)) end);"
        "for j=7,11 do r[j]=l.button(v,o);r[j]:on('clicked',function() r[1]:set_text(j) end) end end;"
        "for i=1,26 do l.label(s,{text='extra'}) end;s:load()";
    CHECK(terminal_bindings_start(parent,script,strlen(script),host,NULL,0));
    CHECK(lv_obj_get_child_count(lv_obj_get_child(lv_obj_get_child(parent,0),0))==132);
    terminal_bindings_stop();
    const char overflow[] = "local l=require('lvgl');l.init();local s=l.create_screen();"
                            "for i=1,160 do l.label(s,{}) end;s:load()";
    CHECK(!terminal_bindings_start(parent,overflow,strlen(overflow),host,NULL,0));
    CHECK(strstr(terminal_bindings_error(),"no available slot"));
    CHECK(!blocks && !lv_obj_get_child_count(parent));
}

static void test_pointer(lv_obj_t *parent, const terminal_host_t *host) {
    const char script[] =
        "local l=require('lvgl');l.init();local s=l.create_screen();"
        "local v=l.container(s,{x=0,y=0,w=240,h=160,scroll='vertical'});"
        "local b=l.button(v,{x=0,y=0,w=230,h=150,text='row'});"
        "l.label(v,{y=460,w=1,h=1,text=''});local out=l.label(s,{y=170,text=''});"
        "local seq='';local function add(c) seq=seq..c;out:set_text(seq) end;"
        "b:on('clicked',function() add('C') end);"
        "s:on('left',function() add('L') end);s:on('right',function() add('R') end);s:load()";
    CHECK(terminal_bindings_start(parent,script,strlen(script),host,NULL,0));
    lv_obj_update_layout(parent);
    lv_obj_t *root=lv_obj_get_child(parent,0), *out=lv_obj_get_child(root,1);
    lv_indev_t *dev=lv_indev_create();
    lv_indev_set_type(dev,LV_INDEV_TYPE_POINTER);
    // Use the timer-driven read path used by the board, one sample per tick.
    lv_indev_set_read_cb(dev,read_pointer);
    drag(185,80,-20,0);
    drag(60,80,20,0);
    drag(100,80,0,0);
    drag(100,130,0,-15);
    CHECK(!strcmp(lv_label_get_text(out),"LRC"));
    lv_obj_t *viewport=lv_obj_get_child(root,0);
    CHECK(lv_obj_get_scroll_y(viewport)>0);
    // LVGL's throw animation retains the input device until inertia ends.
    for (int i=0;i<100 && lv_obj_is_scrolling(viewport);i++) {
        lv_tick_inc(35);
        lv_timer_handler();
    }
    CHECK(!lv_obj_is_scrolling(viewport));
    lv_indev_delete(dev);
    terminal_bindings_stop();
    CHECK(!blocks);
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
    const char polish[] =
        "local l,t=require('lvgl'),require('terminal');l.init();local s=l.create_screen();"
        "assert(t.percent('5h 99.9%')==99 and t.percent('100%')==100 and not t.percent('7d 101%'));"
        "assert(not t.percent('no data') and not t.percent('7d 100.1%'));"
        "local a,b=t.temperatures('-18 ~ 1 C');assert(a==-18 and b==1 and not t.temperatures('bad'));"
        "local x=l.arc(s,{w=80,h=80,value=1});x:set_value(78);x:show(false);x:show(true);"
        "local v=l.container(s,{w=200,h=80,scroll='vertical'});"
        "l.label(v,{w=160,y=350,h=32,text='anchor'}):set_style({align='right',ellipsis=true});"
        "v:on('scroll',function() assert(v:scroll_y()==82);t.exit() end);"
        "s:on('left',function() end);s:on('right',function() end);s:load();v:scroll_to(81);v:scroll_to(82)";
    CHECK(terminal_bindings_start(parent,polish,strlen(polish),&host,NULL,0));
    lv_tick_inc(30);lv_timer_handler();CHECK(!blocks && !*terminal_bindings_error());
    test_pointer(parent, &host);
    test_controls(parent, &host);
    test_scroll_controls(parent, &host);
    test_widget_budget(parent, &host);
    test_scroll(parent, &host);
    test_remote(parent, &host);
    host.keyboard=keyboard;host.keyboard_visible=keyboard_visible;host.ring=ring;
    const char input[]="local l=require('lvgl');l.init();local s=l.create_screen();s:load();"
      "local text='一二三四五六七八九十你好';local a=require('terminal').chunks(text,32);"
      "assert(#a==2 and #a[1]==30 and a[1]..a[2]==text);"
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
    static uint8_t assets[12289];
    const char *path=getenv("METALIO_TODAY_ASSETS");
    size_t bytes=0;
    if (path && *path) {
        FILE *f=fopen(path,"rb");CHECK(f);
        bytes=fread(assets,1,sizeof(assets),f);
        CHECK(bytes && bytes<sizeof(assets) && feof(f) && !ferror(f));fclose(f);
        host.assets=assets;host.assets_size=bytes;
        const char *icons="local l=require('lvgl');l.init();local s=l.create_screen();"
           "local i=l.image(s,{src='sun',x=1,y=2});i:set_src('rain');i:set_src('cloud');"
           "local b=l.bar(s,{value=0,w=120,h=15});b:set_value(100);"
           "local k=l.button(s,{text='@mic'});k:set_text('@back');k:set_text('OK');s:load()";
        for (int i=0;i<3;i++) {
            CHECK(terminal_bindings_start(parent,icons,strlen(icons),&host,NULL,0));
            lv_obj_t *root=lv_obj_get_child(parent,0);
            lv_refr_now(d);
            CHECK(lv_bar_get_value(lv_obj_get_child(root,1))==100);
            CHECK(!strcmp(lv_label_get_text(lv_obj_get_child(lv_obj_get_child(root,2),0)),"OK"));
            terminal_bindings_stop();CHECK(!blocks && !lv_obj_get_child_count(parent));
        }
        const char *invalid[]={"local l=require('lvgl');l.init();local s=l.create_screen();s:load();l.image(s,{src='missing'})",
            "local l=require('lvgl');l.init();local s=l.create_screen();s:load();l.bar(s,{value=0,w=120,h=15}):set_value(101)"};
        for (int i=0;i<2;i++) {
            CHECK(!terminal_bindings_start(parent,invalid[i],strlen(invalid[i]),&host,NULL,0));
            CHECK(!blocks && !lv_obj_get_child_count(parent));
        }
    }
    for (int i = 1; i < argc; ++i) {
        FILE *file = fopen(argv[i], "rb");
        CHECK(file);
        char source[65537];
        size_t len = fread(source, 1, sizeof(source), file);
        CHECK(feof(file) && !ferror(file) && len < sizeof(source));
        fclose(file);
        bool today=strstr(argv[i],"apps/today/")!=NULL;
        if (today && !bytes) { fprintf(stderr,"Today skipped: METALIO_TODAY_ASSETS not supplied\n");continue; }
        host.assets=today ? assets : NULL;host.assets_size=today ? bytes : 0;
        host.inbox = strstr(argv[i], "apps/inbox/") != NULL;
        host.voice = host.inbox ? fake_voice : NULL;
        bool home=strstr(argv[i],"examples/smart-home/")!=NULL;
        const char *actions[]={"action.smart-home"};
        host.actions=actions;host.action_count=0;
        if (home) {
            CHECK(terminal_bindings_start(parent, source, len, &host, NULL, 0));
            for(int n=0;n<4;n++){lv_tick_inc(20);lv_timer_handler();}
            lv_obj_t *root=lv_obj_get_child(parent,0);
            press_key(root,-1);
            CHECK(!prepares && !confirms && reads_home==1);
            terminal_bindings_stop();
            host.action_count=1;
        }
        CHECK(terminal_bindings_start(parent, source, len, &host, NULL, 0));
        if (home) {
            for(int n=0;n<4;n++){lv_tick_inc(20);lv_timer_handler();}
            lv_obj_t *root=lv_obj_get_child(parent,0);
            press_key(root,-1);CHECK(prepares==1 && !confirms);
            press_key(root,9);press_key(root,10);CHECK(!confirms);
            press_key(root,-1);press_key(root,10);press_key(root,10);
            CHECK(prepares==2 && confirms==1 && reads_home==3);
        }
        if (host.inbox) {
            for(int n=0;n<4;n++){lv_tick_inc(20);lv_timer_handler();}
            lv_obj_t *root=lv_obj_get_child(parent,0);
            lv_obj_t *chat=lv_obj_get_child(root,4);
            CHECK(ring_mode==3 && strstr(lv_label_get_text(lv_obj_get_child(root,1)),"未读 2"));
            CHECK(!strcmp(lv_label_get_text(lv_obj_get_child(root,19)),"新回复"));
            lv_obj_send_event(lv_obj_get_child(root,6),LV_EVENT_CLICKED,NULL);
            for(int n=0;n<5;n++){lv_tick_inc(20);lv_timer_handler();}
            CHECK(terminal_bindings_alive() && lv_obj_get_scroll_y(chat)>0);
            lv_obj_t *back=lv_obj_get_child(root,9);
            CHECK(lv_obj_get_x(back)==34 && lv_obj_get_y(back)==612);
            press_key(root,9);
            CHECK(lv_obj_has_flag(chat,LV_OBJ_FLAG_HIDDEN));
            CHECK(!strcmp(lv_label_get_text(lv_obj_get_child(root,0)),"删除会话"));
            press_key(root,6);
            CHECK(!lv_obj_has_flag(chat,LV_OBJ_FLAG_HIDDEN));
            lv_obj_scroll_to_y(chat,60,LV_ANIM_OFF);
            press_key(root,4);
            unsigned before=windows;
            for (int j=0;j<25;j++){lv_tick_inc(155);lv_timer_handler();}
            CHECK(windows==before && options==1 && !configs);
            CHECK(lv_obj_has_flag(chat,LV_OBJ_FLAG_HIDDEN));
            CHECK(lv_obj_has_flag(lv_obj_get_child(root,12),LV_OBJ_FLAG_HIDDEN));
            press_key(root,1); CHECK(!configs);
            press_key(root,3); CHECK(configs==1 && options==2);
            press_key(root,5);
            CHECK(!lv_obj_has_flag(chat,LV_OBJ_FLAG_HIDDEN));
            for(int n=0;n<5;n++){lv_tick_inc(300);lv_timer_handler();}
            CHECK(lv_obj_get_scroll_y(chat)==60 && !receipts);
            press_key(root,7);
            CHECK(editing && lv_obj_get_x(chat)==34 && lv_obj_get_height(chat)==124);
            CHECK(lv_obj_get_scroll_y(chat)==60);
            press_key(root,4);
            CHECK(!editing && ring_mode==2 && !strcmp(speech_state,"recording"));
            press_key(root,4);
            CHECK(editing && ring_mode==1 && !strcmp(speech_state,"waiting"));
            lv_textarea_set_text(editing,"手写");
            for(int i=0;i<7;i++){lv_tick_inc(155);lv_timer_handler();}
            CHECK(!strcmp(speech_state,"result"));
            CHECK(!strcmp(lv_textarea_get_text(editing),"手写"));
            press_key(root,4);
            CHECK(!strcmp(lv_textarea_get_text(lv_obj_get_child(root,3)),"手写转写"));
            press_key(root,1);
            press_key(root,7);
            CHECK(editing && !strcmp(lv_textarea_get_text(editing),"手写转写"));
            press_key(root,4);press_key(root,3);
            CHECK(!strcmp(speech_state,"idle") && editing && ring_mode==0);
            lv_textarea_set_text(editing, "");
            editing=NULL;lv_tick_inc(1050);lv_timer_handler();
            lv_obj_update_layout(root);
            CHECK(lv_obj_get_height(chat)==434);
            press_key(root,3);CHECK(!strcmp(speech_state,"playing"));
            press_key(root,3);CHECK(!strcmp(speech_state,"idle"));
            press_key(root,2);CHECK(!strcmp(speech_state,"recording") && ring_mode==2);
            press_key(root,3);CHECK(!editing && ring_mode==0);
            press_key(root,6);CHECK(!strcmp(speech_state,"armed") && !editing && ring_mode==0);
            CHECK(lv_obj_get_height(chat)==434);
            speech_state="recording"; // wake-word detector transitioned on the UI thread
            lv_tick_inc(155);lv_timer_handler();
            CHECK(ring_mode==2 && !editing);
            press_key(root,3);CHECK(!strcmp(speech_state,"armed"));
            press_key(root,2);press_key(root,4);
            CHECK(!editing && !strcmp(speech_state,"waiting"));
            for(int i=0;i<9;i++){lv_tick_inc(155);lv_timer_handler();}
            CHECK(!editing && !strcmp(speech_state,"armed") && !parts);
            press_key(root,7);CHECK(editing && !strcmp(speech_state,"idle"));
            CHECK(!strcmp(lv_textarea_get_text(editing),"转写"));
            press_key(root,1);CHECK(!strcmp(speech_state,"armed"));
            press_key(root,5);CHECK(!strcmp(speech_state,"idle"));
            press_key(root,2);CHECK(!strcmp(speech_state,"armed"));
            press_key(root,6);CHECK(!strcmp(speech_state,"idle"));
            press_key(root,7);CHECK(editing);
            char long_message[101];memset(long_message,'m',100);long_message[100]=0;
            lv_textarea_set_text(editing,long_message);
            press_key(root,2);
            for(int n=0;n<5;n++){lv_tick_inc(20);lv_timer_handler();}
            CHECK(parts==2 && !editing && ring_mode==3);
            press_key(root,7);CHECK(!allowed);
            press_key(root,7);CHECK(allowed==1 && ring_mode==0);
            press_key(root,5);CHECK(!editing);
            press_key(root,2);CHECK(terminal_bindings_alive());
            for(int n=0;n<18;n++){lv_tick_inc(155);lv_timer_handler();}
            CHECK(receipts==1);
            ask=true;
            for(int n=0;n<10;n++){lv_tick_inc(155);lv_timer_handler();}
            CHECK(ring_mode==3);
            press_key(root,7);CHECK(allowed==1); // First tap of a second, expiring approval
            inbox_offline=true;
            for(int n=0;n<10;n++){lv_tick_inc(155);lv_timer_handler();}
            CHECK(!strcmp(lv_label_get_text(lv_obj_get_child(root,1)),"连接异常"));
            ask=false; // Service restarted, permission no longer exists.
            inbox_offline=false;
            for(int n=0;n<42;n++){lv_tick_inc(155);lv_timer_handler();}
            lv_obj_update_layout(root);
            CHECK(terminal_bindings_alive() && lv_obj_get_x(chat)==34 && allowed==1 && receipts==1);
            press_key(root,7);CHECK(editing && allowed==1);
            press_key(root,1);
        }
        for (int n = 0; n < 4; ++n) { lv_tick_inc(20); lv_timer_handler(); }
        if (strstr(argv[i], "nas-monitor")) {
            for (int n = 0; n < 3; ++n) {
                lv_tick_inc(60000); lv_timer_handler();
                lv_tick_inc(20); lv_timer_handler();
            }
            CHECK(nas_requests == 4);
        }
        if (strstr(argv[i],"nas-monitor") || strstr(argv[i],"magpie")) {
            lv_obj_t *root=lv_obj_get_child(parent,0);
            for (int click=0;click<3;++click) {
                lv_obj_send_event(lv_obj_get_child(root,-1),LV_EVENT_CLICKED,NULL);
                for(int n=0;n<4;++n){lv_tick_inc(20);lv_timer_handler();}
                CHECK(terminal_bindings_alive());
            }
        }
        CHECK(terminal_bindings_alive());
        terminal_bindings_stop();
        CHECK(!blocks && !lv_obj_get_child_count(parent));
    }
    CHECK(subscribed == unsubscribed);
    lv_deinit();
    return 0;
}
