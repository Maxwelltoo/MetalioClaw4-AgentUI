local lv,t=require('lvgl'),require('terminal')
lv.init()
local s=lv.create_screen()
local bg,card,fg,mint,warn,dim=0x0B1724,0x1B3046,0xEFF5FC,0x72DFCC,0xFFBD76,0xA7BED5
s:set_style({bg_color=bg,bg_opa=255})
local function label(y,h,c)
 local l=lv.label(s,{x=32,y=y,w=656,h=h,text=''})
 l:set_style({text_color=c})
 return l
end
local title,state,body=label(61,45,mint),label(111,45,dim),label(166,345,fg)
local field=lv.textarea(s,{x=760,y=118,w=656,h=156,text=''})
field:set_style({bg_color=card,bg_opa=255,text_color=fg,radius=15})
local chat=lv.container(s,{x=760,y=154,w=666,h=425,scroll='vertical'})
local lines,shown,offsets={},{},{}
for i=1,4 do
 local l=lv.label(chat,{x=4,y=0,w=638,h=1,text=''})
 l:set_style({text_color=fg}) l:set_size(638,'auto') lines[i]=l
end
local pos,origin,d=-1,nil,nil
local function flow()
 local first=d.first
 local y=chat:scroll_y()
 local bottom=chat:scroll_remaining()<=12
 local anchor=origin and first>origin and first or origin
 local relative=anchor and offsets[anchor] and y-offsets[anchor]
 local follow=pos==-1 and (not origin or bottom)
 local h=0
 offsets={}
 for i=1,4 do
  local text=d.blocks[i] or ''
  if shown[i]~=text then lines[i]:set_text(text) shown[i]=text end
  offsets[first+i-1]=h
  lines[i]:set_pos(4,h)
  if text~='' then h=h+lines[i]:height()+4 end
 end
 if follow then chat:scroll_to_bottom()
 elseif first~=origin and relative and offsets[anchor] then chat:scroll_to(offsets[anchor]+relative) end
 origin=first
end
local buttons,actions={},{}
local busy=false
for i=1,8 do
 local b=lv.button(s,{x=760,y=0,w=90,h=72,text=''})
 b:set_style({bg_color=card,text_color=fg,radius=15})
 buttons[i]=b
 b:on('clicked',function() if not busy and actions[i] then actions[i]() end end)
end
local function key(i,x,y,w,h,txt,fn,c)
 local b=buttons[i]
 b:set_size(w,h) b:set_pos(x,y) b:set_text(txt)
 b:set_style({bg_color=c or card,text_color=c and bg or fg})
 actions[i]=fn
end
local function foot(i,txt,fn,c)
 key(i,28+((i-1)%4)*168,i<=4 and 508 or 598,158,78,txt,fn,c)
