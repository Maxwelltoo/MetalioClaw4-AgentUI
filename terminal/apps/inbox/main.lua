local lv,t=require('lvgl'),require('terminal')
lv.init()
local s=lv.create_screen()
local bg,card,fg,mint,warn=0x0D1827,0x1B3046,0xEFF5FC,0x72DFCC,0xFFBD76
s:set_style({bg_color=bg,bg_opa=255})
local function label(x,y,w,h,txt,c)
 local l=lv.label(s,{x=x,y=y,w=w,h=h,text=txt})
 l:set_style({text_color=c})
 return l
end
local title=label(32,68,656,48,'Agent  /  收件箱',mint)
local state=label(32,119,656,48,'正在连接',fg)
local buttons={}
for i=1,7 do
 local foot=i>4
 local b=lv.button(s,{x=foot and 30+(i-5)*224 or 30,y=foot and 590 or 177+(i-1)*97,w=foot and 212 or 660,h=82,text=''})
 b:set_style({bg_color=card,text_color=fg,radius=17})
 buttons[i]=b
end
local body=label(42,186,636,376,'',fg)
local page,ref,d,busy,confirm=0,nil,nil,false,nil
local names={idle='空闲',running='执行中',waiting='等待授权',end_turn='已完成',cancelled='已取消',interrupted='已中断',cancelling='取消中'}
local function render()
 title:set_text('Agent  /  '..(d and d.profile or '收件箱')..(ref and '    '..ref or ''))
 state:set_text(not d and '暂不可用，稍后重试' or ref and (names[d.state] or d.state) or (#d.rows==0 and '暂无会话' or '会话列表    '..(page+1)))
 for i=1,4 do
  local r=d and not ref and d.rows[i]
  buttons[i]:set_pos(r and 30 or 760,177+(i-1)*97)
  buttons[i]:set_text(r and (r.ref..'      '..(names[r.state] or r.state)) or '')
 end
 local auth=d and d.token
 body:set_text(ref and d and (auth and ('工具申请    '..d.title..'\n\n仅限本次操作。详情不明确时请拒绝。') or d.text) or '')
 body:set_style({text_color=auth and warn or fg})
 if not ref and d and #d.rows==0 then body:set_text('从 NAS 发起对话后，可在这里查看进度、处理授权或取消任务。') end
 buttons[5]:set_pos((ref or page>0) and 30 or 760,590)
 buttons[6]:set_pos((ref or (d and d.more)) and 254 or 760,590)
 buttons[5]:set_text(ref and '会话列表' or '上一页')
 buttons[6]:set_text(not ref and '下一页' or auth and '拒绝' or d and d.state=='running' and '取消任务' or '刷新')
 buttons[7]:set_text(auth and d.allow and (confirm==auth and '确认允许' or '允许一次') or '退出')
 buttons[7]:set_style({text_color=auth and warn or mint})
end
local function fetch(cmd)
 if busy then return end
 busy=true
 local ok=t.request('agent.inbox',cmd or (ref and 'view '..ref or 'list '..page),function(value,err)
  busy=false
  d=value
  if not d or d.token~=confirm then confirm=nil end
  render()
 end)
 if not ok then busy=false d=nil confirm=nil render() end
end
for i,b in ipairs(buttons) do
 b:on('clicked',function()
  if busy then return end
  if i==7 then
   if d and d.token and d.allow then
    if confirm==d.token then confirm=nil fetch('allow_once '..ref..' '..d.token)
    else confirm=d.token render() end
   else t.exit() end
   return
  end
  confirm=nil
  if i<=4 then
   if ref or not d or not d.rows[i] then return end
   ref=d.rows[i].ref
  elseif i==5 then
   if ref then ref=nil elseif page>0 then page=page-1 end
  elseif i==6 then
   if ref and d and d.token then fetch('cancel_permission '..ref..' '..d.token) return end
   if ref and d and d.state=='running' then fetch('cancel '..ref) return end
   if not ref and d and d.more then page=page+1 end
  end
  d=nil render() state:set_text('正在读取') fetch()
 end)
end
s:load()
render()
fetch()
t.every(2000,function() fetch() end)
