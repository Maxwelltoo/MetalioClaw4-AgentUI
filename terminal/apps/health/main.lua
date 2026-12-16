local lv,t=require('lvgl'),require('terminal')
lv.init()
local screen,c=lv.create_screen(),t.theme()
screen:set_style({bg_color=c.bg,bg_opa=255})
local function text(x,y,w,s,color,font,h)
    local o=lv.label(screen,{x=x,y=y,w=w,h=h or 41,text=s})
    o:set_style({text_color=color,font=font or 'body'})
    return o
end
local function panel(x,y,w,h,color,r)
    local o=lv.label(screen,{x=x,y=y,w=w,h=h,text=''})
    o:set_style({bg_color=color,bg_opa=255,radius=r})
end
local function button(x,w,s,bg,fg)
    local b=lv.button(screen,{x=x,y=612,w=w,h=84,text=s})
    b:set_style({bg_color=bg,bg_opa=255,radius=14,text_color=fg})
    return b
end
text(34,75,102,'健康',c.text,'title')
local date=text(143,76,375,'',c.muted)
local status=text(540,82,146,'读取中',c.warning,'small')
local steps={}
for i,label in ipairs({'今天步数','昨天步数'}) do
    local x=34+(i-1)*334
    panel(x,128,318,163,c.card,15)
    text(x+20,147,276,label,c.muted)
    steps[i]=text(x+20,197,284,'--',i==1 and c.green or c.text,'large',77)
end
panel(34,305,652,148,c.card,15)
text(54,325,180,'最近睡眠',c.muted)
local sleep=text(272,321,394,'--',c.text,'title')
local period=text(54,392,322,'--',c.muted,'small')
local sleepdate=text(393,392,270,'--',c.muted,'small')
panel(34,467,652,105,c.card,15)
text(54,502,114,'体重',c.muted)
local weight=text(178,499,272,'--',c.text,'title')
local weightdate=text(459,509,215,'--',c.muted,'small')
panel(34,588,652,2,c.raised,0)
button(34,84,'@back',c.raised,c.text):on('clicked',t.exit)
local reload=button(132,554,'刷新',c.accent,c.ink)
local function count(i,n,stamp)
    local value=n and n..' 步' or '--'
    steps[i]:set_text(value)
    steps[i]:set_style({font=n and n>=100000 and 'body' or 'large'})
end
local function render(d,err)
    local ok=d and d.date and not err
    if not ok then d={} end
    local reason=err=='offline' and '离线' or err=='timeout' and '请求超时' or '暂不可用'
    local has=d.steps or d.yesterday or d.sleep or d.weight
    status:set_text(ok and (d.simulated and '模拟数据' or has and '' or '暂无记录') or reason)
    date:set_text(ok and (d.date..'  '..(d.weekday or '')) or '')
    count(1,d.steps)
    count(2,d.yesterday)
    sleep:set_text(d.sleep or '--')
    period:set_text(d.period or '--')
    sleepdate:set_text(d.sleep and (d.sleep_date or '日期未知') or '--')
    sleepdate:set_style({text_color=d.sleep and not d.sleep_date and c.warning or c.muted})
    weight:set_text(d.weight or '--')
    weightdate:set_text(d.weight_date or '--')
    reload:set_text(ok and '刷新' or '重试')
end
local function refresh()
    local ok,err=t.request('data.health',render)
    if ok then reload:set_text('读取中')
    elseif err~='busy' then render(nil,err) end
end
reload:on('clicked',refresh)
screen:load()
refresh()
t.every(60000,refresh)
