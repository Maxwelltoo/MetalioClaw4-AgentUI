local lv, t = require('lvgl'), require('terminal')
lv.init()
local screen = lv.create_screen()
local navy, card, track = 0x0C1523, 0x16263A, 0x30445C
local mint, blue, white, gray, amber = 0x66E6BF, 0x82BAFF, 0xF0F6FF, 0xA2B7CE, 0xFFBB70
local function style(obj, bg, fg, r)
    obj:set_style({bg_color=bg,bg_opa=255,radius=r,text_color=fg})
end
style(screen,navy,white,0)
local function label(x,y,w,h,text,color)
    local obj=lv.label(screen,{x=x,y=y,w=w,h=h,text=text})
    obj:set_style({text_color=color})
    return obj
end
local function block(x,y,w,h,color,r)
    local obj=label(x,y,w,h,'',white)
    style(obj,color,white,r)
    return obj
end
local function button(x,w,text)
    local b=lv.button(screen,{x=x,y=586,w=w,h=86,text=text})
    style(b,card,white,18)
    return b
end
block(32,74,8,32,mint,4)
label(56,69,245,46,'NAS   /   状态',white)
local state=label(325,70,370,46,'正在读取',gray)
local rows={}
for i=1,4 do
    local y=131+(i-1)*98
    block(30,y,660,86,card,16)
    local name=label(54,y+12,365,42,'',gray)
    local value=label(459,y+12,210,42,'--',white)
    block(54,y+62,612,7,track,3)
    local bar=block(54,y+62,1,7,track,3)
    rows[i]={name=name,value=value,bar=bar}
end
local note=label(36,532,658,46,'',gray)
local overview=button(30,218,'资源')
local jobs=button(262,218,'任务')
local exit=button(494,196,'退出')
local tasks=false
local function display(v,suffix)
    if v==nil then return '--' end
    return v .. suffix
end
local function row(i,name,value,ratio,alert)
    local r=rows[i]
    r.name:set_text(name)
    r.value:set_text(value)
    local color=alert and amber or (i<3 and mint or blue)
    r.value:set_style({text_color=alert and amber or white})
    local width=ratio and (ratio*612//100) or 0
    r.bar:set_size(width>0 and width or 1,7)
    r.bar:set_style({bg_color=width>0 and color or track})
end
local function render(d,err)
    local online=d~=nil
    d=d or {}
    local status=err=='stale' and '数据已过期' or '等待采集器'
    if err=='unsupported' then status='需升级固件' end
    if online then status=d.simulated and '模拟数据' or ('更新于 ' .. d.age_s .. ' 秒前') end
    state:set_text(status)
    state:set_style({text_color=online and mint or amber})
    if tasks then
        local ratio=d.total and d.total>0 and d.running and d.running*100//d.total or nil
        row(1,'容器运行中',display(d.running,'') .. ' / ' .. display(d.total,''),ratio)
        row(2,'健康检查异常',display(d.unhealthy,' 个'),nil,(d.unhealthy or 0)>0)
        row(3,'非零退出',display(d.failed,' 个'),nil,(d.failed or 0)>0)
        row(4,'系统任务队列',display(d.jobs,' 项'))
        note:set_text(online and 'Docker 容器   /   systemd 当前任务' or '采集器断开时不显示旧读数')
    else
        local names={'CPU','内存','数据卷   01','数据卷   02'}
        local values={d.cpu,d.memory,d.vol1,d.vol2}
        for i=1,4 do
            local v=values[i]
            row(i,names[i],display(v,' %'),v,v and v>=90)
        end
        note:set_text(online and ('持续运行   ' .. display(d.hours,' 小时')) or '采集器断开时不显示旧读数')
    end
end
local subscribed = false
local function refresh()
    if not subscribed and t.subscribe then subscribed=t.subscribe('nas.status') end
    local ok,why=t.request('nas.status',render)
    if not ok and why~='busy' then render(nil,why) end
end
local function tab(show_tasks)
    tasks=show_tasks
    style(overview,tasks and card or mint,tasks and white or navy,18)
    style(jobs,tasks and mint or card,tasks and navy or white,18)
    refresh()
end
overview:on('clicked',function() tab(false) end)
jobs:on('clicked',function() tab(true) end)
exit:on('clicked',function() t.exit() end)
screen:load()
tab(false)
if t.every then t.every(1000,refresh) end
