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
for i=1,4 do
 local p=lv.label(chat,{x=760,y=0,w=552,h=1,text=''})
 p:set_style({bg_color=c.raised,bg_opa=255,radius=15}) bubbles[i]=p
 lines[i]=lv.label(chat,{x=0,y=0,w=640,h=1,text=''})
end
local pos,origin,d=-1
local function flow(height)
 local first=d.first
 local y=chat:scroll_y()
 local follow=pos==-1 and (not origin or chat:scroll_remaining()<=12)
 local anchor=origin and first>origin and first or origin
 local relative=anchor and offsets[anchor] and y-offsets[anchor]
 local h=0
 chat:set_pos(34,150) chat:set_size(664,height)
 offsets={}
 for i=1,4 do
  local text=d.blocks[i] or ''
  local role=d.roles and d.roles[i]
  local me=role=='user'
  local l,p=lines[i],bubbles[i]
  offsets[first+i-1]=h
  l:set_text(text) l:set_size(me and 512 or 640,'auto')
  l:set_style({text_color=role=='error' and c.danger or (role=='notice' or role=='tool') and c.muted or c.text})
  l:set_pos(me and 120 or 0,h+(me and 12 or 0))
  if me then p:set_pos(100,h) else p:set_pos(760,0) p:set_size(1,1) end
  if text=='' then l:set_pos(760,0) end
  if text~='' then
   local n=l:height()+(me and 24 or 0)
   if me then p:set_size(552,n) end
   h=h+n+22
  end
 end
 if follow then chat:scroll_to_bottom()
 elseif first~=origin and relative and offsets[anchor] then chat:scroll_to(offsets[anchor]+relative) end
 origin=first
end
local buttons,actions={},{}
local busy=false
for i=1,8 do
 local b=lv.button(s,{x=760,y=0,w=90,h=72,text=''})
 b:set_style({radius=14}) buttons[i]=b
 b:on('clicked',function() if not busy and actions[i] then actions[i]() end end)
end
local function key(i,x,y,w,h,txt,fn,color)
 local b=buttons[i]
 b:set_size(w,h) b:set_pos(x,y) b:set_text(txt)
 b:set_style({bg_color=color or c.raised,text_color=color and c.ink or c.text})
 actions[i]=fn
