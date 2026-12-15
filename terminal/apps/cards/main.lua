local lv,t=require('lvgl'),require('terminal')
lv.init()
local screen,c=lv.create_screen(),t.theme()
screen:set_style({bg_color=c.bg,bg_opa=255})
local function label(x,y,w,txt,color,font)
    local l=lv.label(screen,{x=x,y=y,w=w,h=42,text=txt})
    l:set_style({text_color=color,font=font or 'body'})
    return l
end
local function button(x,y,w,txt,bg,fg)
    local b=lv.button(screen,{x=x,y=y,w=w,h=84,text=txt})
    b:set_style({bg_color=bg,bg_opa=255,text_color=fg,radius=14})
    return b
end
label(34,74,315,'卡片',c.text,'title')
local status=label(538,80,148,'读取中',c.muted,'small')
local summary=label(34,124,652,'',c.muted)
local rows={}
local refresh
for i=1,4 do
    local y=180+(i-1)*99
    local panel=lv.label(screen,{x=760,y=y,w=652,h=84,text=''})
    panel:set_style({bg_color=c.card,bg_opa=255,radius=15})
    local value=label(54,y+22,612,'',c.text)
    local b=button(760,y,652,'',c.accent,c.ink)
    b:on('clicked',function() refresh() end)
    rows[i]={bg=panel,label=value,action=b,y=y}
end
local divider=lv.label(screen,{x=34,y=588,w=652,h=2,text=''})
divider:set_style({bg_color=c.raised,bg_opa=255})
button(34,612,84,'@back',c.raised,c.text):on('clicked',t.exit)
local reload=button(132,612,554,'重新读取',c.raised,c.text)
local function render(d,err)
    local fallback=d and d.fallback
    local reason=err=='offline' and '离线' or err=='timeout' and '请求超时' or '连接不可用'
    status:set_text(d and (d.simulated and '模拟数据' or 'A2UI') or reason)
    status:set_style({text_color=d and c.muted or c.warning})
    summary:set_text(d and d.summary or '暂时无法读取卡片，请稍后重试')
    local has_action=false
    for i,r in ipairs(rows) do
        local v=d and not fallback and d.rows[i]
        local action=v and v.kind=='refresh'
        if action then has_action=true end
        r.bg:set_pos(v and v.kind=='card' and 34 or 760,r.y)
        r.label:set_text(v and not action and v.label or (i==1 and fallback and '仅显示摘要' or ''))
        r.action:set_pos(action and 34 or 760,r.y)
        -- A data label such as '@back' must never impersonate a system icon.
        r.action:set_text(action and (t.contains(v.label,'@') and (' '..v.label) or v.label) or '')
    end
    reload:set_text(d and '重新读取' or '重试')
    reload:set_style({bg_color=has_action and c.raised or c.accent,text_color=has_action and c.text or c.ink})
end
refresh=function()
    local ok,err=t.request('data.cards',render)
    if ok then reload:set_text('读取中')
    elseif err~='busy' then render(nil,err) end
end
reload:on('clicked',refresh)
screen:load()
refresh()
t.every(30000,refresh)
