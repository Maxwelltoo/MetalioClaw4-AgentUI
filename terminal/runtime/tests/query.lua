local lv,t=require('lvgl'),require('terminal')
lv.init()
lv.create_screen():load()
local function fail() error('unexpected callback') end
local function invalid(name,args)
    local ok,err=t.query(name,args,fail)
    assert(not ok and err=='invalid_argument')
end
local slug='query-demo'
for _,name in ipairs({'','data.demo','../demo','bad\0suffix','0bad',string.rep('a',32)}) do invalid(name,{view='devices'}) end
for _,args in ipairs({{},false,{'bad'},{view={}}, {view=true}, {view='x',id=''}, {view='x',room='\255'},
    {view='x',id='a\nb'},{view='x',id='a\0b'},{view='x',limit=0},{view='x',limit=25},{view='x',limit='9'},
    {view='x',limit=false},{view='x',cursor=1},{view='x',cursor='old',limit=2},{view='x',x=1.5},
    {view='x',x=2147483648},{view='x',x=-2147483649},{view='x',['x-y']=1}, {view='x',id=string.rep('a',33)},
    {view='x',a=1,b=2,c=3,d=4,e=5,f=6,g=7,h=8},{view='x',a=string.rep('"',32),b=string.rep('b',16)}}) do
    invalid(slug,args)
end
assert(not t.request('data.query-demo','{}',fail))
local function query(args,cb) assert(t.query(slug,args,cb)) end
local revision,seen=nil,0
local function check(v,e)
    assert(v and not e and v.total==24 and v.revision)
    revision=revision or v.revision
    assert(v.revision==revision)
    for _,row in ipairs(v.items) do
        seen=seen+1
        assert(row.room=='书房' and row.id==string.format('d%02d',seen))
    end
    if v.cursor then query({view='devices',cursor=v.cursor},check) return end
    assert(seen==24)
    query({view='detail',id='d03'},function(d,why)
        assert(not why and d.total==1 and d.items[1].value==21 and d.revision==revision)
        query({view='devices',online=false,room='书房'},function(filtered)
            assert(filtered.total==4 and filtered.items[1].id=='d06')
            query({view='devices',room='a"\\b'},function(empty)
                assert(empty.total==0 and #empty.items==0)
                query({view='devices',cursor='old'},function(missing,why)
                    assert(not missing and why=='stale_cursor')
                    query({view='devices',unlisted=true},function(bad,reason)
                        assert(not bad and reason=='denied')
                        assert(t.request('data.query-demo',function(summary,why)
                            assert(summary.count==48 and not why)
                            local max={view='devices',a=string.rep('x',32),b=string.rep('x',32)}
                            assert(t.query(string.rep('a',31),max,function(result,err)
                                assert(not result and err=='denied')
                                query({view='devices'},function(d,e)
                                    assert(not d and e=='invalid_reply')
                                    t.exit()
                                end)
                            end))
                        end))
                    end)
                end)
            end)
        end)
    end)
end
query({view='devices',room='书房',limit=7},check)
local ok,reason=t.request('data.query-demo',fail)
assert(not ok and reason=='busy')
ok,reason=t.query(slug,{view='devices'},fail)
assert(not ok and reason=='busy')
