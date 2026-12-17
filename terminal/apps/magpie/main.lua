local lv,t=require('lvgl'),require('terminal')
lv.init()
local screen,c=lv.create_screen(),t.theme()
screen:set_style({bg_color=c.bg,bg_opa=255})
local function label(x,y,w,text,color,font)
    local el=lv.label(screen,{x=x,y=y,w=w,h=41,text=text})
    el:set_style({text_color=color,font=font or 'body'})
    return el
end
local function panel(x,y,w,h,color,radius)
    local el=lv.label(screen,{x=x,y=y,w=w,h=h,text=''})
    el:set_style({bg_color=color,bg_opa=255,radius=radius})
    return el
end
label(34,74,250,'AI 用量',c.text,'title')
local stamp=label(466,80,220,'等待更新',c.muted,'small')
local heading=label(34,122,652,'读取中',c.muted,'small')
local rows,bars={},{}
for i=1,4 do
    rows[i]={bg=panel(760,0,652,86,c.card,15),title=label(760,0,343,'',c.text),
             value=label(760,0,284,'',c.text,'body'),note=label(760,0,618,'',c.muted,'small')}
end
for i=1,2 do
    bars[i]=lv.bar(screen,{x=760,y=0,w=612,h=18,value=0})
end
local note=label(34,545,652,'',c.muted,'small')
local pages={'总览','模型','趋势','额度'}
local buttons={}
local page,data,err=1,nil,nil
local function row(i,a,b,sub,warn)
    local r=rows[i]
    local y=161+(i-1)*93
    r.bg:set_size(652,86)
    r.bg:set_pos(34,y)
    r.title:set_pos(54,y+8)
    r.value:set_pos(398,y+8)
    r.value:set_size(275,41)
    r.note:set_pos(54,y+50)
    r.title:set_text(a)
    r.value:set_text(b)
    r.value:set_style({text_color=warn and c.warning or c.text,font='body'})
    r.note:set_text(sub)
end
local function quota(i,title,peak,seen)
    local r=rows[i]
    local y=162+(i-1)*188
    r.bg:set_size(652,172)
    r.bg:set_pos(34,y)
    r.title:set_pos(54,y+22)
    r.title:set_text(title..'窗口')
    r.value:set_pos(493,y+3)
    r.value:set_size(185,72)
    r.value:set_text(peak and (peak..'%') or '--')
    local color=c.muted
    if peak then color=peak>=100 and c.danger or peak>=90 and c.warning or c.green end
    r.value:set_style({text_color=color,font=peak and 'large' or 'body'})
    r.note:set_pos(54,y+117)
    if peak and seen then
        bars[i]:set_style({bg_color=c.raised,text_color=color,radius=9})
        bars[i]:set_value(peak)
        bars[i]:set_pos(54,y+83)
        r.note:set_text('剩余 '..(100-peak)..'%    '..seen..' 个窗口取最高值')
    else
        r.note:set_text('未收到有效额度，暂不显示进度')
    end
end
local function money(p)
    return p.usd and ('$'..p.usd) or '--'
end
local function detail(p)
    return (p.calls or '--')..' 次  '..(p.tokens or '--')..' tokens'..((p.missing or 0)>0 and '  有缺价' or '')
