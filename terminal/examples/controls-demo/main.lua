-- Only changes this page. No audio, persistence or action channel.
local lv,t=require('lvgl'),require('terminal')
lv.init()
local s,c=lv.create_screen(),t.theme()
s:set_style({bg_color=c.bg,bg_opa=255})
local function label(x,y,w,h,text,font,color,align)
    local b=lv.label(s,{x=x,y=y,w=w,h=h,text=text})
    b:set_style({font=font or 'body',text_color=color or c.text,align=align or 'left',ellipsis=true})
    return b
end
local function button(x,w,text)
    local b=lv.button(s,{x=x,y=612,w=w,h=84,text=text})
    b:set_style({bg_color=c.raised,bg_opa=255,text_color=c.text,radius=16})
    return b
end
local back=button(34,84,'@back')
back:on('clicked',t.exit)
label(34,76,360,52,'模拟音响','title')
if not lv.slider or not lv.switch or not t.foreground then
    label(34,262,652,90,'请更新固件后体验控件')
    s:load()
    return
end
local ui=require('controls')
local source=label(360,81,326,38,'仅在本页演示','small',c.muted,'right')
label(34,136,652,178,''):set_style({bg_color=c.card,bg_opa=255,radius=22})
local power=lv.switch(s,{x=550,y=158,w=106,h=54,value=true})
power:set_style({bg_color=c.muted,text_color=c.green})
local sound=label(413,169,110,46,'已开启','body',c.text,'right')
label(60,169,90,44,'音量','body',c.muted)
local number=label(156,152,232,78,'35%','number')
local slider=lv.slider(s,{x=76,y=251,w=568,h=22,value=35})
slider:set_style({bg_color=c.muted,bg_opa=255,text_color=c.accent})
local names={'音乐','人声','影院'}
local info=label(139,639,332,46,'试试拖动滑块','small',c.muted)
local reset=button(486,200,'恢复默认')
local mode=ui.selector(s,{x=34,y=331,w=652,h=74,items=names,change=function(i)
    info:set_text('音效已切换为'..names[i])
end})
local function setPower(on)
    sound:set_text(on and '已开启' or '已关闭')
    sound:set_style({text_color=on and c.green or c.muted})
end
local function preview(v) number:set_text(v..'%') end
local function preset(v,index)
    if not slider:set_value(v) then return end
    preview(v)
    power:set_value(true)
    setPower(true)
    mode:set_value(index)
end
power:on('commit',function(on) setPower(on) info:set_text(on and '模拟播放' or '模拟暂停') end)
slider:on('preview',preview)
slider:on('commit',function(v) info:set_text('音量已设为 '..v..'%') end)
setPower(true)
local rows=ui.list(s,{x=34,y=422,w=652,h=78,rows=2,value_width=246,select=function(item)
    preset(item.level,item.mode)
    info:set_text('已应用'..item.text)
end})
local function bind(items)
    local nextRows={}
    for i,item in ipairs(items) do
        nextRows[i]={text=item.name,value=names[item.mode]..'    '..item.level..'%',mode=item.mode,level=item.level}
    end
    rows:set_items(nextRows)
end
bind({{name='夜间阅读',mode=1,level=18},{name='周末电影',mode=3,level=67}})
local confirm=ui.confirm(s)
reset:on('clicked',function()
    confirm:open('恢复默认设置？','音量将恢复为 35%，音效切换为音乐。只影响本页演示。',function(yes)
        if yes then preset(35,1) end
        info:set_text(yes and '已恢复默认设置' or '已取消')
    end)
end)
s:load()
ui.watch('controls-demo',{view='presets',limit=2},15,function(page)
    if not page then source:set_text('本地演示') return end
    source:set_text(page.simulated and '模拟数据' or 'NAS 演示预设')
    bind(page.items)
end)
