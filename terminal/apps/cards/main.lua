local lv,t=require('lvgl'),require('terminal')
lv.init()
local s=lv.create_screen()
local bg,card,fg,mint,dim=0x0D1827,0x1B3046,0xEFF5FC,0x72DFCC,0xA8BED3
s:set_style({bg_color=bg,bg_opa=255})
local function label(x,y,w,txt,c)
 local l=lv.label(s,{x=x,y=y,w=w,h=46,text=txt})
 l:set_style({text_color=c})
 return l
end
local function btn(x,y,w,txt)
 local b=lv.button(s,{x=x,y=y,w=w,h=82,text=txt})
 b:set_style({bg_color=card,text_color=fg,radius=18})
 return b
end
local title=label(32,67,654,'A2UI  /  卡片',mint)
local summary=label(32,120,654,'读取中',dim)
local rows={}
local refresh
for i=1,4 do
 local y=175+(i-1)*99
 local panel=lv.label(s,{x=30,y=y,w=660,h=82,text=''})
 panel:set_style({bg_color=card,bg_opa=255,radius=18})
 local value=label(50,y+22,620,'',fg)
 local b=btn(760,y,660,'')
 b:set_style({bg_color=mint,text_color=bg})
 b:on('clicked',function() refresh() end)
 rows[i]={panel,value,b}
end
local function render(d)
 title:set_text(d and d.simulated and 'A2UI  /  模拟' or 'A2UI  /  卡片')
 summary:set_text(d and d.summary or '连接不可用')
 for i,r in ipairs(rows) do
  local v=d and d.rows[i]
  local y=175+(i-1)*99
  r[1]:set_pos(v and v.kind=='card' and 30 or 760,y)
  r[2]:set_text(v and v.kind~='refresh' and v.label or (i==1 and d and d.fallback and '仅显示摘要' or ''))
  r[3]:set_pos(v and v.kind=='refresh' and 30 or 760,y)
  r[3]:set_text(v and v.kind=='refresh' and v.label or '')
 end
end
refresh=function()
 local ok,err=t.request('data.cards',render)
 if not ok and err~='busy' then render(nil) end
end
btn(30,590,320,'重新读取'):on('clicked',refresh)
btn(370,590,320,'退出'):on('clicked',function() t.exit() end)
s:load()
refresh()
t.every(30000,refresh)