end
local page,ref,confirm=0,nil,nil
local composing=false
local drafts={}
local batch,part,sendop
local function nextpart()
 return 'part '..ref..' '..sendop..' '..(part-1)..' '..(part==#batch and 1 or 0)..' '..batch[part]
end
local problem,retry,uncertain=nil,nil,false
local names={idle='空闲',running='执行中',waiting='等待授权',end_turn='已完成',cancelled='已取消',interrupted='已中断',cancelling='取消中'}
local render,fetch
local voice,result,notice='idle',nil,nil
local hints={idle='写消息    /    Codex',armed='本地唤醒已开启',recording='录音中    /    最长 15 秒',captured='录音结束    /    等待确认',waiting='等待云端    /    可继续输入',playing='正在朗读',result='转写完成    /    手动插入'}
local function audio(action)
 local v,text=t.voice(action,ref)
 if not hints[v] then
  notice='语音暂不可用，请重试' voice='idle' result=nil t.voice('cancel')
 else
  notice=nil voice=v result=text
  if text and composing and field:get_text()=='' then
   field:focus(false) field:set_text(text) t.voice('cancel') voice='idle' result=nil notice='转写完成，请确认后发送'
  end
 end
end
local function list(n) audio('cancel') page=n origin=nil ref=nil pos=-1 confirm=nil d=nil fetch() end
local function read(n) pos=n confirm=nil fetch() end
local function resetdraft()
 audio('cancel')
 field:focus(false) field:set_pos(760,118) field:set_text('')
 composing=false uncertain=false
end
local function compose()
 audio('cancel') field:set_text(drafts[ref] or '') composing=true render() field:focus(true)
end
local function editor()
 title:set_text(notice or hints[voice]) state:set_text('')
 field:set_pos(32,118)
 key(1,32,295,122,78,'返回',function() drafts[ref]=field:get_text() resetdraft() read(-1) end)
 local function act(cmd) audio(cmd) render() end
 if voice=='idle' then
  key(3,165,295,121,78,'清空',function() field:focus(false) field:set_text('') drafts[ref]=nil field:focus(true) end)
  key(4,297,295,122,78,'听写',function() act('record') end)
  key(5,430,295,122,78,'唤醒',function() act('arm') end)
 else
  key(3,165,295,147,78,'取消语音',function() act('cancel') end,warn)
  if voice=='recording' or voice=='captured' then
   key(4,325,295,228,78,'上传并转写',function() act('finish') end,mint)
  elseif voice=='result' then
   key(4,325,295,228,78,'追加到末尾',function()
    local combined=field:get_text()..result
    if not t.fits(combined) then title:set_text('文本过长，请先缩短草稿') return end
    field:focus(false) field:set_text(combined) act('cancel')
   end,mint)
  end
 end
 key(2,564,295,124,78,'发送',function()
  local text=field:get_text()
  if not t.fits(text) then title:set_text('请输入消息') return end
  audio('cancel') drafts[ref]=text batch=t.chunks(text,86) part=1 sendop=d.op
  field:focus(false) field:set_pos(760,118) title:set_text('发送中')
  fetch(nextpart())
 end,mint)
end
local function overview()
 title:set_text('Codex   /   会话')
 state:set_text('第 '..(page+1)..' 页')
 if #d.rows==0 then body:set_text('暂无会话。点击新建，开始对话。') end
 for i,r in ipairs(d.rows) do
  key(i,28,163+(i-1)*94,662,81,r.title..'    /    '..(names[r.state] or r.state),function() ref=r.ref d=nil read(-1) end)
 end
 if page>0 then foot(5,'上一页',function() list(page-1) end) end
 if d.more then foot(6,'下一页',function() list(page+1) end) end
 foot(7,'新建',function() fetch('create '..d.op) end,mint)
 foot(8,'退出',t.exit)
end
local function detail()
 title:set_text('Codex   /   '..ref)
 state:set_text((names[d.state] or d.state)..(pos~=-1 and '    浏览历史' or ''))
 foot(5,'会话',function() list(0) end)
 foot(8,'退出',t.exit)
 if d.state=='end_turn' and not d.token then
  if voice=='waiting' or voice=='playing' then
   key(4,515,61,172,76,'停止',function() audio('cancel') render() end,warn)
   state:set_text(hints[voice])
  else
   key(4,515,61,172,76,'云端朗读',function() audio('speak') render() end)
   if notice then state:set_text(notice) end
  end
 end
 if d.token then
  body:set_text('工具申请    '..d.title..'\n\n仅限本次操作。详情不明确时请拒绝。')
  foot(6,'拒绝',function() fetch('cancel_permission '..ref..' '..d.token) end)
  if d.allow then foot(7,confirm==d.token and '确认允许' or '允许一次',function()
   if confirm==d.token then fetch('allow_once '..ref..' '..d.token) else confirm=d.token render() end
  end,warn) end
  return
 end
 chat:set_pos(28,154) flow()
 if pos~=-1 then foot(6,'回到最新',function() origin=nil read(-1) end)
 else foot(6,'刷新',function() read(-1) end) end
 if d.state=='running' then foot(7,'取消任务',function() fetch('cancel '..ref) end,warn)
 elseif d.state~='cancelling' then foot(7,drafts[ref] and #drafts[ref]>0 and '草稿' or '写消息',compose,mint) end
end
render=function()
 for i=1,8 do buttons[i]:set_pos(760,0) actions[i]=nil end
 if problem or composing or not d or not ref or d.token then chat:set_pos(760,154) end
 body:set_pos(32,163) body:set_size(656,339) body:set_text('')
 if problem then
  title:set_text('Codex   /   连接提示') state:set_text(problem)
  body:set_text(uncertain and '请求结果未确认。重试使用相同编号，也可返回列表核对。' or '请检查 NAS 连接。')
  foot(5,'会话',function() batch=nil resetdraft() list(0) end)
  if batch then foot(6,'编辑',function() batch=nil problem=nil compose() end) end
  foot(7,'重试',function() fetch(retry) end,mint) foot(8,'退出',t.exit)
 elseif composing then editor()
 elseif not d then title:set_text('Codex') state:set_text('正在读取')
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
   retry=cmd uncertain=cmd~=nil confirm=nil problem='暂不可用    '..(e or '') render() return
  end
  if v.part then part=part+1 fetch(nextpart()) return end
  if batch and cmd then drafts[ref]=nil batch=nil end
  if v.ref and not v.blocks then ref=v.ref pos=-1 origin=nil confirm=nil d=nil fetch() return end
  if not cmd and ref and origin and chat:scrolling() then return end
  if v.ref then ref=v.ref end
  if cmd then resetdraft() pos=-1 origin=nil end
  if v.token~=confirm then confirm=nil end
  d=v problem=nil retry=nil render()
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
 if voice~='idle' or composing or problem or busy then return end
 if ref and d and origin and not d.token then
  if chat:scrolling() then return end
  local y,rem=chat:scroll_y(),chat:scroll_remaining()
  if y<45 and origin>0 and rem>50 then pos=origin-2 if pos<0 then pos=0 end
  elseif rem<45 and origin+#d.blocks<d.total then pos=origin+2
  elseif rem<=12 then pos=-1
  else pos=origin end
 end
 fetch()
end)
