local lv,t=require('lvgl'),require('terminal')
lv.init()
local screen=lv.create_screen()
local ui=require('controls')
assert(ui==require('controls'))
screen:load()
local calls=0
local watcher
local filters={view='presets',limit=2}
watcher=assert(ui.watch('controls-demo',filters,15,function(page,err)
    calls=calls+1
    if calls==1 then assert(page.revision=='one' and not err)
    elseif calls==2 then assert(not page and err=='unavailable')
    elseif calls==3 then
        assert(page.revision=='two' and not err)
        watcher:stop()
        local replacement=assert(ui.watch('controls-demo',{view='presets'},15,function() error('late callback') end))
        replacement:stop()
    else error('duplicate delivery') end
end))
filters.view='mutated'
local ok,err=ui.watch('controls-demo',{view='presets'},15,function() end)
assert(not ok and err=='busy')
lv.button(screen,{x=0,y=0,w=80,h=80,text='close'}):on('clicked',function()
    assert(calls==3)
    t.exit()
end)
