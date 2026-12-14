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
local page,ref,pos,d,confirm=0,nil,-1,nil,nil
local composing=false
local problem,retry,uncertain=nil,nil,false
local names={idle='空闲',running='执行中',waiting='等待授权',end_turn='已完成',cancelled='已取消',interrupted='已中断',cancelling='取消中'}
local render,fetch
local function list(n) page=n ref=nil pos=-1 confirm=nil d=nil fetch() end
local function read(n) pos=n confirm=nil fetch() end
local function resetdraft()
 field:focus(false) field:set_pos(760,118) field:set_text('')
 composing=false uncertain=false
end
local function compose() composing=true render() end
local function editor()
 title:set_text('写消息    /    Codex') state:set_text('')
 field:set_pos(32,118) field:focus(true)
 key(1,32,295,190,78,'放弃',function() resetdraft() read(-1) end)
 key(2,449,295,238,78,'发送',function()
  local text=field:get_text()
  if #text==0 then title:set_text('请输入消息') return end
  if #text>93 then title:set_text('内容过长    '..#text..' / 93 B') return end
  field:focus(false) field:set_pos(760,118) title:set_text('发送中')
  fetch('send '..ref..' '..d.op..' '..text)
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
 state:set_text((names[d.state] or d.state)..'     '..(d.page+1)..' / '..d.total)
 foot(5,'会话',function() list(0) end)
 foot(8,'退出',t.exit)
 if d.token then
  body:set_text('工具申请    '..d.title..'\n\n仅限本次操作。详情不明确时请拒绝。')
  foot(6,'拒绝',function() fetch('cancel_permission '..ref..' '..d.token) end)
  if d.allow then foot(7,confirm==d.token and '确认允许' or '允许一次',function()
   if confirm==d.token then fetch('allow_once '..ref..' '..d.token) else confirm=d.token render() end
  end,warn) end
  return
 end
 body:set_text(d.text)
 if d.page>0 then foot(1,'上一页',function() read(d.page-1) end) end
 if d.page+1<d.total then foot(2,'下一页',function() read(d.page+1) end) end
 if pos~=-1 then foot(4,'最新',function() read(-1) end) end
 foot(6,'刷新',function() read(pos) end)
 if d.state=='running' then foot(7,'取消任务',function() fetch('cancel '..ref) end,warn)
 elseif d.state~='cancelling' then foot(7,'写消息',compose,mint) end
end
render=function()
 for i=1,8 do buttons[i]:set_pos(760,0) actions[i]=nil end
 body:set_pos(32,163) body:set_size(656,339) body:set_text('')
 if problem then
  title:set_text('Codex   /   连接提示') state:set_text(problem)
  body:set_text(uncertain and '请求结果未确认。重试使用相同编号，也可返回列表核对。' or '请检查 NAS 连接。')
  foot(5,'会话',function() resetdraft() list(0) end)
  foot(7,'重试',function() fetch(retry) end,mint) foot(8,'退出',t.exit)
 elseif composing then editor()
 elseif not d then title:set_text('Codex') state:set_text('正在读取')
 elseif ref then detail() else overview() end
end
fetch=function(cmd)
 if busy then return end
 local query=cmd or (ref and 'read '..ref..' '..pos or 'list '..page)
 busy=true problem=nil
 if not d then render() end
 if cmd then state:set_text('正在提交') end
 local function done(v,e)
  busy=false
  if not v then
   retry=cmd uncertain=cmd~=nil confirm=nil problem='暂不可用    '..(e or '') render() return
  end
  if v.ref and not v.total then pos=-1 confirm=nil fetch() return end
  if v.ref then ref=v.ref end
  if cmd then resetdraft() pos=-1 end
  if v.token~=confirm then confirm=nil end
  d=v problem=nil retry=nil render()
 end
 local ok,err=t.request('agent.inbox',query,done)
 if not ok then done(nil,err) end
end
s:load()
fetch()
t.every(2000,function() if not composing and not problem and not busy then fetch() end end)
