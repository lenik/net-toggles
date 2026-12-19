# net-toggles

`net-toggles` 是一组基于 Python + Meson 的网络开关小工具。
当前提供 **`routetoggle`**：用 ncurses TUI 启用/禁用路由表条目。

## 仓库布局

- `src/` - Python 源码（`routetoggle.py` 与辅助模块 `commons.py`）
- `tests/` - Python 单元测试（`unittest`）
- `debian/` - Debian 打包元数据
- `po/` - gettext 消息目录
- `man/` - AsciiDoc 手册页源文件（`man/*.adoc`）
- `meson.build` - 安装、测试与辅助目标

## `routetoggle`

逐条开关内核 IP 路由表中的路由。路由表本身无法“禁用”某条路由，只能删除；
因此被禁用的条目会暂存到掩码文件（默认 `/etc/route.mask`），重新启用时再
通过 `route add` 写回。

```bash
sudo routetoggle [选项]...
```

传给 `route`(8) / 后端的选项：

- `-n`, `--numeric` — 显示数字地址
- `-e`, `--extend` — netstat 风格显示（`-e`；两次 → `-ee`）
- `-F`, `--fib` — FIB 路由表（默认）
- `-C`, `--cache` — 路由缓存
- `-4`, `-6`, `-A inet|inet6` — 选择 IPv4 或 IPv6 路由表
- `-b`, `--backend auto|route|ip` — 选择 `route`(8) 或 `ip-route`(8) 后端
- `-t`, `--table TABLE` — 指定路由表名称或编号（使用 `ip` 后端）
- `-m`, `--mask-file FILE` — 掩码文件路径（默认 `/etc/route.mask`）

非交互 CLI 子命令：`list` / `status`、`disable TARGET`、`enable TARGET`、`apply`（开机持久化可启用 `systemd/routetoggle-mask.service`）。

TUI 按键（尽量贴近 less/top）：

- `↑`/`↓` 或 `j`/`k` 移动；`g`/`G` 首/末行；`b`/`f` 翻页
- `Space`/`Enter` 切换（禁用后尽量保持原位置）
- `m` 改 metric；`/` 点分↔CIDR 显示；`[`/`]` 左右移动前缀长度
- `s` 过滤；`o`/`O` 切换/反转排序；`a` 添加；`e` 编辑网关/网卡；`d` 删除
- `r` 刷新；`q` 退出

## 其他工具

- `iftoggle [-m FILE] [list|enable IF|disable IF|apply]` — 通过 `ip link` 开关网卡（默认掩码 `/etc/if.mask`）。
- `hoststoggle [-f FILE] [list|enable PAT|disable PAT]` — 通过 `#disabled ` 原地开关 `/etc/hosts` 条目。

## 构建与测试

### 构建依赖（Debian 示例）

```bash
sudo apt install meson ninja-build python3 gettext asciidoctor
```

运行时需要 **net-tools** 提供的 `route`（修改路由通常还需要 root）。

### 配置与构建

使用绝对构建目录 `/build`：

```bash
meson setup /build
ninja -C /build
```

### 运行测试

```bash
meson test -C /build
```

Meson 会对 `tests/test_*.py` 执行 `python3 -m unittest discover`。

## 国际化（gettext）

`routetoggle` 使用 `po/` 下的 gettext 翻译文件（`*.po` 与生成的 `.mo` 文件）。

建议 `po/LINGUAS` 至少覆盖：**ar bn de es fr hi id it ja ko pt ru sv ta te th
tr ur vi zh_CN zh_TW**（英文为 msgid 源；`zh-cn`/`zh-tw` 对应 `zh_CN`/`zh_TW`）。

- 安装后的运行时从系统 locale 目录加载翻译。
- 开发态运行（`/build/routetoggle`）若存在 `/build/po`，会优先使用项目内翻译资源。

### 同步翻译目录

用 `posync` 根据当前源码字符串更新目录：

```bash
ninja -C /build posync
```

`posync` 会：

- 按 `po/LINGUAS` 为各语言补齐缺失消息
- 删除源码中已不再使用的过时消息

### 构建翻译文件

```bash
ninja -C /build
```

### 快速本地化测试

开发环境中建议用 `LANGUAGE=<lang>` 以便稳定选择 gettext 语言：

```bash
LANGUAGE=ja /build/routetoggle -h
LANGUAGE=zh_CN /build/routetoggle -h
```

`LANG=<lang>.<encoding>` 取决于系统是否已生成该 locale。

## 安装 / 符号链接辅助

正常安装：

```bash
meson install -C /build
```

调试用符号链接（在已配置的 prefix 下）：

```bash
ninja -C /build install-symlinks
ninja -C /build uninstall-symlinks
```

## Debian 包

```bash
dpkg-buildpackage -us -uc
```

## 许可证

Copyright (C) 2026 Lenik <net-toggles@bodz.net>

采用 **AGPL-3.0-or-later** 许可。  
本项目明确反对 AI 剥削与 AI 霸权，并拒绝无脑 MIT 式许可证和政治愚蠢的
BSD 式许可证。  
完整文本与补充条款见 `LICENSE`。
