-- A read-only, synthetic example. Page and detail use different server projections.
local lv,t=require('lvgl'),require('terminal')
lv.init()
local s,c=lv.create_screen(),t.theme()
s:set_style({bg_color=c.bg,bg_opa=255})
local function label(x,y,w,text,color)
    local o=lv.label(s,{x=x,y=y,w=w,h=48,text=text})
    o:set_style({font='body',text_color=color})
    return o
end
local function button(x,y,w,text,action)
    local b=lv.button(s,{x=x,y=y,w=w,h=78,text=text})
    b:set_style({bg_color=c.card,bg_opa=255,text_color=c.text,radius=16})
    b:on('clicked',action)
    return b
end
local title=label(34,82,350,'设备查询',c.text)
local note=label(34,532,652,'',c.muted)
local busy,detail,room,page,first=false,false,'书房',nil,1
local rows={}
local read,moreButton
local function ask(args,done)
    if busy then return end
    if not t.query then note:set_text('请更新设备固件') return end
    busy=true
    note:set_text('正在读取')
    local function receive(v,e)
        busy=false
        if e=='stale_cursor' then read() return end
        if not v then note:set_text('读取失败  '..(e or '')..'  ·  请刷新') return end
        done(v)
    end
    local ok,why=t.query('query-demo',args,receive)
    if not ok then receive(nil,why) end
end
local function draw()
    detail=false
    moreButton:show(page.cursor~=nil)
    title:set_text(room..'  /  设备')
    for i,b in ipairs(rows) do
        local a=page.items[i]
        b:show(a~=nil)
        if a then b:set_text(a.name..'       '..(a.online and '在线' or '离线')) end
    end
    note:set_text(page.total==0 and '没有匹配项' or '示例数据    '..first..' - '..(first+#page.items-1)..'  /  '..page.total)
end
read=function(more)
    if busy or (more and (not page or not page.cursor or detail)) then return end
    local args=more and {view='devices',cursor=page.cursor} or {view='devices',room=room,limit=4}
    ask(args,function(v)
        if more and v.revision~=page.revision then read() return end
        first=more and first+#page.items or 1
        page=v
        draw()
    end)
end
button(466,70,220,'切换房间',function()
    if busy then return end
    room=room=='书房' and '客厅' or '书房'
    page=nil detail=false moreButton:show(false)
    for _,b in ipairs(rows) do b:show(false) end
    title:set_text(room..'  /  设备')
    read()
end)
for i=1,4 do
    rows[i]=button(34,168+(i-1)*90,652,'',function()
        if busy or detail or not page then return end
        local row=page.items[i]
        if row then ask({view='detail',id=row.id},function(v)
            local item=v.items[1]
            if not item or v.revision~=page.revision then read() return end
            detail=true moreButton:show(false)
            title:set_text(item.name)
            for j,b in ipairs(rows) do b:show(j<=3) end
            rows[1]:set_text('位置    '..row.room)
            rows[2]:set_text('连接状态    '..(row.online and '在线' or '离线'))
            rows[3]:set_text(row.online and ('温度    '..item.value..' '..item.unit) or '温度    暂不可用')
            note:set_text('示例数据    /    设备编号  '..item.id)
        end) end
    end)
    rows[i]:show(false)
end
button(34,612,128,'返回',function() if detail and not busy then draw() else t.exit() end end)
button(174,612,242,'刷新首页',function() read() end)
moreButton=button(428,612,258,'下一页',function() read(true) end)
moreButton:show(false)
moreButton:set_style({bg_color=c.accent,text_color=c.ink})
s:load()
read()
