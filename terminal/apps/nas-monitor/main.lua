local lv,t=require('lvgl'),require('terminal')
lv.init()
local s,c=lv.create_screen(),t.theme()
s:set_style({bg_color=c.bg,bg_opa=255})
local home,menu,details,tabs={},{},{},{}
local function keep(group,o)
 if group then group[#group+1]=o end
 return o
end
local function visible(group,on)
 for _,o in ipairs(group) do o:show(on) end
end
local function label(g,x,y,w,h,text,font,color,align,parent)
 local o=lv.label(parent or s,{x=x,y=y,w=w,h=h,text=text or ''})
 o:set_style({font=font or 'body',text_color=color or c.text,align=align or 'left'})
 return keep(g,o)
end
local function paint(o,col,r)
 o:set_style({bg_color=col,bg_opa=255,radius=r or 20})
 return o
end
local function panel(g,x,y,w,h)
 return paint(label(g,x,y,w,h),c.card)
end
local function button(g,x,y,w,h,text,parent)
 local o=lv.button(parent or s,{x=x,y=y,w=w,h=h,text=text})
 o:set_style({text_color=c.text,font='body'})
 return keep(g,paint(o,c.card,18))
end
local function icon(g,x,y,w,text,parent)
 local o=label(g,x,y,w,42,text,'body',c.muted,'center',parent)
 o:set_style({icon=true})
 return o
end
local blue=c.bg<c.text and 0x85baff or 0x326bb0
local tint=c.bg<c.text and 0x163938 or 0xd6f0ed
local active=c.bg<c.text and 0x5eddc9 or 0x007065
local function selectTab(o,on)
 o:set_style({bg_color=on and tint or c.card,text_color=on and active or c.muted})
end
local title=label(nil,34,76,252,44,'NAS 状态','title')
local stamp=label(nil,270,84,342,34,'正在读取','small',c.muted,'right')
local refresh=button(nil,624,65,62,62,'@retry')
refresh:set_style({bg_color=c.bg,text_color=c.muted})
paint(panel(nil,34,588,652,2),c.raised,0)
local back=button(nil,34,612,84,84,'@back')
panel(tabs,136,612,550,84)
local overview=button(tabs,142,618,266,72,'概览')
local containers=button(tabs,414,618,266,72,'容器')
local gauges,volumes={},{}
for i=1,2 do
 local x=34+(i-1)*333
 panel(home,x,135,319,189)
 local color=i==1 and active or blue
 paint(label(home,x+22,162,9,24),color,5)
 label(home,x+43,154,152,42,i==1 and 'CPU' or '内存')
 local num=label(home,x+20,200,164,76,'','number')
 local note=label(home,x+21,282,281,32,'','small',c.muted)
 local arc=keep(home,lv.arc(s,{x=x+177,y=174,w=122,h=122,value=0}))
 arc:set_style({bg_color=c.raised,text_color=color})
 gauges[i]={num=num,note=note,arc=arc,color=color}
end
panel(home,34,337,652,112)
for i=1,2 do
 local y=350+(i-1)*44
 label(home,55,y+5,124,34,'数据卷 0'..i,'small')
 local bar=keep(home,lv.bar(s,{x=178,y=y+13,w=394,h=12,value=0}))
 bar:set_style({bg_color=c.raised,text_color=active,radius=6})
 volumes[i]={bar=bar,num=label(home,576,y-2,89,42,'','body',c.text,'right')}
end
local jump=button(home,34,462,652,96,'')
local mark=icon(home,49,491,57,'@list')
local summary=label(home,119,473,494,42)
local info=label(home,119,518,514,34,'','small',c.muted)
icon(home,633,491,44,'@next')
local filters={}
for i=1,4 do
 filters[i]=button(menu,34+(i-1)*165,137,157,56,'')
 filters[i]:set_style({font='small'})
end
local list=keep(menu,lv.container(s,{x=34,y=204,w=652,h=370,scroll='vertical'}))
local spacer=label(nil,0,0,1,1,'',nil,nil,nil,list)
local rows,step={},109
for i=1,5 do
 local r={}
 r.hit=button(r,0,0,644,100,'',list)
 r.dot=paint(label(r,20,0,13,13,'',nil,nil,nil,list),c.green,7)
 r.name=label(r,48,0,416,42,'','title',nil,nil,list)
 r.status=label(r,48,0,533,32,'','small',c.muted,nil,list)
 r.name:set_style({ellipsis=true})
 r.status:set_style({ellipsis=true})
 r.state=label(r,469,0,113,35,'','small',nil,'right',list)
 r.arrow=icon(r,589,0,43,'@next',list)
 rows[i]=r
end
panel(details,34,135,652,421)
local name=label(details,57,156,605,86,'','title')
local state=label(details,57,244,600,44)
-- The list's empty message and the detail memory line never appear together.
local metric=label(nil,57,302,606,50,'','title',active)
local hint=label(details,57,374,600,34,'','small',c.muted)
local status=label(details,57,414,600,126,'','body')
local function memory(a)
 if not a then return '' end
 if a.state=='running' then return '内存占用    '..(a.mem or '未上报') end
 if a.state=='unknown' then return '内存占用    未知' end
 return a.state=='paused' and '内存占用    已暂停采样' or '内存占用    未运行'
end
label(details,148,636,483,44,'返回容器列表')

local states={running='运行中',exited='已退出',dead='已失效',paused='已暂停',created='已创建',unknown='未知'}
local function classify(a)
 local text=a.status or ''
 if a.state=='dead' then return 3,'已失效' end
 if t.contains(text,'(unhealthy)') then return 3,'不健康' end
 if t.contains(text,'Restarting (') then return 3,'重启中' end
 if a.state=='exited' then
  for n=1,9 do
   if t.contains(text,'Exited ('..n) then return 3,'异常退出' end
  end
 end
 if a.state=='running' then return 2,'运行中' end
 return 4,states[a.state] or '未知'
end
local function color(k) return k==3 and c.warning or k==2 and c.green or c.muted end
local data,selected,other,busy
local page,filter,items,counts=1,1,{},{0,0,0,0}
local first,offset=0,0
local function drawRows()
 if page~=2 then return end
 local y=list:scroll_y()
 if y<0 then y=0 end
 offset=y
 local start=y//step+1
 if first==start then return end
 first=start
 for i,r in ipairs(rows) do
  local k=start+i-1
  local a=items[k]
  r.item=a
  visible(r,a~=nil)
  if a then
   local top=(k-1)*step
   r.hit:set_pos(0,top)
   r.dot:set_pos(20,top+44)
   r.dot:set_style({bg_color=color(a.kind)})
   r.name:set_pos(48,top+11)
   r.name:set_text(a.name)
   r.status:set_pos(48,top+58)
   local sub=a.status or '未上报详情'
   if a.state=='running' then
    sub='内存 '..(a.mem or '未上报')..(a.status and '   ·   '..a.status or '')
   end
   r.status:set_text(sub)
   r.state:set_pos(469,top+20)
   r.state:set_text(a.label)
   r.state:set_style({text_color=color(a.kind)})
   r.arrow:set_pos(589,top+30)
  end
 end
end
list:on('scroll',drawRows)
local function rebuild()
 local anchor=items[offset//step+1]
 local all=data and data.containers or {}
 counts={#all,0,0,0}
 items={}
 other=false
 local found
 for _,a in ipairs(all) do
  a.kind,a.label=classify(a)
  counts[a.kind]=counts[a.kind]+1
  if a.kind==4 and a.state~='exited' then other=true end
  if filter==1 or filter==a.kind then
   items[#items+1]=a
   if anchor and a.name==anchor.name then offset=(#items-1)*step+offset%step end
  end
  if selected and a.name==selected.name then found=a end
 end
 if selected then selected=found end
 local labels={'全部','运行中','异常',other and '其他' or '已退出'}
 for i,b in ipairs(filters) do
  b:set_text(labels[i]..' '..counts[i])
  selectTab(b,i==filter)
 end
 first=0
end
local function showHome()
 local d=data or {}
 for i,g in ipairs(gauges) do
  local v=({d.cpu,d.memory})[i]
  g.num:set_style({font='number'})
  g.num:set_text(v and v..'%' or '--')
  if g.num:text_width()>164 then g.num:set_style({font='title'}) end
  g.arc:set_value(v or 0)
  g.arc:set_style({text_color=v and v>=90 and c.warning or g.color})
  local vol=d['vol'..i]
  local r=volumes[i]
  r.num:set_text(vol and vol..'%' or '--')
  r.bar:set_style({text_color=vol and vol>=90 and c.warning or active})
  r.bar:set_value(vol or 0)
 end
 local h=d.hours
 gauges[1].note:set_text(h and ('运行 '..(h//24)..' 天 '..(h%24)..' 时') or '处理器使用率')
 gauges[2].note:set_text(d.jobs and ('系统任务 '..d.jobs..' 项') or '内存使用率')
 local n,run,bad,rest=counts[1],counts[2],counts[3],counts[4]
 local total=d.container_count or n
 mark:set_text(bad>0 and '@tool' or '@list')
 mark:set_style({text_color=bad>0 and c.warning or active})
 local headline=bad>0 and (bad..' 个容器需关注') or ('容器  '..total..' 个')
 local detail=(total>n and ('已载入 '..n..'/'..total) or ('共 '..n..' 个'))..'   运行中 '..run..(other and '   其他 ' or '   已退出 ')..rest
 if n==0 then
  headline=not data and '等待快照' or total>0 and ('容器  '..total..' 个') or d.container_count==0 and '暂无容器' or '容器列表不可用'
  detail='Docker'
 end
 summary:set_text(headline)
 info:set_text(detail)
end
local function render()
 visible(home,page==1)
 visible(menu,page==2)
 visible(details,page==3)
 visible(tabs,page~=3)
 title:set_text(page==3 and '容器详情' or 'NAS 状态')
 selectTab(overview,page==1)
 selectTab(containers,page==2)
 metric:show(page==3 or (page==2 and #items==0))
 if page==1 then showHome()
 elseif page==2 then
  if #items==0 then
   metric:set_pos(57,342)
   metric:set_style({font='body',text_color=c.muted,align='center'})
   metric:set_text(not data and '等待快照' or counts[1]>0 and '此分类暂无容器' or data.container_count==0 and '暂无容器' or '容器列表不可用')
  end
  if first==0 then
   for _,r in ipairs(rows) do visible(r,false) end
   spacer:set_pos(0,#items>0 and #items*step-10 or 0)
   list:scroll_to(offset)
  end
  drawRows()
 else
  name:set_text(selected and selected.name or '当前快照中已无此容器')
  state:set_text(selected and (selected.label..'   /   '..selected.state) or '')
  state:set_style({text_color=selected and color(selected.kind) or c.muted})
  local measured=selected and selected.state=='running' and selected.mem
  metric:set_pos(57,302)
  metric:set_style({font='title',text_color=measured and active or c.muted,align='left'})
  metric:set_text(memory(selected))
  local desc=selected and selected.status or ''
  local note='Docker 原始状态'
  if t.contains(desc,'(unhealthy)') then note='健康检查未通过，可查看服务日志'
  elseif t.contains(desc,'(healthy)') then note='健康检查通过'
  elseif t.contains(desc,'Exited (0)') then note='退出码为 0，进程已正常结束'
  elseif selected and selected.label=='异常退出' then note='非零退出码，可查看最近一次退出日志'
  elseif selected and selected.state=='running' then note='进程正在运行，未提供健康检查结果' end
  hint:set_text(note)
  status:set_text(desc~='' and desc or '未上报详情')
 end
end
local function go(p,f)
 if f and f~=filter then filter,offset,items=f,0,{}; rebuild() end
 if p~=3 then selected=nil end
 if page==2 and p~=2 then first=0 end
 page=p
 render()
end
for i,b in ipairs(filters) do b:on('clicked',function() go(2,i) end) end
for _,r in ipairs(rows) do
 r.hit:on('clicked',function()
  if page==2 and r.item then selected=r.item; go(3) end
 end)
end
local function previous()
 if page==3 then go(2) else t.exit() end
end
local function openList() if page==1 then go(2) end end
back:on('clicked',previous)
overview:on('clicked',function() go(1) end)
containers:on('clicked',openList)
jump:on('clicked',function() go(2,counts[3]>0 and 3 or 1) end)
s:on('left',openList)
s:on('right',function() if page==3 then previous() elseif page==2 then go(1) end end)
local errors={offline='离线',timeout='请求超时',stale='快照已过期',unsupported='需升级固件',busy='服务忙'}
local function receive(d,reason)
 busy=false
 if d and not reason then
  data=d
  rebuild()
  render()
  stamp:set_text(d.simulated and '模拟数据' or d.age_s and ('更新于 '..d.age_s..' 秒前') or '已获取快照')
  stamp:set_style({text_color=c.muted})
 else
  stamp:set_text((errors[reason] or '读取失败')..(data and ' · 上次快照' or ''))
  stamp:set_style({text_color=c.warning})
 end
end
local function request()
 if busy then return end
 busy=true
 stamp:set_text('正在更新')
 local ok,why=t.request('data.nas-monitor',receive)
 if not ok then receive(nil,why) end
end
refresh:on('clicked',request)
rebuild()
render()
s:load()
request()
t.every(60000,request)
