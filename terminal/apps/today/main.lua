local lv,t=require('lvgl'),require('terminal')
lv.init()
local screen,c=lv.create_screen(),t.theme()
screen:set_style({bg_color=c.bg,bg_opa=255})
local function label(x,y,w,h,text,font,color,align)
    local o=lv.label(screen,{x=x,y=y,w=w,h=h,text=text or ''})
    o:set_style({font=font or 'body',text_color=color or c.text,align=align or 'left',ellipsis=true})
    return o
end
local function button(x,y,w,h,text)
    local b=lv.button(screen,{x=x,y=y,w=w,h=h,text=text})
    b:set_style({bg_color=c.raised,bg_opa=255,radius=18,text_color=c.text})
    return b
end
local function panel(x,y,w,h,color,r)
    local p=lv.label(screen,{x=x,y=y,w=w,h=h,text=''})
    p:set_style({bg_color=color,bg_opa=255,radius=r})
    return p
end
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
label(34,77,156,42,'天气','title')
local stamp=label(192,86,417,28,'正在更新','small',c.muted,'right')
local retry=button(626,66,60,60,'@retry')
retry:set_style({bg_opa=0,text_color=c.muted})
lv.image(screen,{x=34,y=135,src='mountains'}):scale(544)
lv.image(screen,{x=386,y=255,src='shore'}):scale(400)
local scene=lv.image(screen,{x=386,y=135,src='overcast'})
scene:scale(400)
local white=0xffffff
local when=label(58,150,400,30,'','small',white)
local high=label(57,185,160,75,'--','number',white)
local sky=label(196,207,190,40,'','title',white)
local night=label(58,280,525,42,'','body',white)
local measures={}
for i,name in ipairs({'降水量','湿度','紫外线指数'}) do
    local x=35+(i-1)*217
    if i>1 then panel(x,365,2,52,c.raised,0) end
    lv.image(screen,{x=x+13,y=370,src=({'precip','humidity','uv'})[i]})
    label(x+61,354,154,28,name,'small',c.muted)
    measures[i]=label(x+61,383,154,42,'--','title',c.text)
end
local tabs,index,days,cache={},1,{},nil
local date,calendar
local function select(i)
    if i<1 or i>7 or (not days[i] and i~=1) then return end
    index=i
    local row=days[i] or {}
    for j,tab in ipairs(tabs) do
        local on=i==j
        tab.bg:set_style({bg_color=on and c.accent or c.card})
        tab.name:set_style({text_color=on and c.accent or c.muted})
        tab.dot:set_style({bg_color=on and c.accent or c.raised})
    end
    local lo,hi=t.temperatures(row.temp or '')
    local s=symbol(row.sky)
    scene:set_src((s=='sun' or s=='mix') and 'lake' or (s=='rain' or s=='storm') and 'showers' or 'overcast')
    sky:set_style({font=row.sky and #row.sky>15 and 'small' or 'title'})
    when:set_text(i==1 and '今天  ·  最高温度' or (row.label or '')..'  ·  最高温度')
    date:set_text((row.date or '')..'  '..(i==1 and cache and cache.weekday or row.label or ''))
    calendar:set_text(i==1 and cache and cache.calendar or i>1 and ('第 '..i..' 天预报') or '今日')
    high:set_text(hi and hi..'°' or '--')
    sky:set_text(row.sky or '暂无预报')
    night:set_style({font=row.night and #row.night>12 and 'small' or 'body'})
    night:set_text('最低  '..(lo and lo..'°' or '--')..'    夜间  '..(row.night or '--'))
    measures[1]:set_style({font='title'})
    measures[1]:set_text(row.rain or '--')
    if measures[1]:text_width()>154 then measures[1]:set_style({font='small'}) end
    measures[2]:set_text(row.humidity and row.humidity..'%' or '--')
    measures[3]:set_text(row.uv and row.uv..'  '..(row.uv<3 and '低' or row.uv<6 and '中等' or '高') or '--')
end
for i=1,7 do
    local x=34+(i-1)*94
    local tab={bg=button(x,438,88,136,'')}
    panel(x+2,440,84,132,c.card,16)
    tab.name=label(x,451,88,28,'--','small',c.muted,'center')
    tab.icon=lv.image(screen,{x=x+23,y=482,src='cloud'})
    tab.icon:show(false)
    tab.temp=label(x+1,534,86,30,'--','small',c.text,'center')
    tab.dot=panel(558+i*16,650,9,9,c.raised,5)
    tabs[i]=tab
    tab.bg:on('clicked',function() select(i) end)
end
panel(34,588,652,2,c.raised,0)
button(34,612,84,84,'@back'):on('clicked',t.exit)
date=label(145,611,415,43,'','body')
calendar=label(145,660,418,32,'','small',c.muted)
local function render(d,err)
    local valid=d and d.days and d.days[1] and not err
    if not valid then
        stamp:set_text((err=='offline' and '离线' or err=='timeout' and '超时' or '数据不可用')..(cache and ' · 保留上次预报' or ' · 点右侧重试'))
        stamp:set_style({text_color=c.warning})
        if not cache then select(1) end
        return
    end
    if not cache or cache.date~=d.date or not d.days[index] then index=1 end
    cache=d
    days=d.days
    stamp:set_style({text_color=c.muted})
    stamp:set_text(d.simulated and '模拟数据' or d.updated and '更新于 '..d.updated or '无更新时间')
    for j,tab in ipairs(tabs) do
        local day=days[j] or {}
        local icon=symbol(day.sky)
        tab.name:set_text(day.label or '--')
        if icon then tab.icon:set_src(icon) end
        tab.icon:show(icon~=nil)
        local lo,hi=t.temperatures(day.temp or '')
        tab.temp:set_text(hi and hi..'° '..lo..'°' or '--')
    end
    select(index)
end
local function refresh()
    local ok,err=t.request('data.today',render)
    if ok then stamp:set_text('正在更新') elseif err~='busy' then render(nil,err) end
end
retry:on('clicked',refresh)
screen:on('left',function() select(index+1) end)
screen:on('right',function() select(index-1) end)
screen:load()
refresh()
t.every(60000,refresh)
