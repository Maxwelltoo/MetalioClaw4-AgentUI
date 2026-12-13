-- Same source on the board and in the browser. M1 uses local test data.
local lv = require('lvgl')
local terminal = require('terminal')
lv.init()
local screen = lv.create_screen()
lv.label(screen, {x=60, y=112, w=600, h=50, text='METALIO   /   NAS     01'})
lv.label(screen, {x=60, y=182, w=600, h=54, text='服务器状态    /    模拟数据'})
local metric = lv.label(screen, {x=60, y=268, w=600, h=56, text='NAS CPU  --%'})
local status = lv.label(screen, {x=60, y=344, w=600, h=54, text='点击刷新获取数据'})
local refresh = lv.button(screen, {x=60, y=470, w=360, h=96, text='刷新'})
local exit = lv.button(screen, {x=444, y=470, w=216, h=96, text='退出'})
local pending = false
refresh:on('clicked', function()
    if pending then return end
    pending = true
    status:set_text('正在刷新...')
    local accepted = terminal.request(function(value)
        pending = false
        metric:set_text(value)
        status:set_text('已更新')
        print('M1_REPLY', value)
    end)
    if not accepted then
        pending = false
        status:set_text('请重试')
    end
end)
exit:on('clicked', function() terminal.exit() end)
screen:load()
print('M1_READY')
