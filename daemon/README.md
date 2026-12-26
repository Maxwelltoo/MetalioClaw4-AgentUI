# Metalio 单设备服务

面向 Linux、Python 3.11 和系统 `cryptography`。只绑定指定的本机 RFC1918 地址，使用 TCP 18793。只需一个 `default` 会话。守护进程不记录消息、样本、密钥或请求日志。用户服务丢弃标准输出和错误，systemd 自身仍会记录进程起停。

## 安装与设备配对

在仓库根用安装了 pyserial 的 Python 运行。要求已有 SSH 登录，IPv4 直连 NAS，插入唯一一台启用 USB 配对的 P4。安装脚本在 NAS 生成密钥并创建 `~/.local/bin/metalio`，拒绝覆盖既有安装。配对经 SSH 和 USB 传递，不写入桌面。开发临时密钥与常驻链路独立。板端 NVS 持久化不代表已启用 Flash 加密。

```sh
python terminal/tools/link_setup.py install user@host
python terminal/tools/link_setup.py pair user@host
```

退出桌面工具后即可正常使用。NAS 地址应固定，若变动需更新服务配置、重启并重新配对。停用时在 NAS 执行 `systemctl --user disable --now metalio.service`，接入 USB 后在桌面执行 `python terminal/tools/link_setup.py forget` 清除板端配置。丢失设备时停用服务并更换密钥后再启用。

## 独立更新采集器

已安装 M8.8 服务后，可用 `python3 -B daemon/app_deploy.py install terminal/examples/query-demo --host user@host` 单独发布只读源。配置键、受信任脚本范围、更新、重载、回退和移除见[单应用发布](../docs/app-deploy.md)。设备端 Lua 包使用原安装工具单独更新。

## Lua 约定

```lua
local t = require('terminal')
t.subscribe('nas.status')
t.request('nas.status', function(sample, err) end)
-- 每次只能有一条在途请求，后续调用应放在回调内或下一轮事件中。
-- t.request('rpc.system.uptime', function(result, err) end) -- result.seconds
-- t.request('session.send', 'hello', function(result, err) end)
-- t.request('session.recv', function(result, err) end) -- result.text
```

应用退出或替换自动撤销订阅。无订阅时每 15 秒只上报设备状态，息屏时暂停新请求。硬件数据来自最近的心跳。服务只接受受信任的单设备、单会话和固定操作，终端所有已获开发权限的脚本共享该身份。清单未实施分应用授权，禁止加载不可信脚本。无需启动桌面转发，避免旧的推送工具同时覆盖缓存。会话测试脚本 `terminal/tests/daemon_smoke.lua` 仅供空测试队列，先由 CLI 排队 `link-test`，脚本会回送运行时间，部署测试后恢复原应用。

## 运行约定

将 `metalio.py` 与仓库 `terminal/apps/nas-monitor/collect.py` 放入 `~/.local/lib/metalio/`，将 `metalio.service` 放入 `~/.config/systemd/user/`。服务用户需可直接读取指标。采集器无法访问 Docker 或 systemd 时，相应字段按缺失处理。

在权限 0700 的 `~/.config/metalio/` 下准备以下内容。

- `key` 是设备持有的同一份随机 32 字节原始密钥，无换行，当前用户所有，权限 0600。禁止提交到仓库。
- `address` 是本机用于监听的私网 IPv4 文本，不附端口。密钥或地址变更后重启服务。

```sh
systemctl --user daemon-reload
systemctl --user enable --now metalio.service
systemctl --user is-active metalio.service
```

用户管理器必须处于运行状态。无登录常驻取决于主机的 linger 设置。手动前台运行使用 `/usr/bin/python3 ~/.local/lib/metalio/metalio.py serve`。同一时间仅运行一个实例。

## 可选的智能家居只读数据

首次安装不启用智能家居。已有主机使用新版用户单元加载私有 `homeassistant.env`，通过更新程序注册采集器。准备步骤、限制和合成测试见[智能家居基础版](../terminal/apps/smart-home/README.md)。家居子进程只向固定模板接口发起读取请求。不要将实际配置、家庭清单或真实响应放入仓库。

## 同用户 CLI

```sh
metalio() { /usr/bin/python3 "$HOME/.local/lib/metalio/metalio.py" "$@"; }
metalio status
metalio device.info
metalio battery.read
metalio session.recv
metalio session.send '收到'
metalio session.send  # 从标准输入读一行，避免把正文放入进程参数
```

