-- M2 alternate version. All telemetry is simulated locally.
local lv = require('lvgl')
local terminal = require('terminal')
lv.init()
local page = lv.create_screen()
lv.label(page,{x=56,y=108,w=610,h=52,text='METALIO    /    NAS     02'})
lv.label(page,{x=56,y=188,w=610,h=54,text='服务器状态    /    模拟数据'})
local value = lv.label(page,{x=56,y=268,w=610,h=52,text='CPU  --%     /     B'})
local note = lv.label(page,{x=56,y=342,w=610,h=54,text='点击刷新获取数据'})
local refresh = lv.button(page,{x=56,y=464,w=248,h=104,text='刷新'})
local reset = lv.button(page,{x=324,y=464,w=160,h=104,text='清除'})
local exit = lv.button(page,{x=504,y=464,w=160,h=104,text='退出'})
local seq = 0
refresh:on('clicked',function()
    local id = seq
    if terminal.request(function(reply)
        if id ~= seq then return end
        value:set_text(reply .. '     /     B')
        note:set_text('已更新')
    end) then note:set_text('正在刷新...') end
end)
reset:on('clicked',function()
    seq = seq + 1
    value:set_text('CPU  --%     /     B')
    note:set_text('已清除')
end)
exit:on('clicked',function() terminal.exit() end)
page:load()
