-- Minimal offline LVGL stand-in. Native tests cover layout, input and parsers.
return function(capability)
    local ui={widgets={},requests=0}
    local function create(parent,o)
        o=o or {}
        ui.widgets[#ui.widgets+1]=o
        assert(#ui.widgets<=76)
        o.parent=parent
        function o:show(v) self.hidden=not v end
        function o:set_pos(x,y) self.x=x self.y=y end
        function o:set_style(s) self.color=s.text_color or self.color end
        function o:set_size(w,h) self.w=w self.h=h end
        function o:set_text(s) self.text=s end
        function o:text_width() return #self.text*10 end
        function o:set_src(s) self.src=s end
        function o:scale(s) assert(s>=32 and s<=1024) end
        function o:set_value(v) assert(v>=0 and v<=100 and v==math.floor(v)) self.value=v end
        function o:on(event,f) self[event]=f end
        function o:load() ui.screen=self end
        function o:scroll_y() return self.offset or 0 end
        function o:scroll_to(y) self.offset=y if self.scroll then self.scroll() end end
        if o.scroll=='vertical' then ui.list=o end
        return o
    end
    function ui.find(k,v)
        for _,o in ipairs(ui.widgets) do
            if o[k]==v and not o.hidden and not (o.parent and o.parent.hidden) then return o end
        end
    end
    function ui.tap(x,y)
        for _,o in ipairs(ui.widgets) do
            if o.clicked and not o.hidden and not o.parent.hidden and o.x==x and o.y==y then return o.clicked() end
        end
        error('no button at '..x..','..y)
    end
    local lv={init=function() end,create_screen=create,label=create,button=create,container=create,
              image=create,bar=create,arc=create}
    local t={theme=function() return {warning=1,danger=2,green=3,muted=4,bg=5,text=6} end,
             every=function(ms,f) assert(ms==60000) ui.poll=f end,exit=function() ui.exited=true end,
             contains=function(s,k) return s:find(k,1,true)~=nil end,
             percent=function(s) local v=tonumber(s:match('([%d.]+)%%$')) return v and math.floor(v) end,
             temperatures=function(s) local a,b=s:match('^(%-?%d+) ~ (%-?%d+) C$') return tonumber(a),tonumber(b) end,
             request=function(k,f) assert(k==capability) ui.receive=f ui.requests=ui.requests+1 return true end}
    local env={require=function(m) return m=='lvgl' and lv or t end,ipairs=ipairs,tonumber=tonumber}
    assert(loadfile('main.lua','t',env))()
    assert(ui.requests==1)
    return ui
end
