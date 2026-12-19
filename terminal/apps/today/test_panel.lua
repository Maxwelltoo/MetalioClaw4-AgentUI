local ui=dofile('../../tests/panel.lua')('data.today')
local find,cb=ui.find,ui.receive
local mountains,shore,scene=find('src','mountains'),find('src','shore'),find('src','overcast')
assert(mountains.x==34 and mountains.y==135 and scene.x==386 and scene.y==135)
assert(shore.x==386 and shore.y==255)
cb(nil,'offline')
assert(find('text','离线 · 点右侧重试') and scene.src=='overcast')
local backgrounds={mix='lake',sun='lake',rain='showers',storm='showers'}
for sky,key in pairs({['晴转多云']='mix',['阴']='cloud',['晴']='sun',['雷阵雨']='storm',
                      ['大雪']='snow',['雾']='fog',['小雨']='rain'}) do
    cb({date='2032-05-01',days={{label='今天',sky=sky,humidity=0,uv=0}}})
    assert(scene.src==(backgrounds[key] or 'overcast'))
    assert(find('src','mountains')==mountains and find('src','shore')==shore)
    assert(find('src',key) and find('text','0%') and find('text','0  低'))
    assert(io.open('assets/'..key..'.png','rb')):close()
end
local days={}
for i=1,7 do days[i]={label='选'..i,date='2032-05-0'..i,temp='-18 ~ '..i..' C'} end
local d={date='2032-05-01',days=days}
for i=1,7 do
    cb(d)
    ui.tap(34+(i-1)*94,438)
    assert(find('text',i..'°') and find('text',days[i].date..'  选'..i))
end
ui.screen.left() assert(find('text','7°'))
ui.screen.right() assert(find('text','6°'))
ui.poll() cb(d) assert(find('text','6°'))
cb(nil,'offline')
assert(find('text','离线 · 保留上次预报') and find('text','6°'))
ui.tap(626,66) cb({date='2032-05-02',days=days})
assert(find('text','1°'))
ui.tap(34,612) assert(ui.exited)
