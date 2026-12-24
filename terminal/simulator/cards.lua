-- Local demo only. The real daemon owns authorization, validation and persistence.
local revision,prepared=1,nil
local function version() return string.format('%016x',revision) end
local function query(args)
    return function()
        if not doc then return {revision='empty',total=0,items={},count=0} end
        local pages=(#doc.rows+2)//3
        local page=args.page or 1
        if page>pages then page=1 end
        local items={}
        for n=page*3-2,page*3 do items[#items+1]=doc.rows[n] end
        return {revision=version(),items=items,total=#items,card='demo',index=1,count=1,
                pages=pages,page=page,summary=doc.summary,simulated=true}
    end
end
local function action(body)
    if not doc or type(body)~='string' or #body>96 then return nil,'denied' end
    if body:find('"prepare"',1,true) then
        local row=doc.rows[tonumber(body:match('"i":(%d+)'))]
        if not row or not row.action or body:match('"r":"(%x+)"')~=version() then return nil,'denied' end
        local v=body:match('"v":([%w]+)')
        prepared={row=row,value=tonumber(v) or v=='true'}
        print('CARD_PREPARE')
        local shown=prepared.value
        if row.kind=='selector' then shown=row.options[shown]
        elseif row.kind=='switch' then shown=shown and '开' or '关'
        elseif row.kind=='button' then shown='提交' end
        return {status='prepare',nonce=version(),expires_s=30,summary=row.label..' → '..tostring(shown)}
    elseif prepared and body:match('"nonce":"(%x+)"')==version() and body:find('"confirm"',1,true) then
        if prepared.row.kind~='button' then prepared.row.value=prepared.value end
        revision=revision+1
        prepared=nil
        print('CARD_CONFIRM')
        return {status='ok',event=revision-1,revision=version()}
    end
    return nil,'denied'
end
return {query=query,action=action}
