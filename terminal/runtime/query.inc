/* A flat, bounded serializer. Neither metatables nor JSON strings supplied by
 * scripts can select another operation. Lua string lengths count UTF-8 bytes. */
typedef struct { char bytes[97]; size_t size; } query_json_t;
static bool append_query(query_json_t *out, const char *s, size_t n)
{
    if (n > 96 - out->size) return false;
    memcpy(out->bytes + out->size, s, n);
    out->size += n;
    return true;
}
static bool query_string(query_json_t *out, const char *s, size_t n)
{
    if (n > 32 || !valid_text(s,n) || !append_query(out,"\"",1)) return false;
    for (size_t i=0; i<n; i++) {
        if ((unsigned char)s[i] < 32 || s[i] == 127) return false;
        if ((s[i] == '"' || s[i] == '\\') && !append_query(out,"\\",1)) return false;
        if (!append_query(out,s+i,1)) return false;
    }
    return append_query(out,"\"",1);
}
static bool encode_query(lua_State *L, query_json_t *out)
{
    const char *keys="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_0123456789";
    bool view=false, cursor=false;
    unsigned count=0;
    lua_pushnil(L);
    while (lua_next(L,2)) {
        if (++count>8 || lua_type(L,-2)!=LUA_TSTRING) return false;
        size_t len;
        const char *key=lua_tolstring(L,-2,&len);
        if (!len || len>48 || (key[0]>='0' && key[0]<='9') || strspn(key,keys)!=len ||
            !append_query(out,count==1?"{\"":",\"",2) || !append_query(out,key,len) ||
            !append_query(out,"\":",2)) return false;
        const bool is_view=!strcmp(key,"view"), is_cursor=!strcmp(key,"cursor"), limit=!strcmp(key,"limit");
        view |= is_view;
        cursor |= is_cursor;
        if (lua_type(L,-1)==LUA_TSTRING && !limit) {
            const char *value=lua_tolstring(L,-1,&len);
            if (!query_string(out,value,len)) return false;
        } else if (is_view || is_cursor) return false;
        else if (lua_isinteger(L,-1)) {
            lua_Integer v=lua_tointeger(L,-1);
            if (v<INT32_MIN || v>INT32_MAX || (limit && (v<1 || v>24))) return false;
            char number[16];
            int n=snprintf(number,sizeof(number),"%ld",(long)v);
            if (n<=0 || n>=(int)sizeof(number) || !append_query(out,number,(size_t)n)) return false;
        } else if (lua_isboolean(L,-1) && !limit) {
            const char *value=lua_toboolean(L,-1)?"true":"false";
            if (!append_query(out,value,strlen(value))) return false;
        } else return false;
        lua_pop(L,1);
    }
    return view && (!cursor || count==2) && append_query(out,"}",1);
}
static int query(lua_State *L)
{
    if (lua_gettop(L)!=3 || lua_type(L,1)!=LUA_TSTRING || !lua_istable(L,2) || !lua_isfunction(L,3))
        return reject(L,"invalid_argument");
    if (app.exit_requested || app.request!=LUA_NOREF) return reject(L,"busy");
    size_t n;
    const char *slug=lua_tolstring(L,1,&n);
    query_json_t out={0};
    if (!n || n>31 || slug[0]<'a' || slug[0]>'z' || strspn(slug,"abcdefghijklmnopqrstuvwxyz0123456789-")!=n ||
        !encode_query(L,&out)) return reject(L,"invalid_argument");
    const terminal_remote_t *remote=app.host.remote;
    if (!remote || !remote->begin || !remote->poll || !remote->release) return reject(L,"unsupported");
    char name[37]="data.";
    memcpy(name+5,slug,n);
    return start_request(L,3,NULL,remote,name,out.bytes,out.size,true);
}
static const char *query_error(const cJSON *root)
{
    if (!root) return "invalid_reply";
    const cJSON *error=cJSON_GetObjectItemCaseSensitive(root,"error");
    if (error) return cJSON_IsString(error) && !strcmp(error->valuestring,"stale_cursor") ? "stale_cursor" : "invalid_reply";
    const cJSON *items=cJSON_GetObjectItemCaseSensitive(root,"items");
    const cJSON *total=cJSON_GetObjectItemCaseSensitive(root,"total");
    const cJSON *version=cJSON_GetObjectItemCaseSensitive(root,"revision");
    const cJSON *cursor=cJSON_GetObjectItemCaseSensitive(root,"cursor");
    if (!cJSON_IsArray(items) || !cJSON_IsNumber(total) || total->valueint!=total->valuedouble ||
        !cJSON_IsString(version) || !*version->valuestring || strlen(version->valuestring)>32) return "invalid_reply";
    int count=cJSON_GetArraySize(items);
    if (count>24 || total->valueint<count || (!count && total->valueint) ||
        (cursor && (!cJSON_IsString(cursor) || !*cursor->valuestring || strlen(cursor->valuestring)>32 || count>=total->valueint)))
        return "invalid_reply";
    for (const cJSON *item=items->child; item; item=item->next) if (!cJSON_IsObject(item)) return "invalid_reply";
    return NULL;
}
