local lv,t=require('lvgl'),require('terminal')
lv.init()
local screen,c=lv.create_screen(),t.theme()
screen:set_style({bg_color=c.bg,bg_opa=255})
local function label(y,text)
    local o=lv.label(screen,{x=36,y=y,w=648,h=55,text=text})
    o:set_style({text_color=c.text,font='body'})
    return o
end
local function button(x,y,w,text)
    local b=lv.button(screen,{x=x,y=y,w=w,h=78,text=text})
    b:set_style({bg_color=c.raised,text_color=c.text,bg_opa=255,radius=14})
    return b
end
label(78,'灯光  /  选择设备后核对操作')
local note=label(503,'正在读取')
local lights,offset,busy,pending={},0,false,nil
local names={}
local function draw()
    if offset>=#lights then offset=0 end
    for i=1,4 do
        local a=lights[offset+i]
        names[i]:set_text(a and (a.entity..'   '..a.state) or '')
    end
end
local function refresh()
    if busy or pending then return end
    busy=true
    local ok=t.request('data.home-lights',function(d,err)
        busy=false
        lights=d and d.lights or {}
        draw()
        note:set_text(err or (#lights..' 个设备  /  '..(offset+1)..' 起'))
    end)
    if not ok then busy=false note:set_text('读取失败') end
end
local function send(body,confirm)
    busy=true
    local ok,why=t.request('action.smart-home',body,function(d,err)
        busy=false
        if not confirm and d and d.status=='prepare' and d.nonce and d.summary then
            pending=d.nonce
            note:set_text('确认操作   '..d.summary)
        elseif confirm and d and d.status=='ok' and d.accepted then
            note:set_text('已受理，正在核对状态')
            refresh()
        else
            note:set_text(err or (d and d.status) or '请刷新核对状态')
        end
    end)
    if not ok then busy=false note:set_text(why or '请求失败') end
end
for i=1,4 do
    local y=130+(i-1)*90
    names[i]=label(y+16,'')
    names[i]:set_size(466,52)
    button(510,y,174,'切换'):on('clicked',function()
        if busy or pending then return end
        local a=lights[offset+i]
        if not a or (a.state~='on' and a.state~='off') then return end
        send('{"phase":"prepare","args":{"entity":"'..a.entity..'","on":'..(a.state=='off' and 'true' or 'false')..'}}',false)
    end)
end
button(36,603,92,'@back'):on('clicked',t.exit)
button(140,603,120,'刷新'):on('clicked',refresh)
button(272,603,120,'下页'):on('clicked',function()
    if busy or pending then return end
    offset=offset+4 draw() note:set_text(#lights..' 个设备  /  '..(offset+1)..' 起')
end)
button(404,603,120,'取消'):on('clicked',function()
    if pending then pending=nil note:set_text('已取消') end
end)
button(536,603,148,'确认'):on('clicked',function()
    if busy or not pending then return end
    local nonce=pending
    pending=nil
    send('{"phase":"confirm","nonce":"'..nonce..'","client_token":"'..nonce..'"}',true)
end)
screen:load()
refresh()
