-- Browser-side host. Keep the shared application byte-for-byte unchanged.
local lv, system = require('lvgl'), require('system')
local host_utf8, host_package = utf8, package
local function chunks(text,width)
    assert(#text<=1024 and width>=32 and width<=128 and host_utf8.len(text))
    local result,first={},1
    for start,code in host_utf8.codes(text) do
        if start-first+#host_utf8.char(code)>width then
            result[#result+1]=text:sub(first,start-1);first=start
        end
    end
    if first<=#text then result[#result+1]=text:sub(first) end
    return result
end
local pending, exiting, count = nil, false, 0
local timer, subscribed, message
host_package.loaded.terminal = {
    foreground=function() return not exiting end,
    temperatures=adapter.temperatures, percent=adapter.percent,
    theme=adapter.theme, ring=adapter.ring, keyboard_visible=adapter.keyboard_visible,
    contains=function(s,needle) return s:find(needle,1,true)~=nil end,
    fits=function(s) return type(s)=='string' and #s<=1024 and s:find('%S')~=nil and (host_utf8.len(s) or 257)<=256 end,
    chunks=chunks,
    voice=inbox and inbox.voice or function() return 'unavailable' end,
    every = function(ms, callback)
        if timer or ms < (inbox and 150 or 1000) or ms > 60000 then return false, 'invalid timer' end
        timer = {ms=ms, callback=callback, due=system.millis()+ms}
        return true
    end,
    subscribe = function(name, ...)
        if exiting then return false, 'busy' end
        if name ~= 'nas.status' or select('#', ...) ~= 0 then return false, 'unsupported' end
        subscribed=true
        return true
    end,
    query = function(...)
        local slug,args,callback=...
        if select('#',...)~=3 or type(callback)~='function' then return false,'invalid_argument' end
        if pending or exiting then return false,'busy' end
        local resolve=cards and slug=='cards' and args.view=='panels' and cards.query(args) or prepareQuery(slug,args)
        if not resolve then return false,'invalid_argument' end
        pending={resolve=resolve,callback=callback,due=system.millis()+250}
        return true
    end,
    request = function(...)
        local argc=select('#', ...)
        local name, text, callback=...
        if argc == 1 then callback,name=name,nil
        elseif argc == 2 then callback,text=text,nil end
        if argc>3 or type(callback)~='function' then return false, 'invalid_argument' end
        if pending or exiting then return false, 'busy' end
        if cards and name=='action.cards' and argc==3 then
            pending={callback=function() callback(cards.action(text)) end,due=system.millis()+250,card=true}
            return true
        end
        local isInbox=inbox and name=='agent.inbox'
        if name == 'session.send' or isInbox then
            if type(text)~='string' or #text<1 or #text>128 or text:find('%z') or not host_utf8.len(text) then
                return false, 'invalid_argument'
            end
        elseif argc==3 then return false, 'invalid_argument' end
        if argc>1 and not isInbox and not (simulatedData and simulatedData[name]) and name ~= 'session.send' and name ~= 'session.recv' and name ~= 'rpc.system.uptime' and name ~= 'battery.read' and name ~= 'device.info' and name ~= 'storage.info' and name ~= 'nas.status' then return false, 'unsupported' end
        pending = {name=name, text=text, callback=callback, due=system.millis()+250}
        if isInbox and text:match('^window ') then print('INBOX_PENDING window') end
        return true
    end,
    exit = function() exiting=true; pending=nil; subscribed=false; return true end
}
-- Match the board runtime after host modules are loaded. Apps see base,
-- string, table, math, utf8 and the terminal/lvgl bindings. Unsupported libraries
-- stay absent so simulator tests expose board-incompatible applications.
local board_terminal=host_package.loaded.terminal
_G.io=nil; _G.os=nil; _G.debug=nil; _G.package=nil
_G.require=function(name)
    if name=='lvgl' then return lv end
    if name=='controls' then
        if not host_package.loaded.controls then host_package.loaded.controls=loadControls() end
        return host_package.loaded.controls
    end
    if name=='terminal' then return board_terminal end
    error('unknown module')
end
dofile('/app/main.lua')
while not exiting do
    lv.process_events(15)
    if timer and not exiting and system.millis() >= timer.due then
        timer.due = system.millis() + timer.ms
        timer.callback()
    end
    if pending and system.millis() >= pending.due then
        local callback, name, text = pending.callback, pending.name, pending.text
        local resolve,card=pending.resolve,pending.card
        pending = nil
        if card then callback()
        elseif resolve then
            local v,why=resolve()
            callback(v,why)
            print('QUERY_SIMULATED '..(v and #v.items or why))
        elseif inbox and name=='agent.inbox' then
            local value,why=inbox.request(text)
            callback(value,why)
            local cmd=text:match('^%S+')
            local info=cmd=='window' and value and string.format(' %d %d %d',value.first,#value.blocks,value.total) or ''
            print('INBOX_SIMULATED '..cmd..info)
        elseif simulatedData and simulatedData[name] then
            local value=simulatedData[name]
            value.simulated=true
            callback(value,nil)
            print('DATA_SIMULATED '..name)
        elseif name == 'session.send' then
            message=text
            callback({simulated=true}, nil)
        elseif name == 'session.recv' then
            local value=message
            message=nil
            if value then callback({text=value, simulated=true}, nil) else callback(nil,'empty') end
        elseif name == 'rpc.system.uptime' then
            callback({seconds=system.millis()//1000, simulated=true}, nil)
        elseif name == 'nas.status' and not subscribed then
            callback(nil, 'offline')
        elseif name == 'nas.status' then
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
