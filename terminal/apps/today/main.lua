local lv,t=require('lvgl'),require('terminal')
lv.init()
local screen,c=lv.create_screen(),t.theme()
screen:set_style({bg_color=c.bg,bg_opa=255})
local function text(x,y,w,s,color,font)
    local o=lv.label(screen,{x=x,y=y,w=w,h=41,text=s})
    o:set_style({text_color=color,font=font or 'body'})
    return o
end
local function panel(y,h,color,r)
    local o=lv.label(screen,{x=34,y=y,w=652,h=h,text=''})
    o:set_style({bg_color=color,bg_opa=255,radius=r})
end
local function button(x,w,s,bg,fg)
    local b=lv.button(screen,{x=x,y=612,w=w,h=84,text=s})
    b:set_style({bg_color=bg,bg_opa=255,radius=14,text_color=fg})
    return b
end
text(34,75,110,'今日',c.text,'title')
local date=text(149,75,349,'',c.muted,'body')
local status=text(557,82,129,'读取中',c.warning,'small')
panel(128,208,c.card,15)
local days={}
for i,day in ipairs({'今天','明天'}) do
    local y=132+(i-1)*100
    local icon=lv.image(screen,{x=760,y=y,src='cloud'})
    text(159,y+15,92,day,c.muted,'small')
    days[i]={icon=icon,value=text(159,y+44,512,'--',c.text,'title'),y=y}
end
local calendar=text(240,147,426,'',c.green,'small')
local updated=text(40,352,646,'天气更新  --',c.muted,'small')
panel(392,178,c.card,15)
local health={}
for i,name in ipairs({'步数','睡眠','体重'}) do
    local y=404+(i-1)*58
    text(54,y,100,name,c.muted)
    health[i]={value=text(166,y,263,'--',c.text),stamp=text(475,y+6,190,'--',c.muted,'small')}
end
panel(588,2,c.raised,0)
button(34,84,'@back',c.raised,c.text):on('clicked',t.exit)
local reload=button(132,554,'刷新',c.accent,c.ink)

-- Only classify explicit source text. A bare temperature, missing data or an
-- unknown weather condition has no icon, and never implies a sunny day.
local function symbol(s)
    if not s then return end
    local has=t.contains
    if has(s,'雷') then return 'storm' end
    if has(s,'雪') or has(s,'冰雹') then return 'snow' end
    if has(s,'雨') then return 'rain' end
    if has(s,'雾') or has(s,'霾') then return 'fog' end
    if has(s,'多云') or (has(s,'晴') and has(s,'阴')) then return 'mix' end
    if has(s,'阴') then return 'cloud' end
    if has(s,'晴') then return 'sun' end
end
local function forecast(row,s)
    local image=symbol(s)
    if image then row.icon:set_src(image) end
    row.icon:set_pos(image and 46 or 760,row.y)
    row.value:set_text(s or '--')
end
local function metric(i,value,stamp,today)
    local row=health[i]
    local current=stamp and stamp==today
    row.value:set_text(value or '--')
    row.stamp:set_text(value and (current and '今天' or stamp or '日期未知') or '--')
    row.stamp:set_style({text_color=current and c.green or (value and c.warning or c.muted)})
end
local function render(d,err)
    local ok=d and d.date and not err
    if not ok then d={} end
    local reason=err=='offline' and '离线' or err=='timeout' and '请求超时' or '暂不可用'
    status:set_text(ok and (d.simulated and '模拟数据' or '') or reason)
    date:set_text(ok and (d.date..'  '..(d.weekday or '')) or '')
    calendar:set_text(ok and (d.calendar or '日历不可用') or '请稍后重试')
    calendar:set_style({text_color=d.calendar and d.calendar~='日历已过期' and c.green or c.warning})
    forecast(days[1],d.weather)
    forecast(days[2],d.tomorrow)
    updated:set_text('天气更新  '..(d.updated or '--'))
    metric(1,d.steps and (d.steps..' 步'),d.steps_date,d.date)
    metric(2,d.sleep,d.sleep_date,d.date)
    metric(3,d.weight,d.weight_date,d.date)
    reload:set_text(ok and '刷新' or '重试')
end
local function refresh()
    local ok,err=t.request('data.today',render)
    if ok then reload:set_text('读取中')
    elseif err~='busy' then render(nil,err) end
end
reload:on('clicked',refresh)
screen:load()
refresh()
t.every(60000,refresh)
