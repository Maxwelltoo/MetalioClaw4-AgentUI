---
name: metalio-app
description: Build or review an offline-capable Lua dashboard for a 720x720 Metalio terminal with an optional read-only Linux collector. Covers source contracts, synthetic previews and device limits.
---

# Metalio 应用开发

在仓库根目录工作。每个应用只改 `terminal/apps/<slug>/`，slug 为小写英文及连字符。遵循 `terminal/apps/nas-monitor/main.lua` 已有的布局 API，但新数据源使用本文的 `data.<slug>` 结构化请求。先核实数据源和实际宿主能力，再设计布局。向集成人报告文档与运行时差异，禁止为单个应用修改固件、共享测试或框架。

## 默认采用图标按钮

小屏上优先保留正文和操作空间。通用动作使用宿主图标，同一动作在各应用保持相同图形、位置和触觉反馈。页面只保留一个返回入口，底部左侧 `@back`，中间突出主动作，右侧放辅助动作。开关同时用滑块位置、图形或配色表达状态，不能只靠颜色。状态提示与按钮分开，避免用斜线拼接信息。

| 用途 | 统一图标 |
| --- | --- |
| 导航 | `@back` 返回、`@prev` 上一项、`@next` 下一项、`@latest` 回到最新、`@down` 收起、`@list` 列表 |
| 输入 | `@mic` 录音、`@keyboard` 键盘、`@wake` 开启唤醒、`@wakeoff` 关闭唤醒、`@upload` 上传、`@send` 发送 |
| 媒体 | `@speaker` 朗读、`@play` 播放、`@stop` 停止 |
| 操作与状态 | `@plus` 新建或追加、`@edit` 编辑、`@trash` 清空、`@cancel` 取消、`@retry` 刷新或重试、`@check` 完成、`@tool` 工具 |

标题、日期、会话名称等内容可以直接点选。授权、不可逆操作和容易混淆的选项保留明确的短文字。涉及上传的动作要在旁边交代数据去向。不要用猜不出含义的图形代替必要说明。模拟器和设备可能有字形差异，请在目标设备检查图标大小、点击区域、开关两态和控件复用后的恢复。

## 提交内容

- `manifest.json` 至少含 `id` (`io.metalio.<slug>`)、`name`（简短中文名）、`version`、`entry` (`main.lua`)、`capabilities` (`["data.<slug>"]`)、`storage` (`{"package":"internal","data":"none"}`)，以及 `collector` (`{"ttl_s":300}`，允许 15..3600)。
- `main.lua` 单文件，安装包总大小最多 32768 字节，图片资源占用同一包预算，资源区最多 12288 字节。临时调试 deploy 仍限 12288 字节，独立于 TF。首次展示可用的等待页，收到响应才绘制真实值。保持一个屏幕，切换内容复用控件。样式、信息优先级可自由设计。顶部 62 px 留给系统状态栏。主内容在 x=34..686、y=72..588 内，中文正文字体约 28 px，留足长文本空间。底部 y=612..696 左侧统一返回，右侧放刷新或切换，按钮至少 70px 高。不可用、缺失、跨日和空值不能伪装成 0。错误时清理旧读数并允许重试。避免 emoji 或未验证的符号。
- `collect.py` 是 NAS 上受信任的 Python 3.11 脚本，由 `python3 -I` 从任意 cwd 启动。只用标准库，定位用户命令用 `Path.home()` 拼固定路径，禁止 shell、拼接外部参数、调模型、写入业务数据或日志。单次最长 12 秒，所有子进程要有更短的超时。stdout 严格输出一个紧凑 UTF-8 JSON 对象，`json.dumps(...,ensure_ascii=False,separators=(',',':'),allow_nan=False)`，总量不超过 3072 字节。失败非零退出，部分缺失省略字段。避免输出任何标识符或原始明细。计数限制在有符号 32 位，金额可用整数最小单位或定长展示字符串。仅传必要字段，建议预先格式化日期和单位。最多 6 层、160 节点，每个字符串最多 512 UTF-8 字节（无 NUL），数组最多 32 个元素，键为 ASCII 标识符。模拟标志 `simulated` 由宿主追加，采集器不返回该键。
- `schema.json` 为采集输出的 JSON Schema Draft 2020-12，声明类型、必填字段、范围，拒绝未知属性。不使用外部引用。`fixture.json` 为完全手写的虚构成功样本，符合 schema。`test_collect.py` 用 `unittest` 和合成命令输出覆盖常规、缺失和边界，从应用目录运行 `python3 -B -m unittest -v`。`README.md` 说明来源、字段单位、缺失语义、刷新频率、验证方法、点击坐标及预期变化。
- **实际 CLI 返回、截图、日志、凭证、主机地址及工作区路径不可进入 Git**。真实返回只在内存中检查，模拟数据不要照抄真实输出。不要将真实数据发给外部服务。禁止操作 Hermes。仅使用授权的只读命令。不要自行部署、刷机或与设备通信。

