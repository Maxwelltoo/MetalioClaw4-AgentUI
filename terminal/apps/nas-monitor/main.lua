local lv,t=require('lvgl'),require('terminal')
lv.init()
local screen,c=lv.create_screen(),t.theme()
screen:set_style({bg_color=c.bg,bg_opa=255})
local function label(x,y,w,h,text,color,font)
    local o=lv.label(screen,{x=x,y=y,w=w,h=h,text=text})
    o:set_style({text_color=color,font=font or 'body'})
    return o
end
local function panel(y,h,color,r)
    local el=label(34,y,652,h,'',c.text)
    el:set_style({bg_color=color,bg_opa=255,radius=r})
end
local function button(x,w,text)
    local b=lv.button(screen,{x=x,y=612,w=w,h=84,text=text})
    b:set_style({bg_color=c.raised,bg_opa=255,text_color=c.text,radius=14})
    return b
end
label(34,78,269,42,'NAS 状态',c.text,'title')
local state=label(450,84,236,40,'正在读取',c.muted,'small')
local rows={}
for i=1,4 do
    local y=137+(i-1)*98
    panel(y,88,c.card,15)
    local name=label(54,y+9,345,42,'',c.text)
    local value=label(422,y+9,248,42,'--',c.text,'title')
    local bar=lv.bar(screen,{x=760,y=y+60,w=612,h=14,value=0})
    rows[i]={name=name,value=value,bar=bar,y=y}
end
local note=label(34,545,652,38,'',c.muted,'small')
panel(588,2,c.raised,0)
button(34,84,'@back'):on('clicked',t.exit)
local overview=button(132,270,'资源')
local jobs=button(416,270,'任务')
local tasks=false
local function display(v,suffix)
    if v==nil then return '--' end
    return v..suffix
end
local function row(i,name,value,ratio,alert)
    local r=rows[i]
    r.name:set_text(name)
    r.value:set_text(value)
    local color=alert and c.warning or c.green
    r.value:set_style({text_color=alert and c.warning or c.text})
    r.name:set_pos(54,r.y+(ratio and 9 or 24))
    r.value:set_pos(422,r.y+(ratio and 9 or 24))
    if ratio then
        r.bar:set_style({bg_color=c.raised,text_color=color,radius=7})
        r.bar:set_value(ratio)
    end
    r.bar:set_pos(ratio and 54 or 760,r.y+60)
end
local offset=0
local function render(d,err)
    local online=d~=nil
    d=d or {}
    local status=err=='stale' and '数据已过期' or '等待采集器'
    if err=='unsupported' then status='需升级固件' end
    if online then status=d.simulated and '模拟数据' or (d.age_s and ('更新于 '..d.age_s..' 秒前') or '已获取快照') end
    state:set_text(status)
    state:set_style({text_color=online and c.green or c.warning})
    if tasks then
        local list=d.containers or {}
        if #list>0 then
            if offset>=#list then offset=0 end
            local last=offset
            for i=1,4 do
                local item=list[offset+i]
                if item then
                    last=offset+i
                    local bad=item.state~='running'
                    row(i,item.name,item.state..(item.status and item.status~='' and '  '..item.status or ''),nil,bad)
                else
                    row(i,'','',nil,false)
                end
            end
            note:set_text((offset+1)..'-'..last..' / '..(d.container_count or #list)..' 个容器'..
                ((d.container_count or 0)>#list and ('  已载入 '..#list..' 个') or '')..
                (#list>4 and '  再点任务翻页' or ''))
        elseif d.containers then
            for i=1,4 do row(i,'','',nil,false) end
            note:set_text(d.container_count==0 and '暂无容器' or '容器列表不可用')
        else
            local ratio=d.total and d.total>0 and d.running and d.running<=d.total and d.running*100/d.total or nil
            row(1,'容器运行中',display(d.running,'')..' / '..display(d.total,''),ratio)
            row(2,'健康检查异常',display(d.unhealthy,' 个'),nil,(d.unhealthy or 0)>0)
            row(3,'非零退出',display(d.failed,' 个'),nil,(d.failed or 0)>0)
            row(4,'系统任务队列',display(d.jobs,' 项'))
            note:set_text(online and 'Docker 容器   /   systemd 当前任务' or '采集器断开时不显示旧读数')
        end
    else
        local names={'CPU','内存','数据卷   01','数据卷   02'}
        local values={d.cpu,d.memory,d.vol1,d.vol2}
        for i=1,4 do
            local v=values[i]
            row(i,names[i],display(v,'%'),v,v and v>=90)
        end
        note:set_text(online and ('持续运行   '..display(d.hours,' 小时')) or '采集器断开时不显示旧读数')
    end
end
local function refresh()
    local ok,why=t.request('data.nas-monitor',render)
    if not ok and why~='busy' then render(nil,why) end
end
local function tab(show_tasks)
    offset=tasks and show_tasks and offset+4 or 0
    tasks=show_tasks
    overview:set_style({bg_color=tasks and c.raised or c.accent,text_color=tasks and c.text or c.ink})
    jobs:set_style({bg_color=tasks and c.accent or c.raised,text_color=tasks and c.ink or c.text})
    refresh()
end
overview:on('clicked',function() tab(false) end)
jobs:on('clicked',function() tab(true) end)
screen:load()
tab(false)
t.every(1000,refresh)
