local lv,t=require('lvgl'),require('terminal')
lv.init()
local s,c=lv.create_screen(),t.theme()
s:set_style({bg_color=c.bg,bg_opa=255})
local function label(x,y,w,h,color)
 local l=lv.label(s,{x=x,y=y,w=w,h=h,text=''})
 l:set_style({text_color=color}) return l
end
local title,state,body=label(34,86,126,46,c.text),label(165,86,294,46,c.muted),label(34,165,652,390,c.text)
title:set_style({font='title'})
state:set_style({font='small'}) state:set_pos(165,94)
local field=lv.textarea(s,{x=760,y=284,w=462,h=100,text=''})
field:set_style({bg_color=c.raised,bg_opa=255,text_color=c.text,radius=14})
local chat=lv.container(s,{x=760,y=150,w=664,h=434,scroll='vertical'})
local lines,bubbles,offsets={},{},{}
for i=1,8 do
 local p=lv.label(chat,{x=760,y=0,w=552,h=1,text=''})
 p:set_style({bg_color=c.raised,radius=16,text_color=c.muted,icon=true}) bubbles[i]=p
 lines[i]=lv.label(chat,{x=0,y=0,w=640,h=1,text=''})
end
local drafts,wake,ref={},false
local preview=lv.label(chat,{x=760,y=0,w=630,h=1,text=''})
preview:set_style({text_color=c.accent})
local pos,origin,d=-1
local lastY=0
local function flow(height)
 local first=d.first
 local y=chat:scroll_y()
 local follow=not origin or pos==-1 and chat:scroll_remaining()<=12
 local anchor=origin and first>origin and first or origin
 local relative=anchor and offsets[anchor] and y-offsets[anchor]
 local h=0
 local inset=d.total>=6 and 86 or 0
 chat:set_pos(34,150) chat:set_size(664,height)
 offsets={}
 for i=1,8 do
  local text=d.blocks[i]
  local role=d.roles and d.roles[i]
  local me,tool=role=='user',role=='tool'
  local l,p=lines[i],bubbles[i]
  if not text then
   l:set_pos(760,0) l:set_size(1,1) p:set_pos(760,0) p:set_size(1,1)
  else
   offsets[first+i-1]=h
   local subtle=tool or role=='notice' or role=='plan'
   l:set_style({font=subtle and 'small' or 'body',text_color=role=='error' and c.danger or subtle and c.muted or c.text})
   l:set_text(text)
   local w=me and l:text_width()+4 or tool and 584-inset or 642-inset
   if me and w>510 then w=510 end
   l:set_size(w,'auto') l:set_pos(me and 630-inset-w or tool and 52 or 2,h+(me and 13 or tool and 8 or 0))
   local n=l:height()+(me and 26 or tool and 16 or 0)
   p:set_text(tool and '@tool' or '') p:set_style({bg_opa=me and 255 or 0})
   p:set_pos(me and 610-inset-w or tool and 2 or 760,h)
   p:set_size(me and w+40 or 48,me and n or 44)
   h=h+(n<54 and 54 or n)+24
  end
 end
 local draft=drafts[ref]
 if height==434 and draft and #draft>0 and first+#d.blocks>=d.total then
  preview:set_text('草稿  '..draft) preview:set_pos(2,h) preview:set_size(630,'auto')
 else preview:set_pos(760,0) preview:set_size(1,1) end
 if follow then chat:scroll_to_bottom()
 elseif relative and offsets[anchor] then chat:scroll_to(offsets[anchor]+relative) end
 origin=first lastY=chat:scroll_y()
end
local buttons,actions={},{}
local busy,polling,queued=false
for i=1,8 do
 local b=lv.button(s,{x=760,y=0,w=90,h=72,text=''})
 b:set_style({radius=14}) buttons[i]=b
 b:on('clicked',function()
  if polling then queued=queued or actions[i]
  elseif not busy and actions[i] then actions[i]() end
 end)
end
local function key(i,x,y,w,h,txt,fn,color)
 local b=buttons[i]
 b:set_size(w,h) b:set_pos(x,y) b:set_text(txt)
 b:set_style({bg_color=color or c.raised,text_color=color and c.ink or c.text})
 actions[i]=fn