## 运行时契约

```lua
local lv,t=require('lvgl'),require('terminal')
lv.init()
local screen,c=lv.create_screen(),t.theme()
screen:set_style({bg_color=c.bg,bg_opa=255})
local label=lv.label(screen,{x=34,y=90,w=640,h=58,text='等待更新'})
label:set_style({text_color=c.text,font='body'})
local exit=lv.button(screen,{x=34,y=612,w=84,h=84,text='@back'})
exit:set_style({bg_color=c.raised,text_color=c.text,bg_opa=255,radius=14})
exit:on('clicked',function() t.exit() end)
local function refresh()
    local ok,reason=t.request('data.example',function(d,err)
        if not d then label:set_text('数据暂不可用') return end
        label:set_text((d.simulated and '模拟  ' or '') .. (d.title or '--'))
    end)
    if not ok and reason~='busy' then label:set_text('数据暂不可用') end
end
screen:load()
refresh()
t.every(60000,refresh)
```

- M8.8 先检查 `lv.slider`、`lv.switch`、`t.foreground`，再加载 `require('controls')`。滑块 `preview` 仅用于本地显示，松手变化才 `commit`。开关使用布尔值，程序回填静默。选择器、固定复用行、确认和前台状态观察参见[控件示例](../../terminal/examples/controls-demo/README.md)与[接口](../../terminal/runtime/README.md)。`ui.watch` 占用会话唯一计时器，按查询版本轮询，不推送提醒。应用可声明 `collector.config` 供受信任的服务端按应用读取，见[独立发布](../../docs/app-deploy.md)。不要把私有值放进 Lua、返回数据或包中。
- M8.7 支持可选的 [只读分页查询](../../docs/data-query.md)。先检查 `t.query`，按 `terminal/examples/query-demo/` 准备视图、字段白名单、查询 schema 和模拟数据。翻页只传 `view` 与 `cursor`，游标过期或详情版本变化时重读首页。使用 `python3 -B terminal/tools/check_query.py terminal/apps/<slug>` 检查模拟数据。
- `t.request` 拉取经 NAS 缓存的对象，**不用** `t.subscribe`。每次只允许一个在途请求，返回 `true` 或 `false,reason`。异步回调 `function(data,err)`，成功直接得到嵌套 Lua table，数组从 1 开始。动态实体应使用对象数组，并按长度复用有限控件或滚动窗口。失败 `data=nil`，错误包括 `offline`、`timeout`、`denied`、`unavailable`、`busy`。`data.simulated==true` 时务必显示模拟标记。未连接时提示而非回退模拟。每会话最多一个 `t.every(ms,fn)`，1000..60000ms。`t.exit()` 结束会话。结构化数据边界见 `docs/structured-data-contract.md`，仅使用以上公共子集。
- 板端运行时提供精简 Lua base、`string`、`math`、`table`、`utf8` 和 `require('terminal')`、`require('lvgl')`。不开放 `os`、`io`、`debug`、`pcall` 或动态加载。可用 `tostring`、`tonumber`、`ipairs`、`pairs`、`type`、`#`、`..`、`//`、`%`。每轮最多 50000 条指令，Lua 堆 128 KiB。不要用阻塞循环。
- 板端最多 76 个控件（含 screen）。用 `widget:show(boolean)` 切换非屏幕控件的可见性。横滑、滚动通知、`lv.arc` 和图片缩放见[运行时接口](../../terminal/runtime/README.md)。支持 `lv.label`、`lv.button`、`lv.textarea` 与 `lv.container(screen,{x=28,y=154,w=666,h=425,scroll='vertical'})`。容器和文本框的父节点为 screen，标签和按钮也可放入滚动容器。标签可 `:set_size(638,'auto')` 并以 `:height()` 测量折行高度，按累计高度排布。滚动容器支持 `:content_height()`、`:scroll_y()`、`:scroll_remaining()`、`:scrolling()`、`:scroll_to(y)` 和 `:scroll_to_bottom()`。用户正在拖动和惯性滚动时避免重排或抢走阅读位置。系统键盘支持离线简体单字拼音。`terminal.chunks(text,86)` 按 UTF-8 字符边界拆分，正文不超过 1024 字节。语音只对受信任的会话应用开放。文本输入复用 `local field=lv.textarea(screen,{x=32,y=118,w=656,h=156,text=''})`。加载后 `field:focus(true)` 或点按文本框打开 AgentUI 系统悬浮键盘。用 `field:get_text()` 取草稿，提交和放弃时 `field:focus(false)`。系统键盘占 y=400..719，编辑区和操作按钮放在上方。键盘确认仅收起，发送需明确操作。不要在应用中拼键盘、预置回复短语或实现输入法。文本框最多 256 字符，实际请求还需按 UTF-8 字节数限长。浏览器模拟器不保证有板端的系统键盘。公共方法 `:set_pos(x,y)`、`:set_size(w,h)`、`:set_text(text)`、`:set_style({bg_color=0xRRGGBB,text_color=0xRRGGBB,radius=整数,bg_opa=0..255})`。空标签带背景可作卡片和条形图。按钮仅 `:on('clicked',fn)`，不可重复绑定。尺寸为正整数。先创建背景再创建文字。屏幕创建后务必 `screen:load()`。

