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
for _,tab in ipairs({'模型','趋势','总览','@back'}) do find('text',tab).clicked() end
assert(ui.exited)
