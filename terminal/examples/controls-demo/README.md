# 控件演示 0.1.0

模拟音响演示 M8.8 的五种交互和独立更新。只在当前页面更改数值，退出即复位。不会播放音频、变更系统音量或控制家电。入口和应用 ID 均独立于智能家居。

## 预览与验收

在仓库根使用 `python3 -B terminal/tools/check_query.py terminal/examples/controls-demo` 校验合成查询。浏览器在 `terminal/simulator` 运行 `bash build.sh`，设置 `PLAYWRIGHT_BROWSERS_PATH=$PWD/browsers`，运行 `node check_controls.mjs`、`node test.mjs --controls`。也可运行 `node preview.mjs ../examples/controls-demo/main.lua` 手动操作。Lua 运行时的 `TEST_QUERY_BRIDGE=ON` 回归还会加载本页和前台轮询用例。

| 操作 | 预期 |
| --- | --- |
| 拖动音量，或点按 (531,262) | 大号百分比实时更新，松手值发生变化才更新底部提示，点按示例约 80% |
| (600,185) 切换开关 | 同时变更开关位置、颜色与「已开启」「已关闭」文字 |
| (360,368) 选择人声 | 中间项高亮，重复点同一选项不重复提交 |
| (250,546) 选择周末电影 | 音量、开关和音效同时回填，底部只保留预设提示 |
| (590,650) 打开确认弹窗 | 背景点击被挡住，(215,485) 取消保留原设置，(490,485) 确认恢复 35%、开启、音乐 |
| (76,650) 返回 | 退出并停止前台观察；重新进入恢复默认值 |

## 独立安装

设备端用 `python terminal/tools/install_app.py terminal/examples/controls-demo` 安装。旧固件显示升级提示。没有 NAS 数据时两条本地预设仍可点选。浏览器使用合成数据，标记为模拟。

要验证 NAS，在服务所属用户的 `~/.config/metalio/apps/controls-demo.json` 写入 `{"PROFILE":"normal"}`，目录权限 0700，文件权限 0600。也可选 `quiet`。先按[单应用发布](../../../docs/app-deploy.md)确认服务已升级。执行下列命令，最后一条仅在要撤销演示数据源时使用。

```sh
python3 -B daemon/app_deploy.py install terminal/examples/controls-demo --host user@nas
python3 -B daemon/app_deploy.py status controls-demo --host user@nas
# 修改 PROFILE 后验证配置热加载
python3 -B daemon/app_deploy.py reload controls-demo --host user@nas
python3 -B daemon/app_deploy.py remove controls-demo --host user@nas
```

应用每 15 秒读取一次 `presets`，成功时右上角显示「NAS 演示预设」。`normal` 与 `quiet` 下的两条预设分别是 28% / 67% 和 16% / 42%。更新只替换两行预设，保留当前手动设置。网络失败不覆盖已显示的行，首次离线用本地预设。脚本仅演示数据来源，真实私有字段不得出现在页面或采集返回中。见[公共控件](../../runtime/README.md)。
