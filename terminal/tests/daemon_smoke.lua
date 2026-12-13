-- Run only on an empty test session after queuing the CLI text 'link-test'.
local lv,t = require('lvgl'),require('terminal')
lv.init()
local screen=lv.create_screen()
local line=lv.label(screen,{x=45,y=170,w=630,h=80,text='Testing NAS RPC'})
screen:load()
local function failed(e) line:set_text(e or 'invalid') end
t.request('rpc.system.uptime',function(info,err)
    if not info or not info.seconds or info.seconds<=0 then return failed(err) end
    t.request('session.recv',function(data,why)
        if not data or data.text~='link-test' then return failed(why) end
        t.request('session.send','link-ok '..info.seconds,function(sent,reason)
            if not sent then return failed(reason) end
            line:set_text('RPC + session OK')
        end)
    end)
end)
