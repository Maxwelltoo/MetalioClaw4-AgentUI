-- Static fixture preview only. No local collector or user-supplied code is executed.
local cursors,serial={},0
local function valid(s)
    return type(s)=='string' and #s>=1 and #s<=32 and utf8.len(s) and not s:find('%c')
end
local function clone(v)
    if type(v)~='table' then return v end
    local copy={}
    for k,item in pairs(v) do copy[k]=clone(item) end
    return copy
end
local function prepare(slug,args)
    if type(slug)~='string' or #slug>31 or not slug:match('^[a-z][a-z0-9-]*$') or type(args)~='table' then return end
    local n,size,copy=0,1,{}
    for k,v in next,args do
        n=n+1
        if n>8 or type(k)~='string' or #k>48 or not k:match('^[a-zA-Z_][a-zA-Z0-9_]*$') then return end
        size=size+#k+4
        if valid(v) then size=size+2+#v+select(2,v:gsub('["\\]',''))
        elseif type(v)=='boolean' or (math.type(v)=='integer' and v>=-2147483648 and v<=2147483647) then
            size=size+#tostring(v)
        else return end
        copy[k]=v
    end
    if size>96 or not valid(copy.view) or (copy.cursor~=nil and (n~=2 or not valid(copy.cursor))) then return end
    if copy.limit~=nil and (math.type(copy.limit)~='integer' or copy.limit<1 or copy.limit>24) then return end
    return function()
        local source=queryFixtures[slug]
        local view=copy.view
        if not source then return nil,'denied' end
        local rows,start,limit={},1,copy.limit or 8
        if copy.cursor then
            local state=cursors[copy.cursor]
            if not state or state.view~=view or state.slug~=slug then return nil,'stale_cursor' end
            rows,start,limit=state.rows,state.start,state.limit
        else
            if not source.views[view] or not source.data[view] then return nil,'denied' end
            local allowed={view=true,limit=true}
            for _,k in ipairs(source.views[view]) do allowed[k]=true end
            for k in pairs(copy) do if not allowed[k] then return nil,'denied' end end
            for _,row in ipairs(source.data[view]) do
                local matches=true
                for k,v in pairs(copy) do
                    if k~='view' and k~='limit' and row[k]~=v then matches=false break end
                end
                if matches then rows[#rows+1]=row end
            end
        end
        local result={total=#rows,items={},revision='0000000000000001',simulated=true}
        for i=start,math.min(#rows,start+limit-1) do result.items[#result.items+1]=clone(rows[i]) end
        if start+limit<=#rows then
            serial=serial+1
            result.cursor=string.format('%016x',serial)
            cursors[result.cursor]={view=view,slug=slug,rows=rows,start=start+limit,limit=limit}
            if serial>64 then cursors[string.format('%016x',serial-64)]=nil end
        end
        return result,nil
    end
end
return prepare
