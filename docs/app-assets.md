# 应用包私有图片 · MA2

**边界**：主题、字体、基础操作图标、交互反馈和条形控件由宿主提供。天气等业务素材由对应应用的 `assets/*.png` 携带，不写入公共图片目录。当前支持静态 PNG，矢量设计稿需先在开发机栅格化。SVG 不在设备运行时解析。

## 应用开发

把 `sun.png`、`rain.png` 放入应用自有的 `assets` 目录，打包器自动收集，不需改 manifest。可选的 `assets/icon.png` 供抽屉展示，宽高各不超过 80 px，同样计入下述应用包图数与字节限制。文件名去后缀后匹配 `[a-z][a-z0-9_-]{0,23}`，不支持嵌套路径、动画和符号链接。每应用 1–16 张，每张 1–192 像素宽高。推荐使用少量纯色和透明背景，RGBA 最多 16 色，超过时通过 Pillow 量化，细小渐变和阴影会有偏差。

```lua
local pic=lv.image(screen,{x=32,y=130,src='sun'})
pic:set_src('rain')
local bar=lv.bar(screen,{x=34,y=290,w=652,h=20,value=0})
bar:set_style({bg_color=0x343935,text_color=0x5bdba0,radius=8})
bar:set_value(64)
```

图片自然尺寸，不允许通过 `w`、`h` 或 `set_size()` 拉伸。`set_src()` 仅查找当前应用包，找不到源会报错。重复设置同一源不重复解码。每个控件独立持有当前图的 ARGB8888 数据，设备端在 PSRAM 分配。每会话常驻像素预算 288 KiB，换图时最多临时再用一张 192² 图；删除控件或退出会话时释放像素及图缓存。进度条只接受 0–100 的整数，需显式指定宽高。图片和进度条均可置于 screen 或滚动容器，每个占用一个 widget。

`set_style({font='small'})` 可选择 `small/body/title/large`，实际字体来自宿主。按钮创建和 `set_text` 接受整个字符串 `@back`、`@mic`、`@send`、`@list`、`@stop`、`@down`、`@play`、`@plus`、`@tool`、`@check`、`@latest`、`@prev`、`@next` 自动切换为宿主图标，标签仅在显式设置 `icon=true` 时映射，聊天正文保持原文。宿主图标缺字时尝试 LVGL 标准字形或文字。

## 协议与验证

无图片时保持旧包字节不变。带图包布局为 104 字节原包头、UTF-8 Lua 脚本、单个零字节、MA2 section。包头之后的脚本、可选元数据、分隔字节和资源合计不超过 32,664 字节，资源区不超过 12,288 字节，整包不超过 32,768 字节，受开发链路和 NVS 预算共同约束。未引入新的分区和常驻文件。安装时整包验证完成后以一个 NVS blob 写入；内存中分离脚本与图形区。设备重启重新校验，目录项被替换不影响运行中应用持有的包副本。旧固件无法读取 MA2 包，降级前应保留原脚本包。

MA2 section 以 `MA2` 和单字节图数开头，图名按 ASCII 严格升序。每项为 `name_len:u8, width:u8, height:u8, colors:u8, runs_len:u16le`，其后紧跟无零终止符的图名、BGRA 调色板、逐行串接的 RLE。每个游程低四位为颜色索引，高四位 `0..14` 表示长度 `1..15`，高四位为 15 则再读一字节加 16。必须正好填满图形，禁止截断、非法颜色、重复名称及尾随字节。

在 `terminal` 目录执行以下命令进行仅离线打包和校验。打包带图应用需 Pillow，使用与正式安装同一 Python 环境。

```sh
python3 -B tools/pack_assets.py apps/today /tmp/today.ma2
python3 -B tools/test_pack_assets.py
cc -std=c11 -Wall -Wextra -Werror -Iruntime runtime/tests/assets.c -o /tmp/check-ma2
/tmp/check-ma2 /tmp/today.ma2
```

`/tmp/today.ma2` 是模拟器和原生测试使用的单独资源区，不是完整安装包。正常安装仍调用 `tools/install_app.py`。

安装时间单独保存在 NVS 的 `firstN` 记录中，与槽位及应用 ID 对应，不计入包大小。运行期间同槽替换可用 `bash terminal/tests/catalog.sh` 在仓库根目录验证。
