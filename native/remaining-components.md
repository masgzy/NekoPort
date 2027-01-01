# 未完成组件：固定配方审核与下一步门槛

**这是实现计划，不是已实现/已编译/真机通过清单。** 固定官方 Termux commit
`c4325fc626f8ebf36f2ae1d6265fcc7f4e884645`。未审核完的依赖不能直接加入 allowlist；
保留三处目标仓库下载拒绝（包括循环 fallback）、candidate、空生产可信根和首次整体安装边界。

## 用户已确认的产品选择（2027-01-01）

- PHP 使用“常用网站组合”：FPM + CLI + mysqlnd/MySQL、GD、sodium 和常用核心扩展；
  本变体不包含 mod_php、LDAP、PostgreSQL。后续仍须精确列出扩展清单、对应 ini/so 和依赖，
  不能将选择简化误写成已经实现或编译通过。
- PHP/MariaDB 所需 shell 和外部命令一并从源码构建，作为显式 runtime support roots；
  不默默依赖 Android 系统 toybox 或 Termux 已装 Essential。新增配方与固定源码来源仍须审核。
- 继续仅首次隔离安装新数据目录，不升级/迁移现有用户数据库，不顺手更改认证策略。

## 根配方与子包映射

| 组件 | 源目录 | 上游版本 | 完整 Debian 包版本 | 原始 source 依赖数（不含根） |
|---|---|---|---|---:|
| Apache | apache2 | 2.4.72 | 1:2.4.72-1 | 18 |
| PHP-FPM | php | 8.5.14 | 8.5.14-2 | 100 |
| MariaDB | mariadb | 13.1.2 | 2:13.1.2-2 | 28 |

这些计数来自固定源码 `scripts/buildorder.py`，四 ABI 分别执行且一致，
不是实际目标 runtime 包数，也不说明隐藏下载/循环一定可构建。

