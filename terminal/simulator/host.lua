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
package.loaded.terminal = {
    request = function(name, callback)
        if type(name) == 'function' then callback, name = name, nil end
        if pending or exiting then return false, 'busy' end
        if name and name ~= 'battery.read' then return false, 'unsupported' end
        pending = {name=name, callback=callback, due=system.millis()+250}
        return true
    end,
    exit = function() exiting=true; pending=nil; return true end
}
dofile('/app/main.lua')
while not exiting do
    lv.process_events(15)
    if pending and system.millis() >= pending.due then
        local callback, name = pending.callback, pending.name
        pending = nil
        if name == 'battery.read' then
            callback({level=73, charging=false, external_power=false, voltage_mv=3990,
                      current_ma=-250, age_ms=0, simulated=true}, nil)
            print('BATTERY_SIMULATED')
        else
        count = count+1
        callback(count % 2 == 1 and 'NAS CPU  37%' or 'NAS CPU  54%')
        end
    end
end
lv.deinit()
print('M1_EXIT')