## 主题和资源

- 通过 `t.theme()` 取 `bg/card/raised/text/muted/accent/ink/warning/danger/green`。强调按钮使用 `accent` 配 `ink`。`set_style` 的 `font` 支持 `small/body/title/large/number`（`number` 为板端大号数字字体）。按钮全文等于 `@back/@mic/@send/@list/@stop/@down/@play/@plus/@tool/@check/@latest/@prev/@next` 时变为系统图标。标签通过 `set_style({icon=true})` 显式启用图标。外部提供的文字宜用普通标签显示。`:text_width()` 返回最长自然行的像素宽度。`t.contains(text,needle)` 做字面匹配，`t.keyboard_visible()` 查询系统键盘。`t.ring(state)` 支持 `idle/working/recording/waiting/error`，恢复空闲时设回 `idle`。
- `lv.bar(screen,{x=34,y=200,w=652,h=18,value=0})` 用 `:set_value(n)` 更新 0..100 整数，`bg_color` 为轨道，`text_color` 为进度。分母未知或统计口径不一致时隐藏进度，不用 0% 代替。
- `lv.image(screen,{x=52,y=170,src='sun'})` 用 `:set_src('rain')` 更换应用私有图片。静态 `assets/*.png` 由 Pillow 打包，最多 16 张且每张宽高均不超过 192 px，抽屉 `icon.png` 不超过 80 px。使用原图尺寸，16 色以内最佳。图片、进度条也各占一个控件。MA2 资源区至多 12,288 字节，脚本、元数据、资源与头部合计不超过 32,768 字节，详见 [应用包私有图片](../../docs/app-assets.md)。
- 天气沿用 `today` 与 `data.today`，采集 `today weather --json`，按实际可用日期切换七日预报。健康独立使用 `health` 与 `data.health`，采集 `today health --json`。两者只读各自的 fixture，不把健康数据合入天气页面。

## 验证

1. 测试采集和验证 fixture/schema。用合成成功、错误、缺失样本走一次页面回调和所有按钮。检查文件大小、控件数量与中文截断。不要拿完整 ESP-Claw 额外能力替代板端子集。
2. 集成人会使用 `terminal/tests/native.sh` 运行原生绑定，对照 `terminal/simulator` 的 Chromium 截图，随后才联调真机。在 `terminal/simulator` 运行 `node preview.mjs ../apps/<slug>/main.lua`，宿主自动选择同目录 fixture 并标为模拟。原生测试可在 `terminal` 目录用已构建的 `session_test apps/<slug>/main.lua` 读取夹具，自动覆盖启动与回调。临时文件放在仓库外。
   `data.*` 请求单独超时 18 秒，采集脚本上限 12 秒。`action.*` 只能使用 manifest 已声明的动作，参数是紧凑 JSON 且首版最多 96 字节。所有动作必须先 prepare，显示服务端摘要，用户确认后再用一次性 nonce 和 client token confirm。应用 io.metalio.<slug> 只可声明 action.<slug>，Lua 不传 uid 或 name。超时先回读状态，禁止自动重试。参见 terminal/examples/smart-home 和 docs/action-channel-design.md。缓存按 NAS 的本地日期跨日失效，页面下次刷新时才取得新值。按数据源实际采样日期标示同步时间，仅有时分时不要推断为今天。用量统计需区分滚动窗口和自然日。
3. 返回交付文件、通过和未验证项、Skill 中不能独立推断的内容、改进建议。先报告框架缺口，避免自行增加私有接口。
