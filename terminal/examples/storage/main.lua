local lv, t = require('lvgl'), require('terminal')
lv.init()
local screen = lv.create_screen()
local title = lv.label(screen, {x=60,y=96,w=600,h=60,text='设备信息'})
local total = lv.label(screen, {x=60,y=200,w=600,h=56,text=''})
local free = lv.label(screen, {x=60,y=286,w=600,h=56,text=''})
local refresh = lv.button(screen, {x=60,y=470,w=360,h=96,text='刷新'})
local exit = lv.button(screen, {x=444,y=470,w=216,h=96,text='退出'})
local function volume()
    total:set_text('TF  ...')
    free:set_text('')
    local ok, why = t.request('storage.info', function(v, err)
        if not v then total:set_text('TF  ' .. err); return end
        total:set_text('容量   ' .. (v.total_kib // 1024) .. ' MiB')
        free:set_text('可用   ' .. (v.free_kib // 1024) .. ' MiB')
    end)
    if not ok then total:set_text('TF  ' .. why) end
end
refresh:on('clicked', volume)
exit:on('clicked', function() t.exit() end)
screen:load()
local accepted, reason = t.request('device.info', function(d, err)
    if not d then title:set_text(err); return end
    title:set_text('TF   /   ' .. d.width .. ' x ' .. d.height .. (d.simulated and '   模拟数据' or ''))
    if d.storage then volume() else total:set_text('unsupported') end
end)
if not accepted then title:set_text(reason) end