输出为单行 JSON。`status` 含 `online`、`age_s`、`inbox`、`outbox`。45 秒没有有效请求即离线。`device.info` 返回 `width`、`height`，`battery.read` 返回 `level`、`charging`。离线读取会标为 `unavailable`，数据可能是最后一次上报。`session.recv` 取出设备消息，空队列返回 `empty`。`session.send` 排队等待设备轮询。`tilt.read` 返回最近的传感器轴重力估计，`magnetic.read` 返回未校准的 QMC6309 传感器轴读数（0.1 µT，无法得到航向）。默认 `--session default`。`ok` 和 `empty` 退出码为 0，其他状态非零。内容仅驻留内存，两个 FIFO 各 16 条，每条 1 至 128 UTF-8 字节且不含 NUL。重启会清空。取出即消费，无送达确认，断线时消息可能丢失，发送重试可能重复。

Unix socket 位于 `$XDG_RUNTIME_DIR/metalio/control.sock`，未设置环境变量时使用 `/run/user/$UID/metalio/control.sock`。目录 0700、socket 0600，服务用 `SO_PEERCRED` 校验 UID。每次连接接受一行不超过 1024 字节的 JSON，字段 `op`、可选 `session` 和发送用 `text`。

## 固定帧 v1

每连接一次请求。服务端先发 16 字节随机 challenge。请求和响应各含 12 字节新随机 nonce、144 字节 AES-256-GCM 密文及 16 字节 tag。请求 AAD 是 challenge，响应 AAD 为 challenge 拼接请求 nonce。认证失败断开，认证通过但格式错误返回 denied。所有多字节整数均大端，未用字节必须填零。

请求头为 `BBBBHHB`，依次是版本 1、操作码、电量百分比或 255、充电标志、宽、高、长度。响应头 `BBBB` 表示版本、操作码、状态、长度。状态依次为 0 ok、1 unavailable、2 denied、3 empty、4 busy。

| 操作码 | 请求正文 | 成功响应 |
|---|---|---|
| 0 | 空 | 空 |
| 1 | 空 | 旧版 nas_feed 21 字节样本 |
| 2 | 空 | Linux CLOCK_BOOTTIME 秒数 BE32 |
| 3 | 短文本 | 空 |
| 4 | 空 | CLI 排队的短文本 |
| 11 | `flags u8, session u8, x/y/z int16`（mg，大端） | 空或票据、kind、秒数 |
| 12 | 票据、kind、结果、大小、倾角与三轴；成功磁场可附三轴 | 4 字节确认值 |

操作码 11 由解锁设备主动轮询。flags bit0/bit1 分别声明相机/录音允许自动执行，bit2 表示倾角有效，bit3 表示磁力计可用；session 在锁屏、重配对或断网后更换，服务端会丢弃跨 session 的排队任务。kind 1 是拍照、kind 2 是录音、kind 3 是按需磁场读取。拍照和录音需要设备按策略确认，服务端不替代确认；磁场读取不弹窗。服务端最多等待派发 8 秒，派发后磁场读取最多 6 秒，拍照和录音最多 45 秒。成功介质写入私有临时目录，自动清理；失败、取消、过期或设备断开不补采。

### 单设备姿态校准

主服务启动时读取 `~/.config/metalio/orientation.json`，由服务用户持有，权限 0600。每台板独立测量，`schema` 为 `sc7a20-qmc6309-v1`，`bias_mg`、`gain`、`magnetic_bias_uT` 为三轴数组，`field_uT` 为球面半径。缺失、无效或早于配对密钥的配置回退至原始传感器坐标。换板时移除旧配置，重新标定并重启主服务。停用时移走此配置并重启。

`tilt.read` 保留原始 `x_mg/y_mg/z_mg`。有配置时 `corrected_mg` 按右、上、屏幕向外排列，先减偏置再乘增益。`screen_inclination_deg` 从朝上 0° 到竖直 90°、朝下 180°。`pitch_deg` 和 `roll_deg` 沿用 atan2(-x,hypot(y,z))、atan2(y,z)，后者在接近奇异姿态时为空。`tilt_quality` 的 `single_sample` 表示缺少近期参照，`consistent`、`changed` 按同会话 10 秒内参考向量差是否超过 100 mg 区分，不能证明曝光时静止。模长偏离 1 g 超过 90 mg 时 `acceleration_suspect` 不给角度，超出 700–1300 mg 时不提供倾角样本。

### 整机诊断

`metalio health` 读取最近一次认证心跳携带的 128 字节数字样本，包含运行秒数、复位原因、ELF 摘要前八字节、内存余量及最大块、媒体阶段和电池净电流等。电流为正表示净充入。`age_s` 是 NAS 接收后的秒数，电池和媒体年龄以采样时刻为准。旧固件没有样本、息屏或断网超过 45 秒会返回 `unavailable`，普通媒体轮询不会刷新此时间。`metalio status` 独立判断在线状态。

设备在内存保留最近四个事件，NAS 按启动标识和序号去重，最多保留六条，重启服务后清空。事件覆盖启动、网络断开和恢复、媒体超时、相机和播放失败。链路恢复值为中断秒数，媒体超时值为轮询年龄，媒体失败值为任务类型。断电前未送达的事件可能丢失。无额外连接，不记录消息、音频、图像或地址。