end
local function foot(i,x,w,...) key(i,x,612,w,84,...) end
local function top(i,x,w,...) key(i,x,72,w,68,...) end
local knob=label(760,0,36,36,c.text)
local page,confirm=0
local settings,options,agentText=false
local reconnect=0
local composing=false
local batch,part,sendop
local function nextpart()
 return 'part '..ref..' '..sendop..' '..(part-1)..' '..(part==#batch and 1 or 0)..' '..batch[part]
end
local problem,retry,uncertain,reopen
local names={fresh='新回复',idle='在线',running='生成中',waiting='等待授权',end_turn='@check',cancelled='已取消',interrupted='已中断',cancelling='取消中'}
local render,fetch
local voice,result,notice='idle'
local hints={idle='输入消息',armed='你好小智',recording='录音中 · 最长 15 秒',captured='等待确认',waiting='等待云端',playing='正在朗读',result='转写待追加'}
local function audio(action)
 local v,text=t.voice(action,ref)
 if not hints[v] then
  if action=='arm' then wake=false end
  notice='语音不可用' voice='idle' result=nil t.voice('cancel')
 else
  if action~='arm' then notice=nil end
  voice=v result=text
  if text and not composing then
   local merged=(drafts[ref] or '')..text
   if t.fits(merged) then
    drafts[ref]=merged t.voice('cancel') voice='idle' result=nil notice='草稿待发送'
    origin=nil pos=-1
   else notice='草稿过长，请编辑' end
  elseif text and composing and field:get_text()=='' then
   field:focus(false) field:set_text(text) field:focus(true)
   t.voice('cancel') voice='idle' result=nil notice='转写完成'
  end
 end
end
local function list(n) audio('cancel') reopen=nil page=n origin=nil ref=nil pos=-1 confirm=nil d=nil fetch() end
local function read(n) pos=n confirm=nil fetch() end
local function resetdraft()
 audio('cancel') field:focus(false) field:set_pos(760,284) field:set_text('')
 composing=false uncertain=false
end
local function fold()
 if voice~='idle' then state:set_text('请先处理语音') return end
 drafts[ref]=field:get_text() resetdraft() render()
end
local function compose()
 if voice=='playing' or voice=='armed' then audio('cancel') end
 field:set_text(drafts[ref] or '') composing=true render() field:focus(true)
end
local tick=0
local function act(cmd)
 tick=0
 audio(cmd)
 render()
 if composing and (voice=='waiting' or voice=='idle') then field:focus(true) end
end
local function send()
 local text=composing and field:get_text() or drafts[ref]
 if not t.fits(text) then state:set_text('请输入消息') return end
 audio('cancel') drafts[ref]=text batch=t.chunks(text,86) part=1 sendop=d.op
 field:focus(false) field:set_pos(760,284) t.ring('working') fetch(nextpart())
end
local function editor()
 flow(124) field:set_pos(130,284)
 key(1,34,292,82,84,'@down',fold)
 if voice=='idle' then
  top(3,430,112,'@trash',function() field:focus(false) field:set_text('') field:focus(true) end)
  top(4,554,132,'@mic',function() field:focus(false) act('record') end)
  key(2,606,292,80,84,'@send',send,c.accent)
 else
  top(3,526,160,'@cancel',function() act('cancel') end)
  if result then
   key(4,606,292,80,84,'@plus',function()
    local text=field:get_text()..result
    if not t.fits(text) then state:set_text('请缩短草稿') return end
    field:focus(false) field:set_text(text) act('cancel') field:focus(true)
   end,c.accent)
  end
 end
end
local function overview()
 title:set_text('会话')
 local counts=''
 for i,k in ipairs({'waiting','unread','running'}) do
  if (d[k] or 0)>0 then counts=counts..({'待授权 ','未读 ','进行中 '})[i]..d[k]..'    ' end
 end
 state:set_size(516,46) state:set_text(counts)
 if (d.waiting or 0)>0 then t.ring('waiting') end
 if #d.rows==0 then body:set_text('暂无会话，点下方加号新建。') end
 for i,r in ipairs(d.rows) do
  local y=150+(i-1)*108
  key(i,34,y,640,94,(r.title or '新会话')..' '..(names[r.state] or r.state),function() ref=r.ref d=nil read(-1) end)
  local v=r.state
  if r.unread and v=='end_turn' then v='fresh' end
 end
 foot(5,34,84,'@back',t.exit)
 if page>0 then foot(6,132,96,'@prev',function() list(page-1) end) end
 if d.more then foot(8,242,96,'@next',function() list(page+1) end) end
 foot(7,352,334,'@plus',function() fetch('create '..d.op) end,c.accent)
end
local function latest()
 local show=chat:scroll_remaining()>36 or origin+#d.blocks<d.total
 if show and not actions[8] then
  key(8,608,506,64,64,'@latest',function()
   origin=nil read(-1)
  end,c.accent)
  buttons[8]:set_style({radius=32})
 elseif not show and actions[8] then buttons[8]:set_pos(760,0) actions[8]=nil end
end
local function settings_view()
 title:set_text('设置') state:set_text(d and d.profile or '')
 body:set_pos(34,150) body:set_text('Agent '..(agentText or '读取中')..'\n当前会话配置')
 foot(5,34,84,'@back',function() settings=false; render() end)
 local y=310
 for i,o in ipairs(options or {}) do
  if i>4 then break end
  local v=o.currentValue or ''
  key(i,34+(i-1)%2*326,y+math.floor((i-1)/2)*88,300,70,(o.name or o.id)..' '..v,function()
   local n=o.options and o.options[1] and o.options[1].value
   if n then fetch((o.id=='mode' and 'mode ' or 'config ')..ref..(o.id=='mode' and ' ' or ' '..o.id..' ')..n) end
  end)
 end
end
local function detail()
 state:set_size(294,46)
 local running=d.state=='running' or d.state=='cancelling'
 if d.token or running then
  if voice~='idle' then audio('cancel') end
 elseif wake and not composing and voice=='idle' then audio('arm') end
 local active=voice~='idle' and voice~='armed'
 local recording=voice=='recording' or voice=='captured'
 t.ring(d.token and 'waiting' or recording and 'recording' or (running or voice=='waiting' or voice=='playing') and 'working' or notice=='语音不可用' and 'error' or 'idle')
 if notice or active or composing or voice=='armed' then state:set_text(notice or (voice=='armed' and '说「你好小智」' or hints[voice])) else state:set_text(names[d.state] or d.state) end
 if composing and not recording then editor() return end
 if recording then
  field:set_pos(760,284) flow(342)
  body:set_pos(34,518) body:set_text('仅本机暂存，确认后上传转写')
  foot(3,34,84,'@cancel',function() act('cancel') end)
  foot(4,132,554,'@upload',function() act('finish') end,c.accent)
  return
 end
 local function back() list(page) end
 foot(5,34,84,'@back',back)
 top(4,520,126,'设置',function() settings=true; fetch('agents') end)
 if d.token then
  body:set_text('工具申请    '..d.title..'\n\n仅限本次操作。详情不明确时请拒绝。')
  foot(6,132,220,'拒绝',function() fetch('cancel_permission '..ref..' '..d.token) end)
  if d.allow then foot(7,366,320,confirm==d.token and '确认允许' or '允许一次',function()
   if confirm==d.token then fetch('allow_once '..ref..' '..d.token) else confirm=d.token render() end
  end,c.warning) end
  return
 end
 flow(434)
 latest()
 if active then
  top(3,602,84,voice=='playing' and '@stop' or '@cancel',function() act('cancel') end,c.warning)
  if result then foot(7,602,84,'@keyboard',compose) end
  return
 end
 if running then
  if d.state=='running' then foot(2,132,554,'@stop',function() fetch('cancel '..ref) end,c.warning) end
  return
 end
 if d.state=='end_turn' then top(3,602,84,'@speaker',function() audio('cancel') act('speak') end) end
 top(6,440,146,wake and '@wake' or '@wakeoff',function()
  wake=not wake act('cancel')
 end,wake and c.green)
 buttons[6]:set_style({radius=34})
 knob:set_style({radius=18,bg_opa=255,bg_color=wake and c.ink or c.muted})
 knob:set_pos(wake and 538 or 452,88)
 local draft=drafts[ref]
 local ready=draft and #draft>0
 foot(7,602,84,'@keyboard',compose)
 foot(2,132,ready and 356 or 456,'@mic',function() act('record') end,c.accent)
 if ready then foot(1,502,84,'@send',send,c.green) end
end
render=function()
 knob:set_pos(760,0) buttons[6]:set_style({radius=14})
 state:set_style({icon=false,font='small',text_color=c.muted}) state:set_pos(165,94)
 buttons[8]:set_style({radius=14})
 for i=1,8 do buttons[i]:set_pos(760,0) actions[i]=nil end
 if problem or not d or not ref or d.token then chat:set_pos(760,154) t.ring(problem and 'error' or 'idle') end
 title:set_text('Codex') body:set_pos(34,165) body:set_text('')
 if problem then
  state:set_text('连接异常')
  body:set_text(uncertain and '提交未确认。重试会沿用原编号，也可以返回会话核对。' or '请检查 NAS 连接。'..'\n'..problem)
  foot(5,34,84,'@back',function() batch=nil resetdraft() list(page) end)
  if batch then
   foot(6,132,198,'@edit',function() batch=nil resetdraft() reopen=true origin=nil read(-1) end)
  end
  foot(7,344,184,'@retry',function() fetch(retry) end,c.accent) foot(8,542,144,'@cancel',t.exit)
 elseif not d then state:set_text('正在读取')
 elseif settings then settings_view() elseif ref then detail() else overview() end
end
fetch=function(cmd)
 if busy then return end
 local query=cmd or (ref and 'window '..ref..' '..pos..' 8' or 'list '..page)
 if not cmd and ref and d and d.revision and not d.token and not problem and not composing
  and origin and pos==-1 and d.first+#d.blocks==d.total and chat:scroll_remaining()<=12 then
  query=query..' '..d.revision
 end
 local recovering=problem
 busy=true polling=not cmd and d and not problem and not d.token problem=nil
 if not d then render() end
 if cmd then state:set_text('正在提交') end
 local function done(v,e)
  busy=false polling=false
  if queued then
   local action=queued queued=nil
   if not (v and v.token) then action() return end
  end
  if not cmd and voice=='recording' then return end
  if not v then
   if voice=='armed' then audio('cancel') end
   if batch then part=1 cmd=nextpart() end
   if cmd and d and d.token then cmd=nil end
   retry=cmd uncertain=cmd~=nil confirm=nil reconnect=0 problem=e or '暂不可用' render() return
  end
  if cmd=='agents' and settings then
   local a={}
   for _,x in ipairs(v.agents or {}) do a[#a+1]=x.id end
   agentText=table.concat(a,' / ')
   fetch('options '..ref) return
  end
  if cmd and cmd:sub(1,8)=='options ' and settings then options=v.configOptions or {}; render(); return end
  if settings and cmd~='agents' then fetch('options '..ref) return end
  if v.part then part=part+1 fetch(nextpart()) return end
  if batch and cmd then drafts[ref]=nil batch=nil end
  if v.ref and not v.blocks then ref=v.ref pos=-1 origin=nil confirm=nil d=nil fetch() return end
  if not recovering and not cmd and ref and origin and chat:scrolling() then return end
  if not recovering and not cmd and ref and origin and pos==-1 and chat:scroll_remaining()>36 and not v.token then pos=origin return end
  if v.ref then ref=v.ref end
  if cmd then resetdraft() pos=-1 origin=nil end
  if v.token~=confirm then confirm=nil end
  if not recovering and not cmd and ref and d and not retry and origin==v.first and d.total==v.total and d.state==v.state
    and not v.token and not d.token and d.last==pos and not notice then
   local same=true
   for i=1,8 do if d.blocks[i]~=v.blocks[i] or (d.roles and d.roles[i])~=(v.roles and v.roles[i]) then same=false end end
   if same then d.op=v.op d.revision=v.revision return end
  end
  v.last=pos
  local edit=reopen and not v.token and v.state~='running' and v.state~='cancelling'
  d=v problem=nil retry=nil reopen=nil
  if edit and ref then compose() else render() end
 end
 local ok,err=t.request('agent.inbox',query,done)
 if not ok then done(nil,err) end
end
s:load()
fetch()
t.every(150,function()
 tick=(tick+1)%7
 if voice=='idle' and tick==0 and wake and ref and d and not busy and not composing and not problem and not d.token and d.state~='running' and d.state~='cancelling' then
  audio('arm') if voice=='armed' then render() end
 end
 if voice~='idle' and (voice=='armed' or tick==0) then
  local prior=voice audio('poll')
  if prior~=voice then
   if voice=='recording' then queued=nil end
   if notice=='草稿待发送' and not busy then fetch() else render() end
  end
 end
 if problem and not busy and not uncertain and tick==0 then
  reconnect=reconnect+1
  if reconnect>=5 then fetch() end
 end
 if busy or problem or voice~='idle' and voice~='armed' then return end
 if composing then if not t.keyboard_visible() then fold() end return end
 if ref and d and origin and not d.token then
  latest()
  if chat:scrolling() then return end
  local y,rem=chat:scroll_y(),chat:scroll_remaining()
  local dir=y-lastY
  lastY=y
  if dir<0 and y<70 and origin>0 then
   pos=origin-1
  elseif dir>0 and rem<70 and origin+#d.blocks<d.total then
   pos=origin+1
  elseif tick==0 then
   pos=rem<=12 and origin+#d.blocks>=d.total and -1 or origin
  else return end
 elseif tick~=0 then return end
 fetch()
end)
