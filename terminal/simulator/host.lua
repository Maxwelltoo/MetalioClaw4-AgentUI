-- Browser-side host. Keep the shared application byte-for-byte unchanged.
local lv, system = require('lvgl'), require('system')
local init = lv.init
local font
lv.init = function(...)
    local result = init(...)
    font = assert(lv.font_load('fonts/fusion-pixel-12px.ttf', {size=28, cache_size=128}))
    lv.set_default_font(font)
    return result
end
local pending, exiting, count = nil, false, 0
local timer
package.loaded.terminal = {
    every = function(ms, callback)
        if timer or ms < 1000 or ms > 60000 then return false, 'invalid timer' end
        timer = {ms=ms, callback=callback, due=system.millis()+ms}
        return true
    end,
    request = function(name, callback)
        if type(name) == 'function' then callback, name = name, nil end
        if pending or exiting then return false, 'busy' end
        if name and name ~= 'battery.read' and name ~= 'device.info' and name ~= 'storage.info' and name ~= 'nas.status' then return false, 'unsupported' end
        pending = {name=name, callback=callback, due=system.millis()+250}
        return true
    end,
    exit = function() exiting=true; pending=nil; return true end
}
dofile('/app/main.lua')
while not exiting do
    lv.process_events(15)
    if timer and not exiting and system.millis() >= timer.due then
        timer.due = system.millis() + timer.ms
        timer.callback()
    end
    if pending and system.millis() >= pending.due then
        local callback, name = pending.callback, pending.name
        pending = nil
        if name == 'nas.status' then
            callback({cpu=36,memory=68,vol1=7,vol2=61,hours=13,running=16,total=22,
                      unhealthy=0,failed=1,jobs=0,age_s=0,simulated=true}, nil)
            print('NAS_SIMULATED')
        elseif name == 'battery.read' then
            callback({level=73, charging=false, external_power=false, voltage_mv=3990,
                      current_ma=-250, age_ms=0, simulated=true}, nil)
            print('BATTERY_SIMULATED')
        elseif name == 'device.info' then
            callback({width=720,height=720,battery=true,storage=true,simulated=true}, nil)
        elseif name == 'storage.info' then
            callback({total_kib=4000000,free_kib=3100000,simulated=true}, nil)
            print('STORAGE_SIMULATED')
        else
            count = count+1
            callback(count % 2 == 1 and 'NAS CPU  37%' or 'NAS CPU  54%')
        end
    end
end
lv.deinit()
print('M1_EXIT')
