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
local function button(x,y,w,s,bg,fg)
    local b=lv.button(screen,{x=x,y=y,w=w,h=84,text=s})
    b:set_style({bg_color=bg,bg_opa=255,radius=14,text_color=fg})
    return b
end
text(34,75,102,'天气',c.text,'title')
local date=text(143,76,375,'',c.muted)
local status=text(540,82,146,'读取中',c.warning,'small')
panel(128,180,c.card,15)
local icon=lv.image(screen,{x=760,y=170,src='cloud'})
local chosen=text(168,144,260,'',c.green,'small')
local sky=text(168,185,249,'--',c.text,'title')
local temp=text(431,185,243,'--',c.text,'title')
local night=text(168,246,498,'--',c.muted)
panel(322,96,c.card,15)
local measures={}
for i,name in ipairs({'降水量','湿度','紫外线指数'}) do
    local x=58+(i-1)*210
    text(x,331,194,name,c.muted,'small')
    measures[i]=text(x,365,194,'--',c.text)
end
local calendar=text(35,436,286,'',c.muted,'small')
local updated=text(333,436,353,'',c.muted,'small')
panel(588,2,c.raised,0)
button(34,612,84,'@back',c.raised,c.text):on('clicked',t.exit)
local reload=button(132,612,554,'刷新',c.accent,c.ink)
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
local tabs,days,index,base={},{},1,nil
local function select(i)
    index=i
    for j,b in ipairs(tabs) do
        b:set_text(days[j] and days[j].label or '--')
        b:set_style({bg_color=i==j and c.accent or c.raised,text_color=i==j and c.ink or c.text})
    end
    local row=days[i] or {}
    chosen:set_text(row.date or '暂无预报')
    local image=symbol(row.sky)
    if image then icon:set_src(image) end
    icon:set_pos(image and 52 or 760,170)
    sky:set_text(row.sky or '--')
    temp:set_text(row.temp or '--')
    night:set_text('夜间    '..(row.night or '--'))
    measures[1]:set_text(row.rain or '--')
    measures[2]:set_text(row.humidity and (row.humidity..'%') or '--')
    measures[3]:set_text(row.uv and (row.uv..'') or '--')
end
for i=1,7 do
    local b=button(34+(i-1)*94,481,88,'--',c.raised,c.text)
    tabs[i]=b
    b:on('clicked',function() if days[i] then select(i) end end)
end
local function render(d,err)
    local ok=d and d.date and not err
    if not ok then d={} end
    local reason=err=='offline' and '离线' or err=='timeout' and '请求超时' or '暂不可用'
    days=d.days or {}
    if base~=d.date or not days[index] then index=1 end
    base=d.date
    status:set_text(ok and days[1] and (d.simulated and '模拟数据' or '') or reason)
    date:set_text(ok and (d.date..'  '..(d.weekday or '')) or '')
    calendar:set_text(ok and (d.calendar or '日历不可用') or '请稍后重试')
    calendar:set_style({text_color=d.calendar and d.calendar~='日历已过期' and c.green or c.warning})
    updated:set_text('更新  '..(d.updated or '--'))
    select(index)
    reload:set_text(days[1] and '刷新' or '重试')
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
