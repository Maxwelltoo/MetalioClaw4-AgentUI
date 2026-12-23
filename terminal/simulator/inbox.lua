-- Local synthetic conversations only. Never touches the NAS, audio or device.
local system=require('system')
local clock=system.millis
local ride={ref='000000000001',title='周末骑行计划',state='end_turn',roles={},blocks={}}
local items={ride,
    {ref='000000000002',title='整理读书笔记',state='waiting',token='fixture',allow=true,action='查看模拟目录',roles={},blocks={}}
}
local function append(role,body)
    table.insert(ride.roles,role);table.insert(ride.blocks,body)
end
for i,place in ipairs({'河滨公园','老桥','观景台','自行车驿站','湖心亭','北门'}) do
    append('user',place..'附近能停下来休息吗？')
    append('tool','地图 已完成')
    append('agent',string.format('第 %d 站在%s。沿步道慢行，过路口前请下车。\n这里可以补水，建议休息 10 分钟。',i,place))
end
append('user','周六天气呢？')
append('tool','天气 已完成')
append('agent','适合上午骑。预计多云，下午有阵雨。\n建议 8 点出发，11 点前返回。')
append('user','要带什么？')
append('agent','带水、头盔和轻便雨衣。要我规划一条 20 公里的路线吗？')
-- One synthetic utterance per launch. Rearming after cancel must stay quiet.
local mode,started,wakePending='idle',0,true
local function voice(action)
    local now,previous=clock(),mode
    if action=='arm' then mode='armed'
    elseif action=='record' then mode='recording'
    elseif action=='finish' then mode='waiting'
    elseif action=='speak' then mode='playing'
    elseif action=='cancel' then mode='idle' end
    if action~='poll' and mode~=previous then started=now end
    local elapsed=now-started
    if mode=='armed' and wakePending and elapsed>=2500 then
        wakePending=false;mode='recording';started=now
        print('WAKE_WORD_SIMULATED')
    elseif mode=='recording' and elapsed>=15000 then mode='captured'
    elseif mode=='waiting' and elapsed>1800 then mode='result'
    elseif mode=='playing' and elapsed>3000 then mode='idle' end
    if mode~=previous then print('VOICE_SIMULATED '..mode) end
    if mode=='result' then return mode,'请规划一条 20 公里的路线。' end
    return mode
end
local config={{id='reasoning_effort',currentValue='medium',options={
    {value='low'},{value='medium'},{value='high'},{value='xhigh'},{value='minimal'}
}}}
local parts,serial={},0
local function request(query)
    local cmd,ref=query:match('^(%S+) (%S+)')
    serial=serial+1
    local op=string.format('%016x',serial)
    if cmd=='create' then
        local created=string.format('%012x',#items+1)
        table.insert(items,1,{ref=created,title='新会话',state='idle',blocks={},roles={}})
        return {ref=created}
    end
    for _,entry in ipairs(items) do
        if entry.until_ms and clock()>=entry.until_ms then
            entry.until_ms=nil;entry.state='end_turn'
            table.insert(entry.blocks,'模拟回复：建议沿河骑行十公里，再原路返回。');table.insert(entry.roles,'agent')
        end
    end
    local value={op=op,simulated=true}
    if cmd=='list' then
        local first=tonumber(ref)*4+1
        value.rows={};value.more=first+3<#items
        for i=first,math.min(first+3,#items) do
            local row=items[i]
            table.insert(value.rows,{ref=row.ref,title=row.title,state=row.state})
        end
        return value
    end
    local item
    for _,entry in ipairs(items) do if entry.ref==ref then item=entry end end
    if not item then return nil,'unavailable' end
    if cmd=='options' then return {profile='codex',configOptions=config} end
    if cmd=='config' then
        assert(query=='config '..item.ref..' reasoning_effort high')
        config[1].currentValue='high'
        return {ref=ref}
    end
    if cmd=='part' then
        local key,index,last,text=query:match('^part %S+ (%S+) (%d+) ([01]) (.+)$')
        if index=='0' then parts[key]={} end
        if not parts[key] or #parts[key]~=tonumber(index) then return nil,'denied' end
        table.insert(parts[key],text)
        if last=='0' then return {part=tonumber(index)} end
        table.insert(item.blocks,table.concat(parts[key]));table.insert(item.roles,'user');parts[key]=nil
        item.state='running';item.until_ms=clock()+4000
    elseif cmd=='cancel' or cmd=='cancel_permission' or cmd=='allow_once' then
        item.token=nil;item.until_ms=nil;item.state=cmd=='allow_once' and 'end_turn' or 'cancelled'
    elseif cmd~='window' then return nil,'denied' end
    local start,count=-1,4
    if cmd=='window' then
        local pos,n=query:match('^window %S+ (%-?%d+) (%d+)$')
        start=tonumber(pos or query:match('^window %S+ (%-?%d+)$'))
        count=tonumber(n) or 4
        if not start or start < -1 or count<1 or count>8 then return nil,'denied' end
    end
    local blocks,roles=item.blocks,item.roles
    if #blocks==0 then blocks={'开始一段新对话'};roles={'empty'} end
    local total=#blocks
    local tail=start==-1
    local first=tail and total or math.min(start,total-1)
    value.blocks={};value.roles={};value.total=total;value.first=first
    value.ref=ref;value.state=item.state;value.token=item.token;value.allow=item.allow;value.title=item.action
    local bytes=0
    for n=1,count do
        local i=tail and first-n+1 or first+n
        if not blocks[i] then break end
        bytes=bytes+#blocks[i]:gsub('["\\\n]','xx')
        if bytes>2200 then break end
        local at=tail and 1 or n
        table.insert(value.blocks,at,blocks[i]);table.insert(value.roles,at,roles[i])
        if tail then value.first=value.first-1 end
    end
    return value
end
return {request=request,voice=voice}
