-- Cards renders bounded data only. A gesture can propose an event, never submit it directly.
local lv,t=require('lvgl'),require('terminal')
lv.init()
local screen,c=lv.create_screen(),t.theme()
screen:set_style({bg_color=c.bg,bg_opa=255})
local function label(x,y,w,h,text,color,font,align)
    local l=lv.label(screen,{x=x,y=y,w=w,h=h,text=text})
    l:set_style({text_color=color or c.text,font=font or 'body',align=align or 'left',ellipsis=true})
    return l
end
local function button(x,y,w,h,text,fn)
    local b=lv.button(screen,{x=x,y=y,w=w,h=h,text=text})
    b:set_style({bg_color=c.raised,bg_opa=255,text_color=c.text,radius=16})
    b:on('clicked',fn)
    return b
end
local function panel(y,h)
    local p=label(34,y,652,h,'')
    p:set_style({bg_color=c.card,bg_opa=255,radius=18})
    return p
end
-- The native button binding interprets @tokens as system glyphs.
local function caption(s) return s:sub(1,1)=='@' and ' '..s or s end
local title=label(34,67,458,46,'卡片',c.text,'title')
local meta=label(34,115,450,36,'正在读取',c.muted,'small')
local note=label(34,574,652,34,'',c.muted,'small')
local function notify(s,warn)
    note:set_text(s or '')
    note:set_style({text_color=warn and c.warning or c.muted})
end
local modern=lv.slider and lv.switch and t.query and t.foreground
local dialog,current,refresh,propose
local busy,remaining,expires=false,15,0
local function visible() return not modern or t.foreground() end
local function blocked() return busy or (dialog and dialog:active()) or not visible() end
local function manual() if not blocked() then refresh() end end
local function move(step)
    if blocked() or not current then return end
    local page=current.page+step
    if page>=1 and page<=current.pages then refresh(current.index,page) end
end
local cycle=button(502,66,184,72,'下一张',function()
    if not blocked() and current then refresh(current.index%current.count+1,1) end
end)
button(34,612,84,84,'@back',function() if not dialog or not dialog:active() then t.exit() end end)
local prev=button(132,612,184,84,'上一页',function() move(-1) end)
local nextPage=button(328,612,184,84,'下一页',function() move(1) end)
local reload=button(524,612,162,84,'刷新',manual)
local function nav(d)
    cycle:show(d~=nil and d.count>1)
    local paged=d~=nil and d.pages>1
    prev:show(paged) nextPage:show(paged)
    if paged then
        prev:set_style({text_color=d.page>1 and c.text or c.muted})
        nextPage:set_style({text_color=d.page<d.pages and c.text or c.muted})
    end
    reload:set_pos(paged and 524 or 132,612)
    reload:set_size(paged and 162 or 554,84)
    reload:set_text(d and '刷新' or '重新读取')
end
local legacy,slots={},{}
for i=1,4 do
    local y=166+(i-1)*101
    legacy[i]={bg=panel(y,88),text=label(54,y+22,612,44,''),action=button(34,y,652,88,'',manual)}
end
local function legacyRows(rows)
    for i,r in ipairs(legacy) do
        local v=rows and rows[i]
        local action=v and v.kind=='refresh'
        r.bg:show(v~=nil and v.kind=='card')
        r.text:show(v~=nil and not action)
        r.action:show(action==true)
        if action then r.action:set_text(caption(v.label)) elseif v then r.text:set_text(v.label) end
    end
end
if modern then
    for i=1,3 do
        local y=154+(i-1)*144
        local r={bg=panel(y,132),name=label(56,y+13,478,42,''),
            value=label(544,y+13,118,42,'',c.accent,'body','right'),
            slider=lv.slider(screen,{x=76,y=y+80,w=568,h=22,value=0}),
            progress=lv.bar(screen,{x=56,y=y+82,w=608,h=18,value=0}),
            switch=lv.switch(screen,{x=548,y=y+39,w=108,h=54,value=false})}
        slots[i]=r
        for _,o in ipairs({r.slider,r.progress,r.switch}) do
            o:set_style({bg_color=c.muted,text_color=o==r.switch and c.green or c.accent})
        end
        r.slider:on('preview',function(v)
            if current and current.items[i] and current.items[i].kind=='slider' then r.value:set_text(v..'%') end
        end)
        r.slider:on('commit',function(v) propose(i,'slider',v) end)
        r.switch:on('commit',function(v) propose(i,'switch',v) end)
        r.action=button(34,y+14,652,104,'',function()
            local item=current and current.items[i]
            if item and item.kind=='refresh' then manual() else propose(i,'button',true) end
        end)
        r.action:set_style({bg_color=c.accent,text_color=c.ink})
        -- The option count and labels can change between pages. Rebind four targets in place.
        for k=1,4 do
            r[k]=button(48,y+58,150,64,'',function() propose(i,'selector',k) end)
        end
    end
    dialog=require('controls').confirm(screen)
