-- Offline check for Today: no network, fonts or native hardware required.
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
         request=function(k,f) assert(k=='data.today') cb=f return true end}
local env={require=function(m) return m=='lvgl' and lv or t end,ipairs=ipairs}
assert(loadfile('main.lua','t',env))()
for sky,key in pairs({['晴转多云']='mix',['阴']='cloud',['晴']='sun',['雷阵雨']='storm',
                      ['大雪']='snow',['雾']='fog',['小雨']='rain'}) do
    cb({date='2032-05-01',days={{label='今天',sky=sky,humidity=0,uv=0}}})
    assert(find('src',key) and find('text','0%') and find('text','0'))
    assert(io.open('assets/'..key..'.png','rb')):close()
end
local days={}
for i=1,7 do days[i]={label='选'..i,temp=i..' C'} end
for i=1,7 do
    cb({date='2032-05-01',days=days})
    find('text','选'..i).click()
    assert(find('text',i..' C'))
end
for _,o in ipairs(widgets) do assert(not o.src or o.x>=720) end
cb({date='2032-05-01',days=days})
assert(find('text','7 C'))
cb({date='2032-05-02',days=days})
assert(find('text','1 C'))
cb(nil,'offline')
assert(find('text','重试') and not find('text','1 C'))
find('text','@back').click()
assert(exited)
