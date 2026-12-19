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
local accounts,alerts={},{}
local selected,only,offset=nil,false,0
local items={}
local byCalls,modelY=false,0
local filters={}
for i=1,2 do
 filters[i]=button(screen,34+332*(i-1),134,320,62,'',function()
  if page==2 then byCalls=i==2 modelY=0 items={} else only=i==2 offset=0 end
  render()
 end)
end
for i=1,30 do slots[i]=label(screen) end
local hitRing=lv.arc(screen,{x=467,y=401,w=164,h=164,value=0})
hitRing:set_style({bg_color=c.raised,text_color=c.accent})
local list=lv.container(screen,{x=34,y=206,w=658,h=372,scroll='vertical'})
local endmark=label(list)
local rows,first={}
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
 accounts={} alerts={}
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
  end
 end
 if anchor then
  for i,item in ipairs(only and alerts or accounts) do
   if item.name==anchor.name then offset=(i-1)*146+offset%146 break end
  end
 end
 selected=found
end
local modelStep=124
local function modelRow(r,a,y)
 for j=1,4 do r[j]:show(false) end
 if not a then return end
 r.bg:set_pos(0,y) r.bg:set_size(648,116)
 put(r.name,20,y+4,608,56,a.name,'body',c.text)
 r.name:set_style({ellipsis=false})
 if r.name:text_width()>606 then r.name:set_style({font='small'}) end
 local sub=a.calls..' 次请求    '..(a.tokens or '--')..' Tokens'
 if a.partial then sub=sub..'    缺价' end
 put(r[1],20,y+60,394,30,sub)
 put(r.info,405,y+48,223,44,a.usd and '$'..a.usd or '--','body',c.text,'right')
 r[3]:set_pos(20,y+96) r[3]:set_size(608,8)
 r[3]:set_style({bg_color=c.raised,text_color=c.accent,radius=4})
 local max=items[1].metric
 r[3]:set_value(max>0 and (100*a.metric)//max or 0) r[3]:show(true)
end
local function fill()
 if page==1 or #items==0 then return end
 local step=page==2 and modelStep or 146
 local k=list:scroll_y()//step+1
 if k<1 then k=1 end
 if first==k then return end
 first=k
 for i,r in ipairs(rows) do
  local a=items[k+i-1]
  r.item=a
  r.bg:show(a~=nil) r.name:show(a~=nil) r.info:show(a~=nil)
  local y=(k+i-2)*step
  if page==2 then
   modelRow(r,a,y)
  else
   r.bg:set_size(648,136) r[3]:set_size(342,11)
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
end
for i=1,4 do
 local r={}
 r.bg=button(list,0,0,648,136,'',function()
  if page==2 or selected or not r.item then return end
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
local function summary(d)
 local p,u=d.total or {},d.usage or {}
 local points=d.trend or {}
 box(34,134,652,225,c.card,22)
 line(56,148,362,32,'近 24 小时已知费用  USD')
 local amount=p.usd and '$'..p.usd or '--'
 line(56,174,368,73,amount,tonumber(p.usd) and #amount<=9 and 'number' or 'title',c.text)
 line(420,154,244,42,(p.calls or '--')..' 次请求','body',c.text,'right')
 line(398,201,266,32,'失败 '..(d.failed or '--')..'    缺价 '..(p.missing or '--')..' 行',nil,c.muted,'right')
 local max,v=0,{}
 for i,q in ipairs(points) do
  v[i]=d.names and q or q.usd
  if (tonumber(v[i]) or 0)>max then max=tonumber(v[i]) end
 end
 for i,txt in ipairs({'24-18h','18-12h','12-6h','6-0h'}) do
  local x=56+(i-1)*154
  local num=tonumber(v[i]) or 0
  local h=max>0 and (num*43)//max or 0
  if h<3 then h=3 end
  local color=i==4 and c.accent or (c.bg<c.text and 0x6083aa or 0x5279a4)
  box(x,290-h,145,h,num>0 and color or c.raised,5)
  line(x,295,145,27,v[i] and v[i]~='--' and '$'..v[i] or '--',nil,c.text,'center')
  line(x,321,145,27,txt,nil,c.muted,'center')
 end
 box(34,374,652,197,c.card,22)
 line(56,379,350,73,p.tokens or '--','number',c.text)
 local total=slots[n]
 total:set_style({ellipsis=false})
 line(66+total:text_width(),410,86,32,'Tokens',nil,c.muted)
 local count=u.write and u.write~='0' and 4 or 3
 local top,step=455,34
 if count==4 then top,step=447,28 end
 local values={u.input,u.output,u.read,u.write}
 for i=1,count do
  local y=top+(i-1)*step
  line(60,y,124,28,({'输入','输出','缓存读取','缓存写入'})[i])
  line(190,y,164,28,values[i] or '--',nil,c.text,'right')
 end
 local hit=u.hit and tenths(u.hit) or -1
 hitRing:set_value(hit>=0 and (hit+5)//10 or 0)
 hitRing:show(true)
 line(480,445,138,44,u.hit or '--','title',c.text,'center')
 line(466,489,166,32,'缓存命中率',nil,c.muted,'center')
end
local function models(d)
 for i,b in ipairs(filters) do
  b:show(true) active(b,(i==2)==byCalls)
  b:set_text(i==1 and '按费用' or '按请求数')
 end
 local anchor=items[modelY//modelStep+1]
 items={}
 for i,name in ipairs(d.names or d.models or {}) do
  local a
  if d.names then
   a={name=name,calls=d.calls[i] or 0,tokens=d.tokens[i],usd=d.costs[i],partial=((d.partial>>(i-1))&1)==1}
   if a.usd=='--' then a.usd=nil end
  else a=name a.partial=(a.missing or 0)>0 end
  a.metric=byCalls and a.calls or tonumber(a.usd) or 0
  local j=#items+1
  while byCalls and j>1 and items[j-1].metric<a.metric do items[j]=items[j-1] j=j-1 end
  items[j]=a
 end
 local total=d.model_count or #items
 local count=total>#items and #items..'/'..total or #items
 put(title,34,74,350,45,'模型  '..count,'title',c.text)
 if #items==0 then line(34,314,652,42,'暂无记录','body',c.muted,'center') return end
 if anchor then
  for i,a in ipairs(items) do if anchor.name==a.name then modelY=(i-1)*modelStep+modelY%modelStep end end
 end
 list:show(true) endmark:set_pos(0,#items*modelStep-1)
 first=nil fill() list:scroll_to(modelY) fill()
end
local messages={offline='已离线',timeout='请求超时',denied='无读取权限',unsupported='固件暂不支持',stale='数据过期'}
local function status()
 local text=busy and '正在更新' or err and (messages[err] or '更新失败') or data and data.simulated and '模拟' or '采集'
 put(stamp,220,83,388,34,text..(data and '  '..(data.at or '--') or ''),nil,err and c.warning or c.muted,'right')
end
render=function()
 n=0
 hitRing:show(false)
 if page~=2 then items={} end
 list:show(false)
 for _,b in ipairs(filters) do b:show(false) end
 strip:show(not selected)
 for i,b in ipairs(tabs) do b:show(not selected) active(b,page==i) end
 put(title,34,74,200,45,selected and '额度详情' or 'AI 用量','title',c.text)
 status()
 if not data then line(34,308,652,48,err and '点击右上角重试' or '正在读取用量','body',c.muted,'center')
 elseif page==1 then summary(data)
 elseif page==3 then quotas(data)
 else models(data) end
 if selected then line(148,632,508,45,'返回账号列表','body',c.muted) end
 for i=n+1,#slots do slots[i]:show(false) end
end
local function save()
 if page==2 and #items>0 then modelY=list:scroll_y()
 elseif page==3 and #items>0 then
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
 if i<1 or i>3 or page==i or selected then return end
 save() items={} page=i render()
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
for i,name in ipairs({'总览','模型','额度'}) do
 tabs[i]=button(screen,142+(i-1)*180,618,176,72,name,function() go(i) end)
end
render()
screen:load()
refresh()
t.every(60000,refresh)