- [Apache 配方](https://github.com/termux/termux-packages/tree/c4325fc626f8ebf36f2ae1d6265fcc7f4e884645/packages/apache2)：
  `https://downloads.apache.org/httpd/httpd-2.4.72.tar.bz2`，SHA-256
  `da1f6afbe82a8f4425a0b1990c7faf1f8dc0432e12ed540680c6d9054ec37051`。
- [PHP 配方](https://github.com/termux/termux-packages/tree/c4325fc626f8ebf36f2ae1d6265fcc7f4e884645/packages/php)：
  `https://github.com/php/php-src/archive/refs/tags/php-8.5.14.tar.gz`，SHA-256
  `d0adc061d393462c185bdea1cb597ae96670b7e18bb4968da0d7be0910fd8292`。
- [MariaDB 配方](https://github.com/termux/termux-packages/tree/c4325fc626f8ebf36f2ae1d6265fcc7f4e884645/packages/mariadb)：
  `https://mirror.mariadb.org/mariadb-13.1.2/source/mariadb-13.1.2.tar.gz`，SHA-256
  `097bf3b7692ebbe8106a854af4ada1f4ecb0759c93ebd946b536fe9ef78eaa7a`。

以上 SHA 是配方声明，不是本轮另行下载重算。当前已读 PHP/MariaDB 根目录全部补丁，
但没有宣称 PHP 原 100 依赖的全部补丁都已完成审核。

## Apache：下一无需裁减功能的增量

19 个 source（含根）：apache2、apr、apr-util、util-linux、libandroid-posix-semaphore、
libandroid-support、libcrypt、libexpat、libiconv、libnghttp2、openssl、openssl3、
ca-certificates、pcre2、zlib、libandroid-glob、libcap-ng、ncurses、readline。

预计 runtime target 是前 15 项，但 **util-linux 换成其子包 libuuid**；实际以本次自编
deb control 的 Depends/Pre-Depends 严格核验，不能整包复制 util-linux。
source→target 必须独立建模；source offer 不能去不存在的 `packages/libuuid` 静默归档空集。
ncurses 还 source kitty/alacritty/foot 的配方元数据取 terminfo 原始源码；应一并归档这三份
build 文件与额外来源信息，不是构建它们的 GUI。readline 六个补丁也有各自固定校验。

命令仅 `bin/httpd`，不能用 `bin/apache2`。必须收真实 `libexec/apache2/mod_*.so` 并验证
ELF/NEEDED；不能装 `libdummy-*.so`。App 生成配置所需 15 个模块逐个断言：
mpm_worker、authz_core、authz_host、unixd、log_config、mime、dir、autoindex、headers、
setenvif、filter、reqtimeout、proxy、proxy_fcgi、rewrite。保留 mime.types 与明确配置；
不收 suexec/apxs/apachectl/CGI，不增加 setuid 或 shell 运行依赖。

保留 epoch 的真实版本用于 control/catalog/DebianVersion；另用确定性无碰撞安全 slug
生成制品 ID/URL，不能把 `:` 直接拼入 identifier，更不能去掉真实 epoch 或放宽 URL 校验。

## PHP-FPM：落实已确认范围，不能无声砍其他扩展

- source root 为 `php`，target root 为 `php-fpm`；子包严格依赖同版本父包 php。
  mysqli/PDO MySQL 内置 mysqlnd，不需为了编译 PHP 加入 MariaDB server。
- 原配方会同时编译 mod_php 和 GD/LDAP/PGSQL/sodium 等共享扩展，source 图并不等于
  FPM 的最小 runtime 图。这些共享扩展又拆成独立可选子包，不能假设装 php-fpm 就全有。
- 按已确认范围，设计可追踪的 FPM 变体移除 Apache 第二轮及 LDAP/PGSQL 构建与子包，
  把 GD/sodium 作为显式 runtime roots；不能私自再删除 GD/HEIF/AVIF 能力换小闭包。
- PHPRC 不替代 PHP_INI_SCAN_DIR；每个选中的 ini 必须与实际 so 及依赖匹配。
  普通 lib/php 与 lib/php-apache 不能混用；OPcache 的编译 tmp 目录必须创建。
- PHP shell API 补丁依赖固定 prefix 的 `bin/sh`，需要显式源码支持工具根或经过设备核验的
  平台契约，不能仅因 MariaDB 可 fallback 到 system sh 就当 PHP shell 也已解决。

## MariaDB：新数据目录及显式支持工具

- 本阶段继续仅首次隔离安装，不尝试升级用户现有 datadir、不自动迁移或改变 auth/密码标记。
- 除 mariadbd 和 mariadb-install-db，还需要 mariadb 客户端、my_print_defaults、resolveip。
  当前 `--skip-name-resolve` 并不会取消初始化脚本的 resolveip 检查，不能静默改成 `--force`。
- 安装脚本依赖 POSIX sh、dirname、sed、uname、cat、mkdir、chmod；按用户选择源码构建支持工具，
  不能继承构建机 PATH、Android toybox 或未安装的 Termux Essential 假设。
- 真实布局为 `share/mariadb` 和 `lib/mysql/plugin`。完整保留 SQL 初始化集、charset、errmsg
  和 dlopen 插件；即便跳过 test-db 也会先检查 test SQL 存在。不能只打包两个可执行文件。
- bin 安装脚本与 ELF 按角色验证，脚本解释器/外部命令合同不能由 DT_NEEDED 替代。
  不执行 deb postinst，不打包运行数据目录。

## 可保持功能的构建依赖裁剪，需要完整补丁及再审核

libxml2 可研究同步关闭 docs/python/history/readline 并调整 BUILD_DEPENDS、子包、host doxygen
和安装目录；GD 的 HEIF/AVIF 可研究只关 GUI、示例、tests/docs/apps，保留编解码。
不能仅改一个 flag 就声称整个 source 图已裁减。libavif 的 libyuv FetchContent 固定 commit、
libicu LICENSE 额外 curl、coreutils 的 git-tag/SKIP_CHECKSUM 来源等必须逐项补充取证。

验收仍须逐组件：全配方及本地产品补丁审核 → 四 ABI source 图 → 源码实编 → 实际 target
闭包/来源与许可证 → 严格链接/角色/ELF/USTAR/负测 → 真实 Kotlin consumer → 独立真机功能。
编译成功、静态 16KiB 或版本较新都不能代替生命周期/设备认证。
