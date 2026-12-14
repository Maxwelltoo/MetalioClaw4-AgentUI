# AgentUI 系统键盘与 LVGL 9.3 K26

普通文本框默认英文，点键盘左上角「英 / 中」切到中文。小写字母按单音节输入，`v` 代表 `ü`。点候选字替换光标前的拼音，左右箭头翻页。无整句联想、用户记忆或联网请求。切换语言、按标点、移动光标、收起键盘或切换输入框会结束组字，已写入的字母保留。密码、指定允许字符的文本框和初始为数字或地址的键盘跳过拼音。输入最多六个拼音字母，后续字母另起音节。选字前核对当前位置和原文，空白候选不可选。模型响应、应用私有文本和 Lua 都不参与选字。

普通编辑框使用原有 `Keyboard::Show`。`LV_USE_IME_PINYIN=1`，`LV_IME_PINYIN_USE_K9_MODE=0`，`LV_IME_PINYIN_CAND_TEXT_NUM=6`，可保留默认字典配置。首次初始化时将 K26 字典切到本地生成的简体表。保持 `OverlayFor` 与 `ClickKey` API 以及 720×320 的顶层画布。开发测试坐标如下，坐标使用 720×720 屏幕的原点。

| 操作 | 位置 |
|---|---|
| 切换中英 | 55,429 |
| 上一页、第一候选、下一页 | 147,429、223,429、677,429 |
| 输入 ni 后选「你」 | 446,631 → 538,533 → 223,429 |
| 输入 hao 后选「好」 | 446,582 → 147,582 → 605,533 → 223,429 |
| 退格、确认 | 655,484、650,680 |

LVGL 9.3 的 IME 析构会删除绑定的键盘及候选矩阵，因此只在系统键盘生命周期内构造一次。9.3 没有公开的组字重置 API，`ResetPinyin` 访问私有字段。`KeyPressedCallback` 排在 IME 处理器前，阻止 `123`、大写和其他非组字输入触发 K9 或错误字典索引。升级 LVGL 时需复核回调次序和私有结构。

## 离线生成与验证

构建直接包含 [pinyin.generated.inc](pinyin.generated.inc)，不需要安装 ICU。重新生成需 Python 3.10+ 和 ICU 74.2 的 `uconv`。从此目录运行 `python3 generate_pinyin.py`，用 `python3 generate_pinyin.py --check` 复核。Python `gb2312` 编解码器枚举 GB 2312 一级汉字的 16 至 55 区，跳过末尾五个空位。通过 [ICU 74.2](https://github.com/unicode-org/icu/tree/release-74-2) 的 `Han-Latin` 转写每个独立字符，去声调，补少量常用多音字并按手工偏好排序，其余保留区位顺序。共 3,755 个字、397 个拼音键，不保证收齐多音字，实际显示还依赖系统字形。未引入第三方词频库。

使用 `bash test_pinyin.sh` 或 `bash test_pinyin.sh /absolute/path/to/libnative_lvgl.a`。复用运行时原生静态库，单独编译 LVGL 9.3 的 K26 对象。测试创建实际 LVGL 显示、文本框、系统键盘，使用相同的坐标点击接口，覆盖多次显示、切换、中文连续选字、退格、翻页、点空格位、光标移位、大小写和数字、限长、输入框删除、显示释放。桩替换硬件振动、字体、主题与缓存，不测试实机字形、截图性能或物理触摸。

## ICU 数据许可

[ICU 74.2 许可证](https://github.com/unicode-org/icu/blob/release-74-2/LICENSE) 中的 Unicode-3.0 声明随字典分发。发行固件请一并提供此声明。

```text
UNICODE LICENSE V3

COPYRIGHT AND PERMISSION NOTICE

Copyright © 2016-2023 Unicode, Inc.

NOTICE TO USER: Carefully read the following legal agreement. BY
DOWNLOADING, INSTALLING, COPYING OR OTHERWISE USING DATA FILES, AND/OR
SOFTWARE, YOU UNEQUIVOCALLY ACCEPT, AND AGREE TO BE BOUND BY, ALL OF THE
TERMS AND CONDITIONS OF THIS AGREEMENT. IF YOU DO NOT AGREE, DO NOT
DOWNLOAD, INSTALL, COPY, DISTRIBUTE OR USE THE DATA FILES OR SOFTWARE.

Permission is hereby granted, free of charge, to any person obtaining a
copy of data files and any associated documentation (the "Data Files") or
software and any associated documentation (the "Software") to deal in the
Data Files or Software without restriction, including without limitation
the rights to use, copy, modify, merge, publish, distribute, and/or sell
copies of the Data Files or Software, and to permit persons to whom the
Data Files or Software are furnished to do so, provided that either (a)
this copyright and permission notice appear with all copies of the Data
Files or Software, or (b) this copyright and permission notice appear in
associated Documentation.

THE DATA FILES AND SOFTWARE ARE PROVIDED "AS IS", WITHOUT WARRANTY OF ANY
KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT OF
THIRD PARTY RIGHTS. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR HOLDERS
INCLUDED IN THIS NOTICE BE LIABLE FOR ANY CLAIM, OR ANY SPECIAL INDIRECT
OR CONSEQUENTIAL DAMAGES, OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS
OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR
OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR
PERFORMANCE OF THE DATA FILES OR SOFTWARE.

Except as contained in this notice, the name of a copyright holder shall
not be used in advertising or otherwise to promote the sale, use or other
dealings in these Data Files or Software without prior written
authorization of the copyright holder.
```
