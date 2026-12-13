-- Local read-only snapshot. Browser values are simulated.
local lv, terminal = require('lvgl'), require('terminal')
lv.init()
local screen = lv.create_screen()
lv.label(screen, {x=60,y=100,w=600,h=60,text='电池状态'})
local level = lv.label(screen, {x=60,y=206,w=600,h=64,text='读取中'})
local details = lv.label(screen, {x=60,y=300,w=600,h=64,text=''})
local refresh = lv.button(screen, {x=60,y=470,w=360,h=96,text='刷新'})
local exit = lv.button(screen, {x=444,y=470,w=216,h=96,text='退出'})
local function read()
    local accepted, reason = terminal.request('battery.read', function(data, err)
        if not data then level:set_text(err); details:set_text(''); return end
        local suffix = data.simulated and '  /  模拟数据' or (data.charging and '  /  充电中' or '')
        level:set_text(data.level .. '%' .. suffix)
        details:set_text((data.voltage_mv or '--') .. ' mV    ' .. (data.current_ma or '--') .. ' mA')
    end)
    if not accepted then level:set_text(reason); details:set_text('') end
end
refresh:on('clicked', read)
exit:on('clicked', function() terminal.exit() end)
screen:load()
read()
