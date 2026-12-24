-- Loaded on first require, once per app session, by the native and browser hosts.
local lv,t=require('lvgl'),require('terminal')
local c=t.theme()
local ui={}
local function button(parent,x,y,w,h,text,fn)
    local b=lv.button(parent,{x=x,y=y,w=w,h=h,text=text})
    b:set_style({bg_color=c.card,bg_opa=255,radius=16,text_color=c.text,font='body'})
    b:on('clicked',fn)
    return b
end
local function label(parent,x,y,w,h,text,font,color)
    local l=lv.label(parent,{x=x,y=y,w=w,h=h,text=text})
    l:set_style({font=font or 'body',text_color=color or c.text,ellipsis=true})
    return l
end

-- Segments have one selected index. Caller-driven synchronization is silent.
function ui.selector(parent,opt)
    local opts=opt.items
    local n=#opts
    assert(n>=2 and n<=5 and opt.w>=n*60 and type(opt.change)=='function')
    local self,buttons,selected={},{},nil
    function self:set_value(index)
        assert(math.type(index)=='integer' and index>=1 and index<=n)
        selected=index
        for i,b in ipairs(buttons) do
            b:set_style({bg_color=i==index and c.accent or c.card,
                         text_color=i==index and c.ink or c.text})
        end
    end
    function self:get_value() return selected end
    function self:show(on) for _,b in ipairs(buttons) do b:show(on) end end
    for i,text in ipairs(opts) do
        local x0=(i-1)*(opt.w+10)//n
        local x1=i*(opt.w+10)//n
        buttons[i]=button(parent,opt.x+x0,opt.y,x1-x0-10,opt.h,text,function()
            if selected==i then return end
            self:set_value(i)
            opt.change(i)
        end)
    end
    self:set_value(opt.value or 1)
    return self
end

-- Fixed pool of row targets. An app may bind another page without creating widgets.
function ui.list(parent,opt)
    assert(math.type(opt.rows)=='integer' and opt.rows>=1 and opt.rows<=12 and opt.h>=60)
    assert(type(opt.select)=='function')
    local self,slots,visible={},{},true
    local function render(r)
        local on=visible and r.item~=nil
        r.hit:show(on) r.text:show(on) r.value:show(on)
    end
    for i=1,opt.rows do
        local r={}
        local y=opt.y+(i-1)*(opt.h+8)
        r.hit=button(parent,opt.x,y,opt.w,opt.h,'',function()
            if visible and r.item then opt.select(r.item,i) end
        end)
        local right=opt.value_width or opt.w//3
        local top=y+(opt.h-40)//2
        r.text=label(parent,opt.x+18,top,opt.w-right-40,40,'')
        r.value=label(parent,opt.x+opt.w-right-18,top,right,40,'','body',c.muted)
        r.value:set_style({align='right'})
        slots[i]=r
        render(r)
    end
    function self:set_items(items)
        assert(type(items)=='table' and #items<=#slots,'list page too large')
        for i,r in ipairs(slots) do
            r.item=items[i]
            r.text:set_text(r.item and r.item.text or '')
            r.value:set_text(r.item and r.item.value or '')
            render(r)
        end
    end
    function self:show(on)
        visible=on
        for _,r in ipairs(slots) do render(r) end
    end
    return self
end

-- Create last, above all app content. No network calls or implied authorization.
function ui.confirm(screen)
    local self,callback,objects={},nil,{}
    local function show(on) for _,obj in ipairs(objects) do obj:show(on) end end
    local function finish(accepted)
        if not callback then return end
        local fn=callback
        callback=nil
        show(false)
        fn(accepted)
    end
    objects[1]=button(screen,0,62,720,658,'',function() end)
    objects[1]:set_style({bg_color=0x000000,bg_opa=175,radius=0})
    objects[2]=label(screen,46,175,628,383,'')
    objects[2]:set_style({bg_color=c.raised,bg_opa=255,radius=26})
    objects[3]=label(screen,78,210,564,50,'','title')
    objects[4]=label(screen,78,280,564,136,'','body',c.muted)
    objects[5]=button(screen,78,444,272,82,'取消',function() finish(false) end)
    objects[6]=button(screen,368,444,274,82,'确认',function() finish(true) end)
    objects[6]:set_style({bg_color=c.accent,text_color=c.ink})
    show(false)
    function self:open(title,body,fn)
        if callback or t.keyboard_visible() then return false,'busy' end
        assert(type(fn)=='function')
        objects[3]:set_text(title) objects[4]:set_text(body)
        callback=fn
        show(true)
        return true
    end
    function self:active() return callback~=nil end
    function self:cancel() finish(false) end
    return self
end

-- One foreground polling slot. Never submits decisions, turns on the ring or
-- edits Inbox revisions. Explicit requests already in flight take precedence.
local watcher,periodic
function ui.watch(slug,args,seconds,callback)
    if watcher then return nil,'busy' end
    assert(type(callback)=='function' and type(args)=='table' and not args.cursor)
    assert(math.type(seconds)=='integer' and seconds>=15 and seconds<=3600)
    local params={}
    for k,v in pairs(args) do params[k]=v end
    local w={remaining=0}
    local function deliver(page,err)
        if watcher~=w then return end
        w.pending=false
        if not t.foreground() then w.remaining=0 return end
        local version=page and page.revision
        if version~=w.version or err~=w.err then
            w.version,w.err=version,err
            callback(page,err)
        end
    end
    function w:poll()
        if watcher~=self or self.pending then return end
        if not t.foreground() then self.remaining=0 return end
        if self.remaining>1 then self.remaining=self.remaining-1 return end
        local ok,err=t.query(slug,params,deliver)
        if not ok and err=='busy' then self.remaining=1 return end
        self.remaining=seconds
        if ok then self.pending=true else deliver(nil,err) end
    end
    function w:stop() if watcher==self then watcher=nil end end
    if not periodic then
        local ok,err=t.every(1000,function() if watcher then watcher:poll() end end)
        if not ok then return nil,err end
        periodic=true
    end
    watcher=w
    w:poll()
    return w
end
return ui
