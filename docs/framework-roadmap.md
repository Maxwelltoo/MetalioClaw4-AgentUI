# 动态数据与控制通道验收记录

## 已实现

- [结构化数据契约](structured-data-contract.md)规定单帧最多 3072 字节、160 个节点、6 层。采集器省略缺失值，设备按数组长度复用控件。
- [NAS 状态](../terminal/apps/nas-monitor/README.md)按容器展示名称和状态。超过 24 项时提示加载数与总数。未取得 Docker 数据时显示不可用。
- [Magpie 用量](../terminal/apps/magpie/README.md)读取 `accounts --json`。账号使用服务类型及顺序编号，同一快照内可区分。窗口显示已用比例，未知类型按序编号。
- [灯光示例](../terminal/examples/smart-home/README.md)读取独立白名单快照，只在用户确认后提交指定灯的目标状态。首次安装与服务更新共用打包清单。灯光适配器默认关闭。
- [动作协议](action-channel-design.md)通过 Package v2 声明同名动作，旧包默认拒绝。NAS 负责固定路由、参数校验、确认码、并发限制及超时。权限依赖受信任的安装来源和已配对设备。

## 验证范围

真实 NAS 只读采样已逐项核对容器数量和订阅数量，两个快照通过 schema 和 `sources.pack`。测试库仅保留合成数据。原生 `terminal/tests/native.sh` 验证页面启动、翻页、取消、确认和状态回读。`terminal/tests/catalog.sh` 验证安装器真实输出、冷启动和降级。daemon 目录运行 `python3 -B -m unittest`，其中 `test_home_actions` 使用回环模拟服务验证白名单读取、开关、并发重放与超时。

## 后续验证与扩展

- 在目标环境核对 Home Assistant 连接配置和白名单，再做实机只读回归。现有模拟测试不代表现场设备已执行操作。
- 当前翻页范围是单次快照。超出消息预算的实体集合需要带快照版本的服务端分页。后续可抽取共用列表控件。
- 采集器注册表在服务启动时加载。热加载、通用目标配置界面、Lua 标准库扩展及更强的独立用户确认仍属后续工作。
