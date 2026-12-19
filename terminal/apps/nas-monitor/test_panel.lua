local ui=dofile('../../tests/panel.lua')('data.nas-monitor')
local a={{name='normal',state='exited',status='Exited (0)'},
         {name='failed',state='exited',status='Exited (137)'},
         {name='sick',state='running',status='Up (unhealthy)'}}
for i=4,24 do a[i]={name='demo'..i,state='running',status='Up'} end
local d={containers=a,cpu=0,memory=100}
ui.poll() assert(ui.requests==1)
ui.receive(d)
assert(ui.find('text','2 个容器需关注') and ui.find('value',0) and ui.find('value',100))
ui.tap(34,462) assert(ui.find('text','异常退出') and ui.find('text','不健康') and not ui.find('text','normal'))
ui.tap(0,0) assert(ui.find('text','非零退出码，可查看最近一次退出日志'))
ui.screen.right() ui.tap(529,137) assert(ui.find('text','normal') and not ui.find('text','failed'))
ui.tap(34,137) ui.list:scroll_to(790)
ui.tap(0,763) assert(ui.find('text','demo8'))
ui.tap(34,612) assert(ui.list:scroll_y()==790)
a[8],a[9]=a[9],a[8]
ui.receive(d) assert(ui.list:scroll_y()==899)
ui.receive(nil,'offline') assert(ui.find('text','离线 · 上次快照') and ui.find('text','demo8'))
ui.screen.right() ui.screen.left() assert(ui.list:scroll_y()==899)
ui.tap(34,612) assert(ui.exited)

local panel=dofile('../../tests/panel.lua')('data.nas-monitor')
assert(#panel.widgets==76)
local current={name='demo-cache',state='running',status='Up (healthy)',mem='123.4 MiB'}
local snap={cpu=42,memory=76,containers={current}}
panel.receive(snap)
panel.tap(414,618)
assert(panel.find('text','内存 123.4 MiB   ·   Up (healthy)'))
panel.tap(364,137) assert(panel.find('text','此分类暂无容器'))
panel.tap(34,137) panel.tap(0,0)
assert(panel.find('text','内存占用    123.4 MiB') and panel.find('text','健康检查通过'))
panel.receive(nil,'offline') assert(panel.find('text','内存占用    123.4 MiB'))
current.mem='0 B' panel.receive(snap) assert(panel.find('text','内存占用    0 B'))
current.mem=nil panel.receive(snap) assert(panel.find('text','内存占用    未上报'))
current.mem='99 MiB' current.state='exited' current.status='Exited (0)'
panel.receive(snap) assert(panel.find('text','内存占用    未运行') and panel.find('text','退出码为 0，进程已正常结束'))
current.state='paused' current.status='Paused'
panel.receive(snap) assert(panel.find('text','内存占用    已暂停采样'))
snap.containers={} snap.container_count=0 panel.receive(snap)
assert(panel.find('text','当前快照中已无此容器') and not panel.find('text','内存占用    已暂停采样'))
panel.screen.right() assert(panel.find('text','暂无容器'))
panel.screen.right() assert(not panel.find('text','此分类暂无容器') and #panel.widgets==76)
