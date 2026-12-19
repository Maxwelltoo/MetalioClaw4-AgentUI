local lv,t=require('lvgl'),require('terminal')
lv.init()
local screen,c=lv.create_screen(),t.theme()
screen:set_style({bg_color=c.bg,bg_opa=255})
local function button(parent,x,y,w,h,text,fn)
 local b=lv.button(parent,{x=x,y=y,w=w,h=h,text=text})
 b:set_style({bg_color=c.card,bg_opa=255,text_color=c.text,radius=16,font='body'})
 if fn then b:on('clicked',fn) end
 return b
end
local function label(parent)
 return lv.label(parent,{x=0,y=0,w=1,h=1,text=''})
end
local function put(l,x,y,w,h,text,font,color,align,bg,r)
 l:set_size(w,h) l:set_pos(x,y)
 l:set_style({font=font or 'small',text_color=color or c.muted,align=align or 'left',
  ellipsis=true,bg_opa=bg and 255 or 0,bg_color=bg or c.bg,radius=r or 0})
 l:set_text(text) l:show(true)
end
local strip
local page,data,err,busy=1
local render,refresh,back
local tabs,slots,n={},{},0
local function line(...)
 n=n+1 put(slots[n],...)
end
local function box(x,y,w,h,color,r)
 line(x,y,w,h,'',nil,nil,nil,color,r)
end
local stamp=label(screen)
local title=label(screen)
button(screen,624,66,62,60,'@retry',function() refresh() end):set_style({bg_color=c.bg,text_color=c.muted})
local accounts,alerts,full,high={},{},0,0
local selected,only,offset=nil,false,0
local function open(filter)
 page=4 selected=nil only=filter offset=0 render()
