local ui=dofile('../../tests/panel.lua')('data.magpie')
local find,refresh=ui.find,ui.receive
ui.poll() assert(ui.requests==1)
refresh({peak_5h=0,seen_5h=2,peak_7d=100,seen_7d=1})
find('text','额度').clicked()
assert(find('text','0%').color==3 and find('text','100%').color==2)
refresh({peak_5h=93,seen_5h=3})
assert(find('text','93%').color==1 and not find('text','100%'))
refresh({}) assert(find('text','未收到订阅额度'))
local a={}
for i=1,12 do a[i]={name='demo'..i,windows={'5h 0%','7d --'}} end
for i=3,32 do a[4].windows[i]='W'..i..' '..i..'%' end
a[1].windows={'5h 99.1%','7d 99.8%','W3 99.5%'}
a[2].windows={'W4 100%'}
local d={accounts=a,at='12:30'}
refresh(d)
assert(find('text','7d 99.8%').y<find('text','W3 99.5%').y and not find('text','5h 99.1%'))
ui.tap(366,134) assert(find('text','demo2').y<find('text','demo1').y)
ui.tap(0,146) assert(find('text','剩余 0.2%') and find('text','剩余 0.9%'))
ui.screen.right() ui.tap(34,134) ui.list:scroll_to(450)
ui.tap(0,438) assert(find('text','窗口  1 / 32') and find('text','未上报比例'))
ui.list:scroll_to(4290) assert(find('text','已用  W32 32%'))
ui.tap(34,612) assert(ui.list:scroll_y()==450)
a[3],a[4]=a[4],a[3]
refresh(d) assert(ui.list:scroll_y()==304)
refresh(nil,'offline') assert(find('text','已离线  12:30') and find('text','demo4'))
ui.screen.right()
local name='deepseek-v4.1-flash-preview-20261219'
local v={names={'gemini-4-neon',name,'qwen3.8-27b','minimax-m4','gpt-6.3-astra','glm-5'},
 calls={3,6,7,16,5,4},costs={'1.000','0.500','0.300','0.200','0.001','--'},partial=32,
 tokens={'2','3','5','2','1','1'},trend={'--','0.500','1.500','0.001'},model_count=7,
 usage={input='2',output='1',read='10',write='1',hit='76.9%'},total={calls=41,tokens='14',usd='2.001'}}
refresh(v)
assert(find('text','模型  6/7') and find('text',name) and not find('text','趋势'))
ui.tap(366,134) assert(find('text','minimax-m4').y<find('text',name).y)
ui.list:scroll_to(450) assert(find('text','glm-5'))
ui.screen.right()
local ring=find('value',77)
assert(ring and find('text','缓存命中率') and find('text','76.9%'))
assert(find('text','输入').y<find('text','输出').y and find('text','输出').y<find('text','缓存读取').y)
assert(find('text','缓存读取').y<find('text','缓存写入').y and find('text','Tokens'))
v.usage.write='0' v.usage.hit='100.0%' refresh(v)
assert(ring.value==100 and find('text','100.0%') and not find('text','缓存写入'))
v.usage.hit='0.0%' refresh(v) assert(ring.value==0 and find('text','0.0%'))
v.usage.hit=nil refresh(v) assert(ring.value==0 and find('text','--'))
ui.screen.left() assert(ui.list:scroll_y()==450 and ring.hidden)
ui.tap(34,134) assert(ui.list:scroll_y()==0 and find('text','gemini-4-neon').y<find('text',name).y)
ui.screen.left() refresh(d) assert(find('text','demo4'))
for _,tab in ipairs({'模型','总览','@back'}) do find('text',tab).clicked() end
assert(ui.exited)
