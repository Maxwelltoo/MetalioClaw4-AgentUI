local lv,t=require('lvgl'),require('terminal')
lv.init()
local screen=lv.create_screen()
local bg,card,sea=0x0C1722,0x172939,0x103736
local paper,muted,mint,sun=0xF4F7FA,0xB3C8D8,0x75E7C8,0xFFCA80
local function paint(o,c,fg,r)
    o:set_style({bg_color=c,bg_opa=255,text_color=fg,radius=r})
end
paint(screen,bg,paper,0)
local function text(x,y,w,s,c)
    local o=lv.label(screen,{x=x,y=y,w=w,h=43,text=s})
    o:set_style({text_color=c})
    return o
end
local function panel(y,h,c)
    local o=lv.label(screen,{x=30,y=y,w=660,h=h,text=''})
    paint(o,c,paper,18)
end
local function button(x,w,s,c,fg)
    local o=lv.button(screen,{x=x,y=586,w=w,h=86,text=s})
    paint(o,c,fg,18)
    return o
end
local date=text(36,68,365,'今日',paper)
local status=text(408,68,280,'正在读取',muted)
panel(122,174,sea)
local kind=text(52,136,616,'等待日历',mint)
text(52,188,100,'今天',muted)
local now=text(164,188,508,'--',paper)
text(52,240,100,'明天',muted)
local nextday=text(164,240,508,'--',paper)
local update=text(36,306,650,'天气更新  --',muted)
local rows={}
for i,name in ipairs({'步数','睡眠','体重'}) do
    local y=352+(i-1)*76
    panel(y,68,card)
    text(52,y+15,104,name,muted)
    rows[i]={value=text(164,y+15,272,'--',paper),stamp=text(444,y+15,230,'--',muted)}
end
local reload=button(30,384,'刷新',mint,bg)
local exit=button(430,260,'退出',card,paper)
local function row(i,value,stamp,today)
    local r=rows[i]
    r.value:set_text(value or '--')
    local current=stamp and stamp==today
    r.stamp:set_text(value and (current and '今天' or stamp or '日期未知') or '--')
    r.stamp:set_style({text_color=current and mint or (value and sun or muted)})
end
local function render(d,err)
    local ok=d and d.date and not err
    if not ok then d={} end
    local state=err=='offline' and '离线' or '暂不可用'
    if ok then state=d.simulated and '模拟数据' or '今日概览' end
    status:set_text(state)
    status:set_style({text_color=ok and not d.simulated and mint or sun})
    date:set_text(ok and (d.date..'   '..(d.weekday or '')) or '今日')
    kind:set_text(ok and (d.calendar or '日历不可用') or '请稍后刷新')
    kind:set_style({text_color=d.calendar and d.calendar~='日历已过期' and mint or sun})
    now:set_text(d.weather or '--')
    nextday:set_text(d.tomorrow or '--')
    update:set_text('天气更新  '..(d.updated or '--'))
    row(1,d.steps and (d.steps..' 步'),d.steps_date,d.date)
    row(2,d.sleep,d.sleep_date,d.date)
    row(3,d.weight,d.weight_date,d.date)
    reload:set_text(ok and '刷新' or '重试')
end
local function refresh()
    local accepted,reason=t.request('data.today',render)
    if accepted then reload:set_text('读取中')
    elseif reason~='busy' then render(nil,reason) end
end
reload:on('clicked',refresh)
exit:on('clicked',function() t.exit() end)
screen:load()
refresh()
t.every(60000,refresh)
