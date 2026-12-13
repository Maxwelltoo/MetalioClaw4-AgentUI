local lv,t=require('lvgl'),require('terminal')
lv.init()
local screen=lv.create_screen()
local ink,card,white,muted,mint,amber=0x101922,0x1B2B39,0xEFF6FA,0xADBFD0,0x6BE9C0,0xFFBF71
screen:set_style({bg_color=ink,bg_opa=255})
local function label(x,y,w,text,color)
    local el=lv.label(screen,{x=x,y=y,w=w,h=42,text=text})
    el:set_style({text_color=color})
    return el
end
label(32,69,250,'Magpie  /  AI',mint)
local stamp=label(304,69,388,'等待更新',muted)
local heading=label(32,118,658,'正在读取近 24 小时用量',white)
local rows={}
for i=1,4 do
    local y=169+(i-1)*90
    local bg=lv.label(screen,{x=30,y=y,w=660,h=82,text=''})
    bg:set_style({bg_color=card,bg_opa=255,radius=14})
    rows[i]={label(48,y+3,365,'',white),label(420,y+3,260,'',mint),label(48,y+41,620,'',muted)}
end
local note=label(34,536,654,'',muted)
local pages={'总览','模型','趋势','额度'}
local buttons={}
local page,data,err=1,nil,nil
local function row(i,a,b,c,warn)
    local r=rows[i]
    r[1]:set_text(a or '')
    r[2]:set_text(b or '')
    r[2]:set_style({text_color=warn and amber or mint})
    r[3]:set_text(c or '')
end
local function money(p)
    return p.usd and ('$'..p.usd) or '--'
end
local function detail(p)
    return (p.calls or '--')..' 次  '..(p.tokens or '--')..' tokens  '..((p.missing or 0)>0 and '有缺价' or '')
end
local function render()
    for i=1,4 do
        row(i)
        buttons[i]:set_style({bg_color=i==page and mint or card,text_color=i==page and ink or white})
    end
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
        heading:set_text('近 24 小时  /  滚动统计')
        row(1,'已知费用  USD',money(p),'缺价 '..(p.missing or '--')..' 行，未计入费用',(p.missing or 0)>0)
        row(2,'总 tokens',p.tokens or '--','输入、输出、缓存读写合计')
        row(3,'最终请求',(p.calls or '--')..' 次','其中失败 '..(d.failed or '--')..' 次',(d.failed or 0)>0)
        row(4,'转交尝试',(d.forwarded or '--')..' 次','费用与用量计入，不重复计请求')
        note:set_text(p.calls==0 and d.forwarded==0 and '窗口内无记录' or '费用按记录估算，时间为采集端本地时间')
    elseif page==2 or page==3 then
        local models=page==2
        heading:set_text(models and '近 24 小时  /  已知费用前四组' or '近 24 小时  /  每段 6 小时')
        local names={'24 至 18 小时前','18 至 12 小时前','12 至 6 小时前','最近 6 小时'}
        local list=models and d.models or d.trend
        for i=1,4 do
            local part=list and list[i]
            if part then row(i,models and (part.name or '--') or names[i],money(part),detail(part),(part.missing or 0)>0) end
        end
        note:set_text((not list or not list[1]) and '暂无记录' or '美元仅含已知费用，橙色表示缺价')
    else
        heading:set_text('订阅额度  /  最近上报的已用比例')
        local function quota(i,title,peak,seen)
            row(i,title,peak and (peak..'%') or '--',seen and ('已识别 '..seen..' 个窗口，显示最高值') or '未读到可识别窗口',peak and peak>=90)
        end
        quota(1,'5 小时',d.peak_5h,d.seen_5h)
        quota(2,'7 天',d.peak_7d,d.seen_7d)
        row(3,'窗口独立统计','','两个最高值可能来自不同账号')
        row(4,'上报时间未知','','额度可能滞后，以服务商为准')
        note:set_text('仅统计明确标注 5h 或 7d 的百分比')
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
for i=1,5 do
    local b=lv.button(screen,{x=30+(i-1)*134,y=588,w=124,h=84,text=pages[i] or '退出'})
    b:set_style({bg_color=card,bg_opa=255,radius=16,text_color=white})
    buttons[i]=b
    b:on('clicked',function()
        if i==5 then t.exit() return end
        page=i
        render()
        if not data then refresh() end
    end)
end
render()
screen:load()
refresh()
t.every(60000,refresh)
