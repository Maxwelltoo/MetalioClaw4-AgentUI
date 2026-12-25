-- Synthetic cards only. Keep the legacy snapshot path when no examples are loaded.
local serial,events,prepared=0,0,nil
local function token()
    serial=serial+1
    return string.format('%016x',serial)
end
for _,doc in ipairs(docs) do doc.revision=token() end
local function query(args)
    return function()
        if #docs==0 then return {revision='empty',total=0,items={},count=0} end
        local index,page=args.index or 1,args.page or 1
        if not docs[index] then index,page=1,1 end
        local doc=docs[index]
        local pages=(#doc.rows+2)//3
        if page<1 or page>pages then page=1 end
        local items={}
        for n=page*3-2,math.min(page*3,#doc.rows) do
            local copy={}
            for k,v in pairs(doc.rows[n]) do copy[k]=v end
            items[#items+1]=copy
        end
        print('CARD_PAGE '..doc.card..' '..page)
        return {revision=doc.revision,items=items,total=#items,card=doc.card,index=index,count=#docs,
                pages=pages,page=page,summary=doc.summary,simulated=true}
    end
end
local function action(body)
    if type(body)~='string' or #body>96 then return nil,'denied' end
    if body:find('"prepare"',1,true) then
        local revision=body:match('"r":"(%x+)"')
        local doc
        for _,d in ipairs(docs) do if revision==d.revision then doc=d end end
        local row=doc and doc.rows[tonumber(body:match('"i":(%d+)'))]
        if not row or not row.action then return nil,'denied' end
        local raw=body:match('"v":([%w]+)')
        local value,shown=tonumber(raw)
        if row.kind=='slider' and value and value>=0 and value<=100 then shown=value
        elseif row.kind=='selector' and row.options[value] then shown=row.options[value]
        elseif row.kind=='switch' and (raw=='true' or raw=='false') then
            value=raw=='true';shown=value and '开' or '关'
        elseif row.kind=='button' and raw=='true' then value=true;shown='提交'
        else return nil,'denied' end
        prepared={doc=doc,row=row,value=value,nonce=token(),revision=revision}
        print('CARD_PREPARE '..row.id..' '..tostring(value))
        return {status='prepare',nonce=prepared.nonce,expires_s=30,summary=row.label..' → '..tostring(shown)}
    elseif prepared and body:find('"confirm"',1,true) and body:match('"nonce":"(%x+)"')==prepared.nonce
        and prepared.doc.revision==prepared.revision then
        local p=prepared
        prepared=nil
        if p.row.kind~='button' then p.row.value=p.value end
        p.doc.revision=token()
        events=events+1
        print('CARD_CONFIRM '..p.row.id..' '..tostring(p.value))
        return {status='ok',event=events,revision=p.doc.revision}
    end
    return nil,'denied'
end
return {query=query,action=action}
