-- Read-only Home Assistant panel. Only retain the current page and previous cursors.
local lv,t=require('lvgl'),require('terminal')
lv.init()
local s,c=lv.create_screen(),t.theme()
s:set_style({bg_color=c.bg,bg_opa=255})
local teal=c.bg<c.text and 0x60dfce or 0x00736a
local tint=c.bg<c.text and 0x163a36 or 0xd6f5ef
local function label(x,y,w,h,text,font,color,align)
    local l=lv.label(s,{x=x,y=y,w=w,h=h,text=text or ''})
    l:set_style({font=font or 'body',text_color=color or c.text,align=align or 'left',ellipsis=true})
    return l
end
local function button(x,y,w,h,text,fn)
    local b=lv.button(s,{x=x,y=y,w=w,h=h,text=text})
    b:set_style({bg_color=c.card,bg_opa=255,radius=16,text_color=c.text})
    b:on('clicked',fn)
    return b
end
local title=label(34,78,347,46,'智能家居','title')
local note=label(34,546,652,42,'正在读取','small',c.muted)
local rows,history={},{}
local busy,detail,page,view,room,start=false,nil,nil,'devices',nil,1
local read,draw,selectRow
local function message(text,err)
    note:set_style({text_color=err and c.warning or c.muted})
    note:set_text(text)
end
local function showRows(n)
    for i,r in ipairs(rows) do
        for _,obj in pairs(r) do obj:show(i<=n) end
    end
end
local function heading()
    title:set_text(detail and '设备详情' or view=='rooms' and '选择房间' or room and room.name or '智能家居')
end
local filter=button(394,66,160,70,'房间',function()
    if busy then return end
    if view=='rooms' then read('devices',nil) else read('rooms',nil) end
end)
filter:set_style({bg_color=tint,text_color=teal})
local refresh=button(568,66,118,70,'刷新',function() if not busy then read(view,room) end end)
local back=button(34,608,150,84,'@back',function()
    if busy then t.exit()
    elseif detail then draw()
    elseif room or view=='rooms' then read('devices',nil)
    else t.exit() end
end)
local prev=button(198,608,236,84,'上一页',function()
    if not busy and not detail and #history>0 then read(view,room,-1) end
end)
local nextPage=button(448,608,238,84,'下一页',function()
    if not busy and not detail and page and page.cursor then read(view,room,1) end
end)
nextPage:set_style({bg_color=c.accent,text_color=c.ink})
for i=1,4 do
    local y=152+(i-1)*96
    local hit=button(34,y,652,86,'',function() if not busy and not detail and page then selectRow(i) end end)
    local dot=label(54,y+36,12,12)
    dot:set_style({bg_opa=255,radius=6})
    rows[i]={hit=hit,dot=dot,name=label(86,y+8,390,40,'','body'),
        meta=label(86,y+47,391,32,'','small',c.muted),
        value=label(469,y+24,194,40,'','body',teal,'right')}
end
local panel=label(34,152,652,374)
panel:set_style({bg_opa=255,bg_color=c.card,radius=20})
local full=label(59,180,600,88,'','title')
local location=label(59,283,600,42,'','body',c.muted)
local status=label(59,353,600,58,'','title',teal)
local changed=label(59,457,600,43,'','body',c.muted)
local empty=label(52,315,616,86,'','body',c.muted,'center')
local function showPanel(on)
    for _,o in ipairs({panel,full,location,status,changed}) do o:show(on) end
end
local function clear()
    showPanel(false) showRows(0) empty:show(false)
    prev:show(false) nextPage:show(false)
end
local function ask(args,done)
    if busy then return end
    busy=true
    message('正在读取')
    local function receive(v,err)
        busy=false
        if err=='stale_cursor' then read(view,room,0,true) return end
        if not v then
            local why=({denied='请更新 NAS 服务',offline='设备未连接',busy='服务繁忙',timeout='读取超时',
                unavailable='家居服务不可用',invalid_reply='数据格式异常'})[err] or '读取失败'
            if not page then empty:set_text('暂时无法获取设备') empty:show(true) end
            message(why..'    请点刷新重试',true)
            return
        end
        done(v)
    end
    local ok,e=t.query('smart-home',args,receive)
    if not ok then receive(nil,e) end
end
draw=function(restarted)
    detail=nil
    clear() heading()
    filter:show(true)
    filter:set_text(view=='rooms' and '全部' or '房间')
    prev:show(#history>0) nextPage:show(page.cursor~=nil)
    showRows(#page.items)
    for i,d in ipairs(page.items) do
        local r=rows[i]
        local group=view=='rooms'
        local active=group and d.online>0 or (not group and d.online)
        r.name:set_text(d.name)
        r.meta:set_text(group and ('可用 '..d.online..' 项') or (d.area..'    /    '..d.kind))
        r.value:set_text(group and (d.count..' 项') or d.value)
        r.value:set_style({text_color=active and teal or c.muted})
        r.dot:set_style({bg_color=active and teal or c.muted})
    end
    local n=#page.items
    if n==0 then empty:set_text('暂无匹配项') empty:show(true) end
    local scope=page.simulated and '示例数据' or view=='rooms' and '房间' or room and '房间设备' or '全部设备'
    local position=n==0 and '0' or (start..' - '..(start+n-1)..'  /  '..page.total)
    message(scope..'    '..position..(restarted and '     数据已更新，已回到首页' or '     只读'))
end
read=function(target,group,step,restarted)
    if busy then return end
    local args={view=target,limit=4,room=group and group.id}
    if step==1 then args={view=target,cursor=page.cursor}
    elseif step==-1 then
        local last=history[#history]
        if last.token then args={view=target,cursor=last.token} end
    else
        view,room,page,history,detail,start=target,group,nil,{},nil,1
        clear() heading() filter:show(true) filter:set_text(view=='rooms' and '全部' or '房间')
    end
    ask(args,function(v)
        if page and v.revision~=page.revision then
            if args.cursor then read(view,room,0,true) return end
            history={} start=1 restarted=true
        elseif step==1 then
            history[#history+1]={token=page.token,start=start}
            start=start+#page.items
        elseif step==-1 then start=table.remove(history).start end
        page=v page.token=args.cursor
        draw(restarted)
    end)
end
selectRow=function(i)
    local item=page.items[i]
    if not item then return end
    if view=='rooms' then read('devices',item) return end
    ask({view='detail',id=item.id},function(v)
        local d=v.items[1]
        if not d or d.id~=item.id or v.revision~=page.revision then read(view,room,0,true) return end
        detail=d
        clear() heading() filter:show(false) showPanel(true)
        full:set_text(item.name)
        location:set_text(item.area..'    /    '..item.kind)
        status:set_style({text_color=item.online and teal or c.muted})
        status:set_text('当前状态    '..item.value)
        changed:set_text('状态变化    '..d.changed)
        message((v.simulated and '示例数据' or '只读')..'    返回可继续浏览本页')
    end)
end
clear() s:load()
if t.query then read('devices') else
    refresh:show(false) filter:show(false) empty:show(true) empty:set_text('请更新固件后查看设备')
    message('当前固件不支持查询',true)
end
