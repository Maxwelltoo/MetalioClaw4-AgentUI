-- Local synthetic conversations only. Never touches the NAS, audio or device.
local system=require('system')
local clock=system.millis
local items={
    {ref='000000000001',title='周末骑行计划',state='end_turn',roles={'user','agent'},
     blocks={'周六适合去河边骑车吗？','适合上午骑。预计多云，下午有阵雨。\n建议 8 点出发，11 点前返回。\n\n要我规划一条 20 公里的路线吗？'}},
    {ref='000000000002',title='整理读书笔记',state='waiting',token='fixture',allow=true,action='查看模拟目录',roles={},blocks={}}
}
local mode,started='idle',0
local function voice(action)
    local now=clock()
    if action=='arm' then mode='armed'
    elseif action=='record' then mode='recording'
    elseif action=='finish' then mode='waiting'
    elseif action=='speak' then mode='playing'
    elseif action=='cancel' then mode='idle' end
    if action~='poll' then started=now end
    local elapsed=now-started
    if mode=='armed' and elapsed>1800 then mode='recording';started=now
    elseif mode=='recording' and elapsed>=15000 then mode='captured'
    elseif mode=='waiting' and elapsed>1800 then mode='result'
    elseif mode=='playing' and elapsed>3000 then mode='idle' end
    if action~='poll' or mode=='result' then print('VOICE_SIMULATED '..mode) end
    if mode=='result' then return mode,'请规划一条 20 公里的路线。' end
    return mode
end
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
        for i=first,math.min(first+3,#items) do table.insert(value.rows,items[i]) end
        return value
    end
    local item
    for _,entry in ipairs(items) do if entry.ref==ref then item=entry end end
    if not item then return nil,'unavailable' end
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
    local total=#item.blocks
    local start=cmd=='window' and tonumber(query:match('(%-?%d+)$')) or -1
    local first=start<0 and math.max(0,total-4) or math.min(start,math.max(total-1,0))
    value.blocks={};value.roles={};value.total=total;value.first=first
    value.ref=ref;value.state=item.state;value.token=item.token;value.allow=item.allow;value.title=item.action
    for i=first+1,math.min(first+4,total) do
        table.insert(value.blocks,item.blocks[i]);table.insert(value.roles,item.roles[i])
    end
    return value
end
return {request=request,voice=voice}