end
local offset=0
local function render()
    for i,r in ipairs(rows) do
        r.bg:set_pos(760,0)
        r.title:set_pos(760,0)
        r.value:set_pos(760,0)
        r.note:set_pos(760,0)
        buttons[i]:set_style({bg_color=i==page and c.accent or c.raised,text_color=i==page and c.ink or c.text})
    end
    for _,bar in ipairs(bars) do bar:set_pos(760,0) end
    note:set_text('')
    local d=data
    if not d then
        stamp:set_text(err and '数据不可用' or '等待更新')
        local messages={offline='连接已断开',timeout='请求超时',denied='无读取权限',unsupported='固件暂不支持',stale='数据已过期'}
        heading:set_text(err and (messages[err] or '采集暂不可用') or '正在读取近 24 小时用量')
        if err then row(1,'点击下方任一分页','','重新获取数据') end
        return
    end
    stamp:set_text((d.simulated and '模拟  ' or '采集  ')..(d.at or '--'))
    local p=d.total or {}
    if page==1 then
        heading:set_text('最近 24 小时')
        row(1,'已知费用  USD',money(p),'缺价 '..(p.missing or '--')..' 行，未计入费用',(p.missing or 0)>0)
        row(2,'总 tokens',p.tokens or '--','输入、输出、缓存读写合计')
        row(3,'最终请求',(p.calls or '--')..' 次','其中失败 '..(d.failed or '--')..' 次',(d.failed or 0)>0)
        row(4,'转交尝试',(d.forwarded or '--')..' 次','费用与用量计入，不重复计请求')
        note:set_text(p.calls==0 and d.forwarded==0 and '窗口内无记录' or '按记录估算，时间为采集端本地时间')
    elseif page==2 or page==3 then
        local models=page==2
        heading:set_text(models and '近 24 小时已知费用前四组' or '近 24 小时，每段 6 小时')
        local names={'24 至 18 小时前','18 至 12 小时前','12 至 6 小时前','最近 6 小时'}
        local list=models and d.models or d.trend
        for i=1,4 do
            local part=list and list[i]
            if part then row(i,models and (part.name or '--') or names[i],money(part),detail(part),(part.missing or 0)>0) end
        end
        note:set_text((not list or not list[1]) and '暂无记录' or '美元仅含已知费用，缺价另行标注')
    else
        local accounts=d.accounts
        if accounts and #accounts>0 then
            heading:set_text('订阅账号 · 最近上报的已用比例')
            local lines={}
            for _,a in ipairs(accounts) do
                if a.windows then
                    if #a.windows==0 then lines[#lines+1]={a.name,'暂无额度',''} end
                    for j=1,#a.windows,2 do
                        lines[#lines+1]={a.name,a.windows[j],a.windows[j+1] or ''}
                    end
                else
                    lines[#lines+1]={a.name,'5h '..(a.h5 and a.h5..'%' or '--'),'7d '..(a.d7 and a.d7..'%' or '--')}
                end
            end
            if offset>=#lines then offset=0 end
            local last=offset
            for i=1,4 do
                local a=lines[offset+i]
                if a then
                    row(i,a[1],a[2],a[3])
                    last=offset+i
                end
            end
            note:set_text(#accounts..'/'..(d.account_count or #accounts)..' 账号  '..(offset+1)..'-'..last..'/'..#lines..' 行  再点额度翻页')
        else
            heading:set_text('订阅额度 · 最近上报的已用比例')
            quota(1,'5 小时',d.peak_5h,d.seen_5h)
            quota(2,'7 天',d.peak_7d,d.seen_7d)
            note:set_text('窗口可能来自不同账号，上报可能滞后')
        end
    end
end
local function refresh()
    local ok,reason=t.request('data.magpie',function(value,why)
        data=value
        err=why or (not value and 'unavailable')
        render()
    end)
    if not ok and reason~='busy' then data=nil err=reason or 'unavailable' render() end
end
panel(34,588,652,2,c.raised,0)
local back=lv.button(screen,{x=34,y=612,w=84,h=84,text='@back'})
back:set_style({bg_color=c.raised,text_color=c.text,bg_opa=255,radius=14})
back:on('clicked',t.exit)
for i,name in ipairs(pages) do
    local b=lv.button(screen,{x=132+(i-1)*142,y=612,w=128,h=84,text=name})
    b:set_style({bg_color=c.raised,bg_opa=255,radius=14,text_color=c.text})
    buttons[i]=b
    b:on('clicked',function()
        offset=page==4 and i==4 and offset+4 or 0
        page=i
        render()
        if not data then refresh() end
    end)
end
render()
screen:load()
refresh()
t.every(60000,refresh)
