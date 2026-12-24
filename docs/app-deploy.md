# M8.8 单应用采集器发布

此工具只更新 NAS 上一个受信任应用的只读采集器。Lua 包使用原设备安装工具独立更新。单应用操作不会重启主服务、修改设备配对、刷新其他采集器的缓存或清空会话。不会注册动作、改动 ACP 和语音服务，也不会替换系统级 `nas.status`。`home-lights` 由现有动作适配器保留。

## 从已有服务升级

旧版服务继续接受原设备协议。独立发布需要先更新一次主服务。按原有流程检查队列和应用，选择空闲时段再运行 `python3 -B daemon/update.py user@nas`。这次全量更新会重启主服务。首次安装则直接使用包含新模块的安装工具。旧主机缺少接收工具或不认识本地控制命令时，单应用操作会失败，不会自动运行全量更新。

主服务与单应用工具共用本机配置目录上的写锁。独立版本保存在 `~/.local/share/metalio/collectors/`，与整包升级替换的 `~/.local/lib/metalio/` 分开。每次启动先加载内置采集器，再加载独立版本。同名独立源优先，整包升级不会移除它。切换回内置后采用当时安装的内置版本。升级前请保留独立版本目录和配置目录下的私有文件。退回不支持此功能的旧守护进程时它将只识别内置版本。

## 操作

请从仓库根执行。这里使用仓库内的合成演示，示例每行都是独立操作。

```sh
python3 -B daemon/app_deploy.py status query-demo --host user@nas
python3 -B daemon/app_deploy.py install terminal/examples/query-demo --host user@nas
# 在修改并检查本地采集器后再执行更新
python3 -B daemon/app_deploy.py update terminal/examples/query-demo --host user@nas
python3 -B daemon/app_deploy.py rollback query-demo --host user@nas
python3 -B daemon/app_deploy.py remove query-demo --host user@nas
```

也可由 NAS 服务所属用户执行 `python3 -I -B ~/.local/lib/metalio/app_deploy.py status query-demo --local`。本机安装和更新时传入本机应用目录。SSH 客户端使用已配置的身份，命令和应用数据通过标准输入转交。接收程序使用同一用户的 Unix 套接字，设备端和 LAN 协议没有发布操作。

| 操作 | 行为 |
| --- | --- |
| `install <目录>` | 首装或替换同名独立版本。目录名必须与清单 ID 中 `io.metalio.` 后的 slug 相同 |
| `update <目录>` | 更新已经注册的源。未注册时返回 `missing` |
| `reload <slug>` | 重新读取当前版本和私有配置，重新预检，仅重置该源的缓存与游标 |
| `status <slug>` | 返回 `active` 和 `previous`。独立版用包内容摘要标识，内置为 `builtin`，未注册为 `absent`。上版位置 `builtin` 也可表示没有内置版本的初始状态 |
| `rollback <slug>` | 切换到上一个不同内容的版本，允许再切回。首次安装后回退会恢复同名内置源，无内置源时注销。`no_previous` 表示没有回退记录 |
| `remove <slug>` | 解除独立覆盖、清除回退指针。无同名内置源时恢复未注册状态。保留历史文件和私有配置 |

状态为 `ok` 时命令退出码为零。`busy` 表示有发布或整包升级正在进行。`unavailable` 时请检查应用脚本、私有配置、权限、依赖和输出契约。CLI 不输出实际采集值、脚本错误内容或私有配置。连接在切换时中断可能丢失确认，请先查 `status`，特别是回退操作不要盲目重复。

## 配置私有字段

原有应用不需要声明配置。需要配置时，清单在 `collector` 下列出必填键名，示例使用非敏感的城市名和温度单位。

```json
{"ttl_s":60,"config":["CITY","UNIT"]}
```

在 NAS 上以服务所属用户准备 `~/.config/metalio/apps/<slug>.json`，例如 `weather-demo.json`。配置根目录和 `apps` 目录权限均为 0700，文件 0600，不接受符号链接和多重硬链接。用私有编辑器建立文件，采用同目录临时文件和原子替换可避免半写入。不要将真实配置加入应用包、仓库、命令参数或日志。

```json
{"CITY":"示例市","UNIT":"C"}
```

只接受严格匹配的 JSON 对象，最多 16 个唯一键，格式为 `[A-Z][A-Z0-9_]{0,31}`。值为 1 到 4096 字节的 UTF-8 字符串，不能含 NUL，文件上限 16 KiB。概览和查询脚本用 `os.environ['METALIO_APP_CITY']` 和 `os.environ['METALIO_APP_UNIT']` 读取。字段只注入该应用的两个子进程，不修改全局环境，也没有 Lua 读取接口。现有 smart-home 保留原有 HA 环境文件约定。修改按应用配置文件后执行 `reload`，例如 `python3 -B daemon/app_deploy.py reload weather-demo --host user@nas`。

配置文件独立于代码版本。回退时旧版也使用磁盘上的当前配置。若变更了必填字段，应为回退保留相匹配的配置。无效配置不会替换正在运行的源，但重启时有问题的独立源会暂停注册。修复文件后可执行 `reload` 恢复。配置文件仍由服务用户持有，卸载不会删除它。

**仅发布已审查的代码。** 脚本以同一 NAS 用户运行，环境变量分发不提供操作系统级文件隔离。采集器输出属于配对应用可读数据，不得将凭据、私有文件或原始环境写入返回对象。部署工具只投递固定脚本、schema 和清单的采集器字段，不投递本地目录里的其他文件。Lua、图标和模拟夹具的变更不会改变采集器版本。

## 失败边界和验证

单文件限 128 KiB，编码后整包限 512 KiB。脚本仅允许 `collect.py` 及声明查询时的 `query.py`，随包携带匹配的 schema。每次切换前在服务上下文执行真实脚本，各最多 12 秒，校验概览、完整查询快照及每行装入设备响应的能力。预检只适合无副作用的读取。成功后原子替换该应用的版本指针并切换内存中的采集器。已发出的请求可用旧快照完成，新请求进入新版本；设备收到 `stale_cursor` 后应从首页重新读取。历史版本保留在内容摘要目录内，不会在请求进行中被删除。无效上传可能留下未启用的版本目录，长期使用时应监控空间。

在 WSL 的仓库根运行以下隔离测试，不需要实际 NAS、配对密钥或开发板。

```sh
(cd daemon && python3 -B -m unittest test_app_deploy test_queries test_metalio test_smart_home)
```