end
local function rows(items)
    for i,r in ipairs(slots) do
        local v=items and items[i]
        local kind=v and v.kind
        local action=kind=='button' or kind=='refresh'
        local percent=kind=='slider' or kind=='progress'
        r.bg:show(v~=nil and not action and kind~='text')
        r.name:show(v~=nil and not action)
        r.value:show(percent)
        r.action:show(action)
        r.slider:show(kind=='slider') r.switch:show(kind=='switch') r.progress:show(kind=='progress')
        local y=154+(i-1)*144
        if action then r.action:set_text(caption(v.label))
        elseif v then
            local top=percent or kind=='selector'
            r.name:set_pos(56,y+(top and 11 or 45))
            r.name:set_size((percent or kind=='switch') and 472 or 608,44)
            r.name:set_text(v.label)
            if percent then r.value:set_text(v.value..'%') end
            if percent or kind=='switch' then r[kind]:set_value(v.value) end
        end
        local n=kind=='selector' and #v.options or 0
        for k=1,4 do
            local b=r[k]
            b:show(k<=n)
            if k<=n then
                local left=(k-1)*632//n
                b:set_pos(48+left,y+58) b:set_size(k*632//n-left-8,64)
                b:set_text(caption(v.options[k]))
                b:set_style({bg_color=k==v.value and c.accent or c.raised,text_color=k==v.value and c.ink or c.text})
            end
        end
    end
end
local function clear()
    current=nil
    rows(nil) legacyRows(nil) nav(nil)
    title:set_text('卡片')
end
local function unavailable(err)
    clear()
    meta:set_text(err=='offline' and '离线' or err=='timeout' and '请求超时' or '连接不可用')
    notify('暂时无法读取卡片，请稍后重试',true)
    reload:set_text('重试')
end
local function finish()
    busy=false remaining=15
    if visible() then return true end
    remaining=0
    return false
end
local function fallback()
    busy=true
    local ok,why=t.request('data.cards',function(d,err)
        if not finish() then return end
        if not d then unavailable(err) return end
        clear()
        title:set_text(d.summary)
        meta:set_text(d.simulated and '模拟数据' or 'A2UI')
        legacyRows(d.rows)
        notify(d.fallback and '仅显示摘要' or '')
    end)
    if not ok then busy=false unavailable(why) end
end
refresh=function(index,page,message,auto)
    if blocked() then return end
    if not auto then notify(message or '正在读取') end
    if not modern then fallback() return end
    busy=true
    index=index or (current and current.index) or 1
    page=page or (current and current.page) or 1
    local ok,why=t.query('cards',{view='panels',index=index,page=page},function(d,err)
        if not finish() then return end
        if not d then
            if err=='unsupported' or err=='denied' then fallback()
            elseif err=='stale_cursor' and (page>1 or index>1) then refresh(1,1,'卡片有更新')
            else unavailable(err) end
            return
        end
        if d.count==0 then fallback() return end
        if auto and current and d.revision==current.revision and d.index==current.index and
            d.page==current.page and d.count==current.count then return end
        current=d
        title:set_text(d.summary)
        meta:set_text((d.simulated and '模拟数据' or '卡片')..'  '..d.index..' / '..d.count..'      第 '..d.page..' / '..d.pages..' 页')
        legacyRows(nil) rows(d.items) nav(d)
        notify(message)
    end)
    if not ok then
        busy=false
        if why=='unsupported' then fallback() else unavailable(why) end
    end
end
local function action(body,confirm)
    busy=true
    notify(confirm and '正在提交' or '正在核对操作')
    local ok,why=t.request('action.cards',body,function(d,err)
        if not finish() then return end
        if confirm and d and d.status=='ok' then
            refresh(nil,nil,'已提交')
        elseif not confirm and d and d.status=='prepare' and type(d.summary)=='string' and
            type(d.nonce)=='string' and #d.nonce>=8 and #d.nonce<=24 and d.nonce:match('^[%w_-]+$') then
            local nonce=d.nonce
            expires=math.min(29,d.expires_s or 30)
            notify('')
            local opened=dialog:open('确认操作？',d.summary,function(yes)
                if not visible() then remaining=0 return end
                if expires<=0 then refresh(nil,nil,'确认已过期，请重新操作')
                elseif yes then action('{"phase":"confirm","nonce":"'..nonce..'","client_token":"'..nonce..'"}',true)
                else notify('已取消') end
            end)
            if not opened then notify('请稍后重试',true) end
        else
            -- Never replay an uncertain confirmation. Re-read the authoritative page.
            refresh(nil,nil,confirm and '提交未确认，请核对状态' or '操作已失效，请重新选择')
        end
    end)
    if not ok then busy=false notify(why=='offline' and '离线' or '操作不可用，请刷新',true) end
end
propose=function(i,kind,value)
    local v=current and current.items[i]
    if not v or v.kind~=kind then return end
    -- Keep the last acknowledged value until the server confirms and returns a fresh snapshot.
    if kind=='slider' or kind=='switch' then
        slots[i][kind]:set_value(v.value)
        if kind=='slider' then slots[i].value:set_text(v.value..'%') end
    end
    if blocked() or value==v.value or (kind=='selector' and value>#v.options) then return end
    local row=(current.page-1)*3+i
    action('{"phase":"prepare","args":{"r":"'..current.revision..'","i":'..row..',"v":'..tostring(value)..'}}',false)
end
clear()
screen:load()
remaining=0
refresh()
t.every(1000,function()
    if not visible() then
        remaining=0
        if dialog and dialog:active() then dialog:cancel() end
    elseif dialog and dialog:active() then
        expires=expires-1
        if expires<=0 then dialog:cancel() end
    elseif not busy then
        remaining=remaining-1
        if remaining<=0 then refresh(nil,nil,nil,true) end
    end
end)
