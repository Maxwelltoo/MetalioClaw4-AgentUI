-- Protocol fixture for action.<slug>. The host must reject this unless the
-- installed manifest declares the action capability.
local lv,t=require('lvgl'),require('terminal')
lv.init()
local screen=lv.create_screen()
local state=lv.label(screen,{x=34,y=120,w=652,h=48,text='等待动作'})
local button=lv.button(screen,{x=34,y=612,w=652,h=84,text='@play'})
button:on('clicked',function()
    local ok,why=t.request('action.smart-home','{"phase":"prepare","name":"action.smart-home","args":{"entity":"light.kitchen"},"uid":"fixture"}',function(value,err)
        state:set_text(err or value.status or '完成')
    end)
    if not ok then state:set_text(why or '拒绝') end
end)
screen:load()