### 声音和振动提醒

先升级 NAS，再升级设备。`metalio status` 的 `reminders_available` 为真时支持提醒。应用抽屉的应用配置提供独立的自动播放音频、自动振动开关，默认均关闭。关闭时需在设备确认，开启时可在倒计时内取消。锁屏不补播，唤醒监听或录音占用音频时可能返回 busy。失败或回执丢失时不要自动重放。

- `metalio audio.speak '喝水时间到了'` 或 MCP `audio_speak(text)` 使用 NAS 配置的语音合成服务，最多 300 字符。合成在设备确认之前执行，文本会发送给已配置的 TTS 提供方。
- `metalio audio.play alert.wav` 或 `metalio audio.play -` 从文件或标准输入读取，MCP `audio_play(audio_base64)` 接收 Base64 文件。输入最多 4 MiB，使用系统 ffmpeg 转为 16 kHz 单声道 16 位 PCM，单次最多 30 秒。遵循设备当前音量。
- `metalio motor.vibrate --ms 300` 或 MCP `motor_vibrate(ms)` 请求 50～2000 ms 中档脉冲，默认 300 ms。成功表示已提交给输出驱动，`duration_ms` 为请求时长，无法确认物理响度或触感。

安装的 `metalio` 使用 `/usr/bin/python3 -I`，忽略 Python 环境变量和用户包目录，依赖系统安装的 cryptography。CLI 和 MCP 使用快门时的加速度为照片转正，返回 `rotation_applied_deg`（顺时针 0、90、180、270）和 `rotation_status`（upright、rotated、uncertain、fallback）。侧立时宽高互换。接近平放、对角线或读数异常时保留原图。旋转使用 `/usr/bin/ffmpeg` 重新编码，失败或超过 512 KiB 保留原图。两种客户端都返回处理后的文件大小，MCP 内嵌照片与文件一致。直接调用 Unix socket 保留原始照片。

`camera.capture` 和 `magnetic.read` 的 `orientation` 使用设备随结果发来的快照。缺磁场仍可返回倾角，缺加速度不回填旧姿态。`accel_calibrated` 仅表示六面校正，整体 `calibrated` 仍为 false。`magnetic_strength_uT` 保留原始模长，`debiased_strength_uT` 仅用于干扰检查，偏离参考值超过 20% 标记 `field_anomaly`。无异常也不能验证磁北，航向和偏航均为空。屏幕姿态不能直接解释为相机光轴。

仅操作码 1 触发采集。成功缓存 10 秒，故障退避 2 秒，并发采集返回 busy，首次请求最长等待采集约 9 秒。客户端建议读取超时至少 12 秒。最多 8 个 TCP 和 4 个本地并发请求，超限断开。设备无法指定命令、文件或采集参数。

## 卡片 CLI 与事件

```sh
metalio cards validate terminal/examples/a2ui/demo.json
metalio cards publish audio-demo terminal/examples/a2ui/demo.json --ttl 3600
metalio cards list
metalio cards events --card audio-demo
metalio cards remove audio-demo
```

发布输入会先投影和校验 A2UI 子集，SQLite 卡库位于 `~/.local/share/metalio/cards.sqlite3`，目录权限 0700、数据库权限 0600。`--ttl 0` 表示永久卡片，其他值为秒数。`action.cards` 只接受当前 revision、全局行号和值，prepare 结果必须由板端确认后才写入本地事件；事件不执行外部命令或智能家居动作。旧 `cards.json` 保留给 cards 应用的 `data.cards` 回退路径，新卡库与旧快照分开存放。

同一名字、相同投影和相同 TTL 再发布时，已确认值和版本保持不变，过期时间重新计算。修改投影或 TTL 会重置整张卡。TTL 最长 31536000 秒。删除或过期后历史事件仍保留。卡片应用在前台每 15 秒检查一次，最后一张动态卡退出后重新读取原有快照。

`metalio cards events --after 0 --limit 50 --card audio-demo` 按 ID 升序返回事件，读取不会消费。每次最多 100 条。处理成功后保存最后一条 `id`，下次用它作为 `--after`，各卡独立读取时分别保存游标。`revision` 是提交前的版本，`row` 是从 1 开始的全卡行号，`component`、`action`、`value` 是控件、事件名和确认值。`created_at` 使用 Unix 秒。读取方应按事件 ID 去重。旧会话 FIFO 保持原有行为。

## 本地测试

在此目录运行 `/usr/bin/python3 -B -m unittest -v` 和 `systemd-analyze --user verify ./metalio.service`。测试使用回环 TCP、测试用临时目录、私有 Unix socket、临时随机测试密钥和合成样本，不访问真实设备或采集真实主机数据。
