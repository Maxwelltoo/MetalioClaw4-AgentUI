# 智能家居 0.2.0 · M8.7 只读基础版

从应用抽屉进入后显示全部实体。每页最多四项，点击一项查看状态、房间、类型和上次状态变化时间。返回键回到原页。在「房间」里选择分区后可单独翻页，再返回查看全部。「刷新」重新请求当前列表的第一页。快照有效期 30 秒，期间刷新可能仍然使用同一份数据。游标过期或详情版本变化时保留房间并回首页，避免拼接两个快照。

当前只读，未声明动作能力。列表按 Home Assistant 实体计数，一个物理设备可能对应多项。支持灯光、开关、空调、风扇、窗帘以及温湿度、照度、二氧化碳、PM2.5 传感器。可用表示读取到了状态，已关闭的灯也可以是可用的。未设置区域的实体归入「未分区」。更新时间采用 UTC+8。旧固件会提示升级。

## 数据来源

NAS 上的固定模板只向 Home Assistant 的 `/api/template` 请求所需字段，不接受用户提供的模板。采集端将实体和区域 ID 映射为短 ID。`rooms` 提供房间名和数量，`devices` 提供显示字段，`detail` 通过同一 ID 补充变化时间。概览 `data.smart-home` 仅返回汇总数。传输和限额详见[只读查询](../../../docs/data-query.md)。

`HASS_SERVER` 与 `HASS_TOKEN` 来自 NAS 用户服务的私有 `~/.config/metalio/homeassistant.env`，权限 0600。只传给家居采集子进程。使用受信任的 HA 地址，优先 HTTPS。现有私网 IPv4 也支持 HTTP，链路为明文，限可信局域网。所有配对终端的受信任应用都可查询已投影字段。修改字段或类型范围时重新确认隐私边界。

初次安装未配置家居，默认跳过此采集器。已有服务需确认用户单元加载上述可选配置文件，模板见 [metalio.service](../../../daemon/metalio.service)。修改单元后运行 `systemctl --user daemon-reload`。使用 `python3 -B daemon/update.py user@host` 会在 NAS 预检现有采集器和家居视图，再备份并切换主服务。设备端用 `python terminal/tools/install_app.py smart-home` 安装。不要同时安装同 ID 的旧灯光示例。

## 合成验证

```sh
python3 -B terminal/tools/check_query.py terminal/apps/smart-home
python3 -B -m unittest discover -s daemon -p test_smart_home.py
(cd terminal/simulator && PLAYWRIGHT_BROWSERS_PATH="$PWD/browsers" node test.mjs --smart-home)
```

原生运行时开启 `TEST_QUERY_BRIDGE` 后，`query_bridge` 还会驱动此应用，验证分页、详情、过期重读及错误后刷新。合成夹具与实体名称无关。正式产品的控制、状态订阅、交互控件和布局后续另行规划。
