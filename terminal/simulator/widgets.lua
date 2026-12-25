-- Adapter over the pinned ESP-Claw LVGL binding. Uses the board's packed MA2
-- bytes, not a separate collection of browser icons or an app-specific redraw.
local lv = require('lvgl')
assert(lv._scroll and lv._text_width and lv._control and lv._scale,'Outdated simulator: run bash build.sh in terminal/simulator')
local colors={bg=0x101211,card=0x191c1a,raised=0x222624,text=0xf3f2ed,muted=0xa2a59f,
    accent=0xff6d00,ink=0x101211,warning=0xf0b449,danger=0xff5b51,green=0x5bdba0}
local fonts,icons={},{}
local screen,ring,keyboard,visible
local containers=setmetatable({},{__mode='k'})
local listeners=setmetatable({},{__mode='k'})
local function subscribe(o,event,fn)
    local state=listeners[o]
    assert(type(fn)=='function' and not state[event],'invalid or duplicate event')
    state[event]=fn
    return true
end
local function bitmap(bytes)
    if #bytes==0 then return end
    assert(bytes:sub(1,3)=='MA2')
    local cursor=5
    for _=1,bytes:byte(4) do
        local len,w,h,n,runs,start=string.unpack('<BBBBI2',bytes,cursor)
        local name=bytes:sub(start,start+len-1)
        cursor=start+len
        local palette={}
        for i=0,n-1 do palette[i]=bytes:sub(cursor,cursor+3);cursor=cursor+4 end
        local finish=cursor+runs
        local pixels={}
        while cursor<finish do
            local code=bytes:byte(cursor);cursor=cursor+1
            local count=1+(code>>4)
            if count==16 then count=16+bytes:byte(cursor);cursor=cursor+1 end
            pixels[#pixels+1]=palette[code&15]:rep(count)
        end
        local data=table.concat(pixels)
        assert(cursor==finish and #data==w*h*4)
        icons[name]={w=w,h=h,data=data}
    end
    assert(cursor==#bytes+1)
end
bitmap(assetBytes)
local init,make=lv.init,lv.create_screen
local function font(size)
    return assert(lv.font_load('fonts/fusion-pixel-12px.ttf',{size=size,cache_size=128}))
end
lv.init=function(...)
    local ok=init(...)
    fonts.body=font(28);fonts.title=fonts.body
    lv.set_default_font(fonts.body)
    return ok
end
lv.create_screen=function(...)
    screen=make(...)
    screen:clear_flag('SCROLLABLE')
    local methods=getmetatable(screen).__index
    if not methods._metalio then
        methods._metalio=true
        local on=methods.on
        methods.on=function(o,event,fn)
            if event~='left' and event~='right' then return on(o,event,fn) end
            if not listeners[o] then
                listeners[o]={}
                lv._gesture_dir(o) -- stop gesture bubbling at the screen
                on(o,'gesture',function()
                    local callback=listeners[o][lv._gesture_dir(o)]
                    if callback then callback() end
                end)
            end
            return subscribe(o,event,fn)
        end
    end
    return screen
end
local function focus(field,show)
    if keyboard then keyboard:delete();keyboard=nil end
    visible=show
    if show then
        keyboard=lv.keyboard(screen,{w=720,h=320,textarea=field,popovers=false})
        keyboard:set_style({bg_color=colors.card,bg_opa=255,pad=6})
        keyboard:move_foreground()
        local function close() focus(field,false) end
        keyboard:on('ready',close);keyboard:on('cancel',close)
    end
end
local function displayImage(image,name)
    local i=assert(icons[name],'Unpackaged image')
    image:set_raw_argb8888(i.w,i.h,i.data)
    image:set_size(i.w,i.h)
    return lv._image_updated(image)
end
-- Only labels explicitly opted into icons may translate @tokens from text.
local iconLabels=setmetatable({},{__mode='k'})
local function checkValue(kind,value)
    if kind=='slider' then
        assert(math.type(value)=='integer' and value>=0 and value<=100,'expected integer 0..100')
    else
        assert(type(value)=='boolean','expected boolean')
    end
end
local function bindControl(o,kind,initial,on)
    lv._control(o,kind=='slider')
    local state={baseline=initial,visible=true}
    listeners[o]=state
    -- Dispatch through ESP-Claw's queue. A track tap changes value immediately
    -- before release, so use the same preview/commit path as a continuous drag.
    on(o,'value_changed',function()
        if not state.visible then return end
        local v=o:get_value()
        if kind=='slider' then
            if not state.tracking then return end
            if state.preview then state.preview(v) end
        elseif state.baseline~=v then
            state.baseline=v
            if state.commit then state.commit(v) end
        end
    end)
    if kind=='slider' then
        on(o,'pressed',function() state.tracking=state.visible end)
        on(o,'released',function()
            if not state.tracking then return end
            local v=o:get_value()
            local commit=state.baseline~=v
            state.baseline,state.tracking=v,false
            if commit and state.commit then state.commit(v) end
        end)
        on(o,'press_lost',function()
            if not state.tracking then return end
            state.tracking=false
            o:set_value(state.baseline)
            if state.preview then state.preview(state.baseline) end
        end)
    end
end
local function extend(obj,kind)
    local methods=getmetatable(obj).__index
    if methods._metalio then return end
    methods._metalio=true
    methods.show=function(o,visible)
        assert(type(visible)=='boolean')
        if visible then o:clear_flag('HIDDEN') else o:add_flag('HIDDEN') end
        if listeners[o] then
            local state=listeners[o]
            state.visible=visible
            if not visible and state.tracking then
                state.tracking=false
                o:set_value(state.baseline)
            end
        end
        return true
    end
    local style,size,set_text=methods.set_style,methods.set_size,methods.set_text
    local function caption(o,text)
        local icon=iconLabels[o]
        icon.text=text
        if icon.enabled and text:sub(1,1)=='@' then
            if lv._symbol(o,text,true) then icon.symbol=true;return true end
        end
        if icon.symbol then
            style(o,{font=icon.font or fonts.body})
            icon.symbol=false
        end
        return set_text(o,text)
    end
    methods.set_style=function(o,s)
        local icon=iconLabels[o]
        local refresh=icon and (s.icon~=nil or s.font~=nil)
        if icon and s.icon~=nil then
            assert(type(s.icon)=='boolean','icon must be boolean')
            local copy={};for k,v in pairs(s) do if k~='icon' then copy[k]=v end end
            icon.enabled=s.icon
            s=copy
        end
        if type(s.font)=='string' then
            local f=s.font=='number' and 'large' or s.font
            if not fonts[f] then
                assert(f=='small' or f=='large','unknown font')
                fonts[f]=font(f=='small' and 18 or 56)
            end
            local copy={};for k,v in pairs(s) do copy[k]=v end
            copy.font=fonts[f];s=copy
        end
        if kind=='arc' then lv._arc(o,s.bg_color,s.text_color) end
        if kind=='bar' and s.text_color then lv._progress(o,s.text_color) end
        if (kind=='slider' or kind=='switch') and s.text_color then
            lv._control(o,kind=='slider',s.text_color)
        end
        if icon and s.font then icon.font=s.font end
        local result=style(o,s)
        if refresh then caption(o,icon.text) end
        return result
    end
    if kind=='slider' or kind=='switch' then
        methods._metalioOn=methods.on
        local set=methods.set_value
        methods.set_value=function(o,v)
            checkValue(kind,v)
            local state=listeners[o]
            if state.tracking then return false end
            local ok=set(o,v,false)
            state.baseline=v
            return ok
        end
        methods.on=function(o,event,fn)
            assert(event=='commit' or (kind=='slider' and event=='preview'),'invalid control event')
            return subscribe(o,event,fn)
        end
    elseif kind=='label' then
        methods.height=lv._measure
        methods.text_width=lv._text_width
        methods.set_text=caption
        methods.set_size=function(o,w,h)
            if h=='auto' then return lv._auto(o,w) end
            return size(o,w,h)
        end
    elseif kind=='container' then
        for _,key in ipairs({'scroll_y','scroll_remaining','scrolling','content_height','scroll_to','scroll_to_bottom'}) do
            methods[key]=function(o,y) return lv._scroll(o,key,y) end
        end
    elseif kind=='textarea' then
        methods.get_text=lv._input;methods.focus=focus
    elseif kind=='image' then methods.set_src=displayImage;methods.scale=lv._scale
    elseif kind=='button' then methods.set_text=lv._symbol end
end
for _,kind in ipairs({'container','label','button','textarea','bar','image','arc','slider','switch'}) do
    local create=lv[kind]
    lv[kind]=function(parent,opts)
        local params={};for k,v in pairs(opts) do params[k]=v end
        if kind=='image' then params.src=nil end
        if kind=='textarea' then params.max_length=256 end
        if kind=='button' then params.text='' end
        if kind=='container' then params.scroll=nil end
        if kind=='bar' or kind=='arc' or kind=='slider' then params.min=0;params.max=100 end
        if kind=='slider' or kind=='switch' then
            assert(parent==screen or (lv.scroll_controls and containers[parent]),'controls require a screen or container parent')
            assert(math.type(params.w)=='integer' and math.type(params.h)=='integer' and params.w>0 and params.h>0,'control size required')
            if params.value==nil then params.value=kind=='slider' and 0 or false end
            checkValue(kind,params.value)
            if kind=='switch' then params.checked,params.value=params.value,nil end
        end
        local o=create(parent,params)
        extend(o,kind)
        if kind=='slider' or kind=='switch' then
            bindControl(o,kind,o:get_value(),o._metalioOn)
        elseif kind=='label' then iconLabels[o]={text=opts.text or ''}
        elseif kind=='container' then
            o:set_style({pad=0,border_width=0,bg_opa=0,radius=0})
            containers[o]=true
            o:set_scroll({dir='ver',scrollbar='auto'})
        elseif kind=='arc' then lv._arc(o)
        elseif kind=='image' then o:set_src(opts.src)
        elseif kind=='button' then
            o:set_style({pad=0,border_width=0,bg_opa=255})
            o:set_text(opts.text or '')
        elseif kind=='textarea' then o:on('clicked',function() if not visible then focus(o,true) end end)
        end
        return o
    end
end
local modes={idle=false,recording=colors.green,working=colors.accent,waiting=colors.warning,error=colors.danger}
local current='idle'
local function setRing(mode)
    assert(modes[mode]~=nil,'unknown ring state')
    if mode==current then return true end
    if not ring then
        ring=lv.container(screen,{x=0,y=0,w=720,h=720})
        ring:clear_flag('SCROLLABLE');ring:clear_flag('CLICKABLE')
    end
    if mode=='idle' then ring:add_flag('HIDDEN') else
        ring:set_style({border_width=5,border_color=modes[mode],radius=23})
        ring:clear_flag('HIDDEN');ring:move_foreground()
    end
    current=mode;print('RING_SIMULATED '..mode);return true
end
-- Match the bounded parsing helpers in terminal_bindings.c. Window names may
-- contain digits, so only the final space-delimited field is a percentage.
local function percent(text)
    if #text>256 then return nil end
    local field=text:match('([^ ]+)%%$')
    if not field then return nil end
    local whole,frac=field:match('^(%d+)%.(%d+)$')
    local n=tonumber(whole or field:match('^%d+$') or '')
    if n and (n<100 or n==100 and not (frac and frac:find('[1-9]'))) then return n end
    return nil
end
local function temperatures(text)
    if #text>24 then return nil end
    local lo,hi=text:match('^%s*([+-]?%d+)%s*~%s*([+-]?%d+)%s*C$')
    if not lo or #lo>4 or #hi>4 then return nil end
    lo,hi=tonumber(lo),tonumber(hi)
    if lo>=-100 and lo<=hi and hi<=100 then return lo,hi end
    return nil
end
return {theme=function() return colors end,ring=setRing,keyboard_visible=function() return not not visible end,
    percent=percent,temperatures=temperatures}
