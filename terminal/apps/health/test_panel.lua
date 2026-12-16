-- Offline check for Health: no network, fonts or native hardware required.
local widgets, cb, exited = {}
local function create(_,o)
    o=o or {}
    widgets[#widgets+1]=o
    assert(#widgets<=32)
    function o:set_pos(x,y) self.x=x self.y=y end
    function o:set_style(s) end
    function o:set_text(s) self.text=s end
    function o:set_src(s) self.src=s end
    function o:on(_,f) self.click=f end
    function o:load() end
    return o
end
local function find(k,val)
    for _,o in ipairs(widgets) do
        if o[k]==val and o.x and o.x<720 then return o end
    end
end
local lv={init=function() end,label=create,button=create,image=create,create_screen=create}
local t={theme=function() return {} end,every=function() end,
         contains=function(s,k) return string.find(s,k,1,true)~=nil end,
         exit=function() exited=true end,
         request=function(k,f) assert(k=='data.health') cb=f return true end}
local env={require=function(m) return m=='lvgl' and lv or t end,ipairs=ipairs}
assert(loadfile('main.lua','t',env))()
cb({date='2032-05-01',steps=0,yesterday=123,sleep='7 小时 38 分',period='23:40 - 07:45'})
assert(find('text','0 步') and find('text','123 步') and find('text','23:40 - 07:45') and find('text','日期未知'))
cb({date='2032-05-01',yesterday=123})
assert(not find('text','0 步') and find('text','123 步') and not find('text','日期未知'))
cb(nil,'offline')
assert(find('text','重试') and not find('text','123 步'))
find('text','@back').click()
assert(exited)