end
local function foot(i,x,w,...) key(i,x,612,w,84,...) end
local function top(i,x,w,...) key(i,x,72,w,68,...) end
local page,ref,confirm=0
local composing=false
local drafts={}
local batch,part,sendop
local function nextpart()
 return 'part '..ref..' '..sendop..' '..(part-1)..' '..(part==#batch and 1 or 0)..' '..batch[part]
end
local problem,retry,uncertain,reopen
local names={idle='在线',running='生成中',waiting='等待授权',end_turn='已完成',cancelled='已取消',interrupted='已中断',cancelling='取消中'}
local render,fetch
local voice,result,notice='idle'
local hints={idle='输入消息',armed='等待唤醒',recording='录音中 · 最长 15 秒',captured='等待确认',waiting='等待云端',playing='正在朗读',result='转写待追加'}
local function audio(action)
 local v,text=t.voice(action,ref)
 if not hints[v] then
  notice='语音不可用' voice='idle' result=nil t.voice('cancel')
 else
  notice=nil voice=v result=text
  if text and composing and field:get_text()=='' then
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
 if voice=='playing' then audio('cancel') end
 field:set_text(drafts[ref] or '') composing=true render() field:focus(true)
end
local function act(cmd)
 audio(cmd)
 if cmd=='finish' and voice=='waiting' and not composing then compose() return end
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
  top(3,430,112,'清空',function() field:focus(false) field:set_text('') field:focus(true) end)
  top(4,554,132,'@mic',function() field:focus(false) act('record') end)
  key(2,606,292,80,84,'@send',send,c.accent)
 else
  top(3,526,160,'取消语音',function() act('cancel') end)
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
 title:set_text('会话') state:set_text('第 '..(page+1)..' 页')
 if #d.rows==0 then body:set_text('暂无会话，点下方新建。') end
 for i,r in ipairs(d.rows) do
  key(i,34,150+(i-1)*108,652,94,r.title..'    /    '..(names[r.state] or r.state),function() ref=r.ref d=nil read(-1) end)
 end
 foot(5,34,84,'@back',t.exit)
 if page>0 then foot(6,132,140,'上一页',function() list(page-1) end) end
 if d.more then foot(8,286,140,'下一页',function() list(page+1) end) end
 foot(7,440,246,'新建会话',function() fetch('create '..d.op) end,c.accent)
end
local function detail()
 local active=voice~='idle'
 local recording=voice=='recording' or voice=='captured' or voice=='armed'
 local running=d.state=='running' or d.state=='cancelling'
 t.ring(d.token and 'waiting' or recording and 'recording' or (running or voice=='waiting' or voice=='playing') and 'working' or notice=='语音不可用' and 'error' or 'idle')
 state:set_text(notice or (active or composing) and hints[voice] or names[d.state] or d.state)
 if composing and not recording then editor() return end
 if recording then
  field:set_pos(760,284) flow(342)
  body:set_pos(34,518) body:set_text(voice=='armed' and '说「你好小智」开始录音' or '仅本机暂存，确认后上传')
  foot(3,34,190,'取消',function() act('cancel') end)
  if voice~='armed' then foot(4,238,448,'上传并转写',function() act('finish') end,c.accent) end
  return
 end
 local function back() list(page) end
 foot(5,34,84,'@back',back)
 if d.token then
  body:set_text('工具申请    '..d.title..'\n\n仅限本次操作。详情不明确时请拒绝。')
  foot(6,132,220,'拒绝',function() fetch('cancel_permission '..ref..' '..d.token) end)
  if d.allow then foot(7,366,320,confirm==d.token and '确认允许' or '允许一次',function()
   if confirm==d.token then fetch('allow_once '..ref..' '..d.token) else confirm=d.token render() end
  end,c.warning) end
  return
 end
 flow(434)
 top(4,604,82,'@list',back)
 if voice=='playing' or voice=='waiting' then
  top(3,505,84,'@stop',function() act('cancel') end,c.warning)
 elseif d.state=='end_turn' then top(3,505,84,'@play',function() act('speak') end) end
 if pos~=-1 then
  top(6,354,134,'最新',function() origin=nil read(-1) end)
 elseif not running and not active then top(6,354,134,'唤醒',function() act('arm') end) end
 if not active and chat:content_height()<=575 and (origin>0 or origin+#d.blocks<d.total) then
  state:set_text('')
  if origin>0 then top(8,148,92,'更早',function() read(origin>2 and origin-2 or 0) end) end
  if origin+#d.blocks<d.total then top(1,248,92,'更晚',function() read(origin+2) end) end
 end
 if running then
  if d.state=='running' then foot(2,132,554,'停止生成',function() fetch('cancel '..ref) end,c.warning) end
 else
  local draft=drafts[ref]
  foot(7,132,456,draft and #draft>0 and '继续编辑草稿' or '输入消息…',compose)
  if draft and #draft>0 then foot(2,602,84,'@send',send,c.accent)
  elseif not active then foot(2,602,84,'@mic',function() act('record') end,c.accent) end
 end
end
render=function()
 for i=1,8 do buttons[i]:set_pos(760,0) actions[i]=nil end
 if problem or not d or not ref or d.token then chat:set_pos(760,154) t.ring(problem and 'error' or 'idle') end
 title:set_text('Codex') body:set_pos(34,165) body:set_text('')
 if problem then
  state:set_text('连接异常')
  body:set_text(uncertain and '提交未确认。重试会沿用原编号，也可以返回会话核对。' or '请检查 NAS 连接。'..'\n'..problem)
  foot(5,34,84,'@back',function() batch=nil resetdraft() list(page) end)
  if batch then
   foot(6,132,198,'编辑草稿',function() batch=nil resetdraft() reopen=true origin=nil read(-1) end)
  end
  foot(7,344,184,'重试',function() fetch(retry) end,c.accent) foot(8,542,144,'退出',t.exit)
 elseif not d then state:set_text('正在读取')
 elseif ref then detail() else overview() end
end
fetch=function(cmd)
 if busy then return end
 local query=cmd or (ref and 'window '..ref..' '..pos or 'list '..page)
 busy=true problem=nil
 if not d then render() end
 if cmd then state:set_text('正在提交') end
 local function done(v,e)
  busy=false
  if not v then
   if batch then part=1 cmd=nextpart() end
   retry=cmd uncertain=cmd~=nil confirm=nil problem=e or '暂不可用' render() return
  end
  if v.part then part=part+1 fetch(nextpart()) return end
  if batch and cmd then drafts[ref]=nil batch=nil end
  if v.ref and not v.blocks then ref=v.ref pos=-1 origin=nil confirm=nil d=nil fetch() return end
  if not cmd and ref and origin and chat:scrolling() then return end
  if v.ref then ref=v.ref end
  if cmd then resetdraft() pos=-1 origin=nil end
  if v.token~=confirm then confirm=nil end
  if not cmd and ref and d and not retry and origin==v.first and d.total==v.total and d.state==v.state
    and not v.token and not d.token and d.last==pos and not notice then
   local same=true
   for i=1,4 do if d.blocks[i]~=v.blocks[i] then same=false end end
   if same then d.op=v.op return end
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
t.every(1000,function()
 if voice~='idle' then
  local prior=voice audio('poll')
  if prior~=voice then render() end
 end
 if busy or problem or voice~='idle' then return end
 if composing then if not t.keyboard_visible() then fold() end return end
 if ref and d and origin and not d.token then
  if chat:scrolling() then return end
  local y,rem=chat:scroll_y(),chat:scroll_remaining()
  if y<45 and origin>0 and rem>95 then pos=origin-2 if pos<0 then pos=0 end
  elseif rem<45 and origin+#d.blocks<d.total and y>95 then pos=origin+2
  elseif rem<=12 and origin+#d.blocks>=d.total then pos=-1
  else pos=origin end
 end
 fetch()
end)