end
local jump=button(screen,34,466,652,104,'',function() open(#alerts>0) end)
local filters={}
for i=1,2 do
 filters[i]=button(screen,34+332*(i-1),134,320,62,'',function() open(i==2) end)
end
for i=1,26 do slots[i]=label(screen) end
local list=lv.container(screen,{x=34,y=206,w=658,h=372,scroll='vertical'})
local endmark=label(list)
local rows,items,first={},{}
local function severity(p)
 if not p then return c.muted end
 return p>=100 and c.danger or p>=90 and c.warning or c.green
end
-- Collectors send at most one decimal. Preserve it for ordering and balances.
local function tenths(v)
 local p=t.percent(v)
 if not p then return -1 end
 if t.contains(v,'.') then
  for i=1,9 do if t.contains(v,'.'..i..'%') then return p*10+i end end
 end
 return p*10
end
local function balance(v)
 local used=tenths(v)
 if used<0 then return '' end
 local left=1000-used
 return '剩余 '..(left//10)..(left%10>0 and '.'..(left%10) or '')..'%'
end
local function indexAccounts(d)
 local anchor=(only and alerts or accounts)[offset//146+1]
 accounts={} alerts={} full=0 high=0
 local found
 for _,a in ipairs(d.accounts or {}) do
  local w=a.windows or {}
  if not a.windows then
   if a.h5 then w[#w+1]='5h '..a.h5..'%' end
   if a.d7 then w[#w+1]='7d '..a.d7..'%' end
  end
  local item={name=a.name,w=w,peak=-1}
  local second=-1
  for j,v in ipairs(w) do
   local p=tenths(v)
   if not item.a or p>item.peak then
    item.b=item.a second=item.peak item.a=j item.peak=p
   elseif not item.b or p>second then item.b=j second=p end
  end
  item.score=item.peak
  item.peak=item.score//10
  accounts[#accounts+1]=item
  if selected and selected.name==a.name then
   item.pos=selected.pos found=item
  end
  if item.peak>=90 then
   local pos=#alerts+1
   while pos>1 and alerts[pos-1].score<item.score do
    alerts[pos]=alerts[pos-1] pos=pos-1
   end
   alerts[pos]=item
   if item.peak>=100 then full=full+1 else high=high+1 end
  end
 end
 if anchor then
  for i,item in ipairs(only and alerts or accounts) do
   if item.name==anchor.name then offset=(i-1)*146+offset%146 break end
  end
 end
 selected=found
end
local function fill()
 if page~=4 or #items==0 then return end
 local k=list:scroll_y()//146+1
 if k<1 then k=1 end
 if first==k then return end
 first=k
 for i,r in ipairs(rows) do
  local a=items[k+i-1]
  r.item=a
  r.bg:show(a~=nil) r.name:show(a~=nil) r.info:show(a~=nil)
  local y=(k+i-2)*146
  if a then
   r.bg:set_pos(0,y)
   put(r.name,20,y+9,390,40,a.name,'body',c.text)
   local note=a.note or (#a.w==0 and '暂无额度' or (a.peak==100 and '已用尽' or #a.w..' 个窗口')..'   >')
   put(r.info,416,y+15,210,32,note,nil,a.peak>=90 and severity(a.peak) or c.muted,'right')
  end
  for j=1,2 do
   local idx=a and (j==1 and a.a or a.b)
   local v=idx and a.w[idx]
   local p=v and t.percent(v)
   local l,b=r[j],r[j+2]
   l:show(v~=nil) b:show(p~=nil)
   if selected and a and j==2 then
    put(l,20,y+92,600,32,a.explain,nil,a.color)
   end
   if selected and v and p then v='已用  '..v end
   if v then
    local top=y+52+38*(j-1)
    put(l,20,top,p and 254 or 600,32,v,nil,c.text)
    if p then
     b:set_pos(284,top+8) b:set_value(p//1)
     b:set_style({bg_color=c.raised,text_color=severity(p),radius=6})
    end
   end
  end
 end
end
for i=1,4 do
 local r={}
 r.bg=button(list,0,0,648,136,'',function()
  if selected or not r.item then return end
  offset=list:scroll_y() selected=r.item render()
 end)
 r.name=label(list) r.info=label(list)
 for j=1,2 do
  r[j]=label(list)
  r[j+2]=lv.bar(list,{x=0,y=0,w=342,h=11})
 end
 rows[i]=r
end
list:on('scroll',fill)
local function active(b,on)
 b:set_style({bg_color=on and (c.bg<c.text and 0x163938 or 0xd6f0ed) or c.card,text_color=on and (c.bg<c.text and 0x5eddc9 or 0x007065) or c.muted})
end
local function quotas(d)
 if #accounts==0 then
  if not (d.peak_5h or d.peak_7d) then
   line(34,314,652,42,d.account_count==0 and '暂无订阅账号' or '未收到订阅额度','body',c.muted,'center')
   return
  end
  line(34,150,652,36,'按窗口取最高已用比例，可能来自不同账号')
  for i,k in ipairs({'5h','7d'}) do
   local y,p=200+(i-1)*160,d['peak_'..k]
   box(34,y,652,140,c.card,18)
   line(56,y+26,300,44,k..'   '..(d['seen_'..k] or '--')..' 个窗口','body',c.text)
   line(412,y+26,246,44,p and p..'%' or '--','title',severity(p),'right')
   if p then box(56,y+98,608,12,c.raised,6) if p>0 then box(56,y+98,608*p//100,12,severity(p),6) end end
  end
  return
 end
 local pos=offset
 if selected then
  items={}
  local w=selected.w
  line(34,147,652,42,selected.name,'body',c.text)
  for i,v in ipairs(w) do
   local p=t.percent(v)
   local msg=not p and '未上报比例' or p==100 and '此窗口额度已用尽' or p>=90 and '接近额度上限' or '额度可用'
   local left=balance(v)
   items[#items+1]={name='窗口  '..i..' / '..#w,w=w,a=i,note=left,peak=p or -1,explain=msg,color=severity(p)}
  end
  pos=selected.pos or 0
 else
  items=only and alerts or accounts
  for i,b in ipairs(filters) do
   b:show(true) active(b,(i==2)==only)
   local count=d.account_count or #accounts
   b:set_text(i==2 and '需关注  '..#alerts or '全部  '..#accounts..(count>#accounts and '/'..count or ''))
  end
 end
 if #items==0 then
  line(34,314,652,42,selected and '暂无额度' or '暂无高占用窗口','body',c.muted,'center') return
 end
 list:show(true)
 endmark:set_pos(0,#items*146-1)
 first=nil fill() list:scroll_to(pos) fill()
end
local function money(p)
 return p and p.usd and '$'..p.usd or '--'
end
local function cost(p)
 return p and tonumber(p.usd) or 0
end
local function summary(d)
 local p=d.total or {}
 local trend=d.trend or {}
 local missing=p.missing or 0
 box(34,134,652,229,c.card,22)
 line(56,150,362,32,'近 24 小时已知费用  USD')
 local amount=money(p)
 local large=p.usd and tonumber(p.usd) and #amount<=9
 line(56,177,370,73,amount,large and 'number' or 'title',c.text)
 line(436,150,228,32,'最近 6 小时',nil,c.muted,'right')
 line(430,188,234,42,money(trend[4]),'body',c.text,'right')
 local max=0
 for _,part in ipairs(trend) do if cost(part)>max then max=cost(part) end end
 for i,txt in ipairs({'24-18h','18-12h','12-6h','6-0h'}) do
  local x=56+(i-1)*154
  local v=cost(trend[i])
  local h=max>0 and (v*62)//max or 0
  if h<3 then h=3 end
  box(x,314-h,145,h,v>0 and (i==4 and c.accent or (c.bg<c.text and 0x6083aa or 0x5279a4)) or c.raised,6)
  line(x,321,145,32,txt,nil,c.muted,'center')
 end
 for i,k in ipairs({'Tokens','请求','失败'}) do
  local x=34+218*(i-1)
  if i>1 then box(x,377,2,55,c.raised,0) end
  line(x,372,216,32,k,nil,c.muted,'center')
  line(x,402,216,42,({p.tokens,p.calls,d.failed})[i] or '--','body',i==3 and (d.failed or 0)>0 and c.warning or c.text,'center')
 end
 jump:show(true)
 local text=#accounts>0 and '订阅额度   '..#accounts..' 个账号' or '查看订阅额度'
 if full>0 then text=full..' 个账号有窗口已用尽' end
 if high>0 then text=(full>0 and full..' 个已用尽，另有 ' or '')..high..' 个账号接近上限' end
 line(56,479,568,42,text,'body',#alerts>0 and c.warning or c.text)
 line(56,524,570,32,p.calls==0 and d.forwarded==0 and '近 24 小时无记录' or '转交 '..(d.forwarded or '--')..' 次，不重复计请求'..(missing>0 and '   缺价 '..missing..' 行' or ''))
 line(610,497,54,42,'>','body',c.muted,'right')
end
local function parts(d)
 local model=page==2
 local parts=d[model and 'models' or 'trend'] or {}
 local names={'24 至 18 小时前','18 至 12 小时前','12 至 6 小时前','最近 6 小时'}
 line(34,136,652,34,#parts==0 and '暂无记录' or model and '近 24 小时已知费用前四组' or '近 24 小时，每段 6 小时')
 for i,p in ipairs(parts) do
  local y=176+(i-1)*101
  box(34,y,652,92,c.card,17)
  line(54,y+7,365,40,model and p.name or names[i],'body',c.text)
  local missing=(p.missing or 0)>0
  line(404,y+7,260,40,money(p),'body',missing and c.warning or c.text,'right')
  line(54,y+49,610,30,(p.calls or '--')..' 次    '..(p.tokens or '--')..' tokens'..(missing and '    缺价 '..p.missing..' 行' or ''))
 end
end
local messages={offline='已离线',timeout='请求超时',denied='无读取权限',unsupported='固件暂不支持',stale='数据过期'}
local function status()
 local text=busy and '正在更新' or err and (messages[err] or '更新失败') or data and data.simulated and '模拟' or '采集'
 put(stamp,220,83,388,34,text..(data and '  '..(data.at or '--') or ''),nil,err and c.warning or c.muted,'right')
end
render=function()
 n=0 items={}
 list:show(false) jump:show(false)
 for _,b in ipairs(filters) do b:show(false) end
 strip:show(not selected)
 for i,b in ipairs(tabs) do b:show(not selected) active(b,page==i) end
 put(title,34,74,200,45,selected and '额度详情' or 'AI 用量','title',c.text)
 status()
 if not data then line(34,308,652,48,err and '点击右上角重试' or '正在读取用量','body',c.muted,'center')
 elseif page==1 then summary(data)
 elseif page==4 then quotas(data)
 else parts(data) end
 if selected then line(148,632,508,45,'返回账号列表','body',c.muted) end
 for i=n+1,#slots do slots[i]:show(false) end
end
local function save()
 if page==4 and #items>0 then
  if selected then selected.pos=list:scroll_y() else offset=list:scroll_y() end
 end
end
local function received(d,why)
 busy=false err=why or (not d and '暂不可用')
 if d and not why then
  save() data=d indexAccounts(d) render()
 elseif data then status() else render() end
end
refresh=function()
 if busy then return end
 busy=true status()
 local ok,why=t.request('data.magpie',received)
 if not ok then received(nil,why) end
end
local function go(i)
 if i<1 or i>4 or page==i or selected then return end
 save() page=i render()
end
back=function()
 if selected then selected=nil render() else t.exit() end
end
screen:on('left',function() go(page+1) end)
screen:on('right',function() if selected then back() else go(page-1) end end)
local div=lv.label(screen,{x=34,y=588,w=652,h=2,text=''})
div:set_style({bg_color=c.raised,bg_opa=255})
strip=lv.label(screen,{x=136,y=612,w=550,h=84,text=''})
strip:set_style({bg_color=c.card,bg_opa=255,radius=20})
local key=button(screen,34,612,84,84,'@back',back)
key:set_style({bg_color=c.raised,radius=14})
for i,name in ipairs({'总览','模型','趋势','额度'}) do
 tabs[i]=button(screen,142+(i-1)*135,618,132,72,name,function() go(i) end)
end
render()
screen:load()
refresh()
t.every(60000,refresh)
