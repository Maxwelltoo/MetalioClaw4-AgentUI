/* Exercise the same MA2 validator used for installation and runtime lookup. */
#include "app_assets.h"
#include <assert.h>
#include <stdio.h>

int main(int argc, char **argv)
{
    assert(argc==2);
    FILE *f=fopen(argv[1],"rb");
    assert(f);
    uint8_t bytes[APP_ASSET_LIMIT+1];
    size_t n=fread(bytes,1,sizeof bytes,f);
    assert(n>0 && n<=APP_ASSET_LIMIT && !ferror(f));
    fclose(f);
    app_icon_t icon;
    assert(app_assets_find(bytes,n,"sun",&icon));
    assert(icon.width==96 && icon.height==96);
    assert(!app_assets_find(bytes,n,"../sun",&icon));
    assert(!app_assets_find(bytes,n,"",&icon));
    for (size_t i=0;i<n;++i) assert(!app_assets_find(bytes,i,NULL,NULL));
    bytes[n]=0;
    assert(!app_assets_find(bytes,n+1,NULL,NULL));
    assert(app_assets_find(bytes,n,NULL,NULL));
    uint8_t example[]={ 'M','A','2',1, 1,3,1,2,2,0,'a', 0,0,0,0, 1,2,3,255, 0,0x11 };
    uint8_t pixels[12];
    assert(app_assets_find(example,sizeof example,"a",&icon));
    assert(app_icon_runs(&icon,pixels));
    assert(!memcmp(pixels,"\0\0\0\0\1\2\3\377\1\2\3\377",12));
    const uint8_t bad[]={1,0x12,0x21,0xf1}; // underflow, bad index, overflow, missing length
    for (size_t i=0;i<sizeof bad;i++) {
        example[sizeof example-1]=bad[i];
        assert(!app_assets_find(example,sizeof example,NULL,NULL));
    }
    example[sizeof example-1]=0x11;
    example[10]='.';
    assert(!app_assets_find(example,sizeof example,NULL,NULL));
    example[10]='a';
    uint8_t pair[2*sizeof example-4];
    memcpy(pair,example,sizeof example);
    memcpy(pair+sizeof example,example+4,sizeof example-4);
    pair[3]=2;
    assert(!app_assets_find(pair,sizeof pair,NULL,NULL)); // duplicate
    pair[sizeof example+6]='b';
    assert(app_assets_find(pair,sizeof pair,"b",&icon));
    puts("MA2 decoding and malformed payloads OK");
}
