-- Quota values are percentages already. Zero is real data, nil is not.
local widgets,refresh,back={},nil,false
local function create(_,o)
    o=o or {}
    widgets[#widgets+1]=o
    assert(#widgets<=32)
    function o:set_pos(x,y) self.x=x self.y=y end
    function o:set_style(s) self.color=s.text_color end
    function o:set_size(w,h) self.w=w self.h=h end
    function o:set_text(s) self.text=s end
    function o:set_value(v) assert(v>=0 and v<=100 and v==math.floor(v)) self.value=v end
    function o:on(_,f) self.click=f end
    function o:load() end
    return o
end
local function visible(k,v)
    for _,o in ipairs(widgets) do
        if o[k]==v and o.x and o.x<720 then return o end
    end
end
local lv={init=function() end,label=create,button=create,bar=create,create_screen=create}
local t={theme=function() return {warning=1,danger=2,green=3,muted=4} end,
         every=function() end,exit=function() back=true end,
         request=function(k,f) assert(k=='data.magpie') refresh=f return true end}
local env={require=function(m) return m=='lvgl' and lv or t end,ipairs=ipairs}
assert(loadfile('main.lua','t',env))()
refresh({peak_5h=0,seen_5h=2,peak_7d=100,seen_7d=1})
visible('text','额度').click()
assert(visible('value',0).color==3 and visible('value',100).color==2)
refresh({peak_5h=93,seen_5h=3})
assert(visible('value',93).color==1 and not visible('value',100))
refresh({})
assert(not visible('value',93) and visible('text','--'))
refresh(nil,'offline')
assert(visible('text','连接已断开'))
for _,tab in ipairs({'模型','趋势','总览','@back'}) do visible('text',tab).click() end
assert(back)
