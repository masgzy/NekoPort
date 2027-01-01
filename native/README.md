# Native runtime 候选构建（分阶段扩展）

这不是 Termux bootstrap，也不安装 Termux APK、终端或包管理器。复用官方
Termux Android/Bionic 配方，在独立 App 的固定私有目录构建服务器和依赖。
**所有输出都是 unsigned candidate，不能直接作为正式目录安装；没有真机通过、
维护周期认证或可重现构建保证。** 当前已实编 lighttpd 双包名四 ABI、nginx 的 ci/aarch64；
Pure-FTPd、Apache 的 ci/aarch64 也已实编并通过离线消费端校验。PHP/MariaDB 仍在审核实现，
不代表已全部实现或验证。

真实输入、下载摘要、离线 consumer 校验和未验证边界分别记录在
`validation-lighttpd-matrix-20270101.md`、`validation-nginx-20270101.md`、`validation-pure-ftpd-20270101.md`、
[Apache 真实候选](validation-apache-20270101.md)；
32 位 Lighttpd 是 4KiB ELF 段，不能称四 ABI 均通过 16KiB。
测试分支署名改写的原/新 SHA 对应见 [历史映射](commit-identity-20270101.md)；
原 Actions/provenance 继续保留实际测试 SHA，不冒称新提交重新构建过。

## 固定输入与隔离边界

- 官方仓库固定 commit `c4325fc626f8ebf36f2ae1d6265fcc7f4e884645`；
  lighttpd `1.4.85-1`，上游 tarball SHA-256
  `18de51b393bac4a6827879e1a7ff377c169e414bae92cd245091d80fc2601d13`。
- nginx `1.31.11-1`，上游 SHA-256
  `70a9423c0adb82c6092ce2aed7b724c0fb5a50ca15749b1be36f5d76eb19915e`。
  此为固定上游配方的 mainline 候选，不冒称稳定/LTS 或已确认维护周期。
- Pure-FTPd `1.0.55`（配方 revision 默认为 0，真实包版本不加 `-0`），源码 SHA-256
  `a732d80ffd43826b39e6fee347ce3effc03f4add59a574a7eebd12dc520aaa27`。
  仅收 `pure-ftpd` / `pure-pw` 两个运行工具、明确配置、依赖库、TLS 与许可证；
  不带 Perl 控制脚本。该 nonroot 配方不提供 chroot 隔离，FTP 收发、PureDB、TLS
  仍需真机测试，不能由编译成功推断。
- Apache `1:2.4.72-1` 实际候选分开 19 个 source recipe 与 15 个 target 包，
  `libuuid` 映射到 `util-linux` 源；只收 httpd、真实模块、明确配置/数据和依赖。
  必需 15 模块与 mime.types 缺失或错误 ABI 拒绝。epoch 保留在版本元数据，
  安全制品名用 `e1-2.4.72-r1`，不放宽 catalog/URL 校验。
  ncurses 使用的三份 X11 terminfo 来源元数据另行归档，不是构建 GUI。
- PHP-FPM `8.5.14-2` 仅接入本地 producer 准备/打包与合同测试，**尚未启用原生 CI**。
  固定四 source roots、七 runtime roots 和十条命令；独立重放原 Git 对象与完整变体链，
  不接受调用方自报 after-hash 认证配方。PHP 各子包独立携带同源许可声明、保留
  字体/终端/DNS 配置及编译路径所需的 usr/tmp。现已接入三份额外固定源的持久化，
  并离线核验完整锁中的 271 份原 crate；[本轮额外源审计](validation-php-extra-sources-20270101.md)
  仍非完整 source offer。新发现 Rust 设置下载 Android target std，不能算 host
  例外；目标标准库源码构建、完整上游归档和静态 libsepol 重链接仍未验证。
- 两种 applicationId：`io.github.masgzy.nekoport`、`io.github.masgzy.nekoport.ci`。
  每个 ABI 使用独立 job 和全新容器，绝不混用两种产物/旧 prefix/构建标记。
- 四 ABI：`aarch64`、`arm`、`x86_64`、`i686`；Termux 工具链默认构建 API 24，
  **本产品支持要求 minSdk 26**（保守提高要求，不代表支持24/25）。仅支持 primary
  user 0 的固定 `/data/data/<applicationId>/files/runtime/usr`；实际私有目录与该路径
  的 canonical 结果必须一致，其他用户或无法匹配的存储／包名／目录变化必须拒绝，
  不能把二进制当可任意重定位文件，也未保证可采纳存储设备上的运行行为。
- `prepare.py` 在一次性 checkout 精确替换且仅替换两个 properties 默认值：
  `TERMUX_APP__PACKAGE_NAME` 与 `TERMUX__ROOTFS_SUBDIR="files/runtime"`。
  保留 `usr` merge 校验，让所有派生变量及旧别名保持一致。
  **不要仅 export 旧 `TERMUX_APP_PACKAGE` / `TERMUX_PREFIX`。**

## “源码构建”的准确范围

lighttpd 与其源码依赖使用该 commit 的完整配方/补丁，禁止从 Termux 仓库下载
目标预编译包。**唯一明确例外是固定 Android NDK r30 自带的
`libc++_shared.so`**：`lighttpd → libandroid-spawn → libc++`，官方 libc++ 配方
本来就是复制 NDK runtime，并非从 LLVM 源码重编译。NDK 来源、SHA-256、版本、
实际 builder image 及工具链证据会写入 provenance；不得把该例外藏在“全源码”文案中。
宿主构建工具、JDK/NDK、termux-elf-cleaner、Java keyutil 等仍可能是上游下载的
宿主工具，不等同于允许其他预编译 target dependency。

构建命令不带 `-I/-i/-s/-w`，显式 `TERMUX_INSTALL_DEPS=false`。prepare 注入的
guard 会拒绝目标 repo 读取、目标 deb 下载及循环依赖下载回退；未审查的新依赖
也会预检失败。不要通过删除 guard 或改 repo identity“修复”失败。失败只能产生
诊断 artifact，不能成为可用 runtime。

## 手工启动（此工作流从不响应 push/PR）

GitHub Actions 的 **Native runtime candidates (manual only)** 中选择 app/ABI。
`builder_digest` 必填：管理员自行从官方
`ghcr.io/termux/package-builder` 核实镜像并输入 `sha256:` 加 64 位小写十六进制。
这只是语法验证，不是可信发布者认证，不能盲信第三方给的 digest。
没有 `latest` 回退，也不会自动挑新镜像。官方脚本/NDK要求必须与输入镜像匹配。

新工作流尚未进入默认分支时，GitHub 不会登记其独立手动启动入口。无需合并即可
通过已有 **CI** 工作流选择测试分支，并显式填写 `native_builder_digest` 启动同一
候选工作流；`native_application` 和 `native_architecture` 默认 `ci` / `aarch64`，
均可显式选择 `all` 来构建两种包名 × 四 ABI 的独立矩阵，跳过 APK 构建、不传递任何 secrets。
`native_component`（独立工作流为 `component`）显式选择审核过的组件，默认 lighttpd。
当前仍是单组件完整依赖闭包候选，不能向已装 native runtime 增量混装另一组件。
该字段留空时仍是原来的 APK CI；push/PR 不会触发原生实编。

工作流只拥有 `contents: read`，仅上传 Actions artifacts，不 publish Release、
不写正式 catalog、不签名、不标 verified。候选 URL 仅是约定的未来发布位置，
并不证明 URL 已存在。镜像包含完整 Ubuntu/LLVM/JDK/SDK/NDK，源码构建会消耗
大量空间与时间；没有根据源码静态分析杜撰固定最低内存/硬盘需求。CI会记录
实际 checkout KiB（包含浅 `.git`，不等于所有上游源码/镜像/构建缓存）。

## 安全打包与人工推广

producer 从**本次新构建**的 `.deb` 控制字段解析 Depends 与 Pre-Depends，按实际
版本和架构构造完整目标包闭包；不联网补包，缺失、循环、未知语法/虚拟包、
同包多版本、路径或内容冲突均失败。控制脚本绝不执行；只读取 archive。
运行时只取 lighttpd ELF、共享库/模块、lighttpd 配置、TLS 配置/CA 和许可证，
不复制编译头文件、静态库、pkg-config、宿主/开发工具或整个 build prefix。

选中运行时的软/硬链接在内存安全解引用为普通文件；逃逸、循环、悬空目标
（尤其许可证）失败。未选中的开发文件不会随包分发，但选中依赖包内所有链接
也必须有合法目标；目录链接可解析到真实目录（含空目录），不会保留tar链接。
首轮[原生 CI](https://github.com/masgzy/NekoPort/actions/runs/53098916298)已编译成功，
但打包因官方 openssl3 的 `etc/tls-3/certs` 指向缺失的 `../tls/certs` 而失败：
CA Java keystore 拆成独立子包后，上游会删除空目录。产品配方精确补入零字节
`etc/tls/certs/.nekoport-empty-store`，保留目录，不改变 PEM CA bundle、不加入
Java 子包、不忽略悬空链接。仅该 marker 新增到运行时路径白名单；修改后的 CA
配方摘要写入 `patchedFilesSha256`，全文随 source-recipes 保留。
修复后的[第二轮原生 CI](https://github.com/masgzy/NekoPort/actions/runs/53101019681)
已完成 ci/aarch64 编译及候选打包；输入、摘要与离线检查边界见
[本轮验证记录](validation-20270101.md)。这不代表 release appId、其他 ABI 或真机已通过。
官方通用许可证链接可从同一固定 checkout 的 `termux-licenses/LICENSES`
补齐正文并记录哈希，不暗中从目标 repo 下载包。
tar.gz 根只有 `bundle.json` 和 `prefix/`，内部仅目录/普通文件，不含链接、
设备或可执行安装脚本。固定 baked prefix 必须精确匹配；检查 ELF ABI 与默认
`com.termux` 目录泄漏。这些是静态检查，不替代 Android loader、API、SELinux、
页大小、DT_NEEDED 或网络行为的真机测试。

artifact 内含候选 tar、完整摘要/压缩及展开字节数、`bundle.json`、
`catalog-fragment.json`、provenance、实际镜像信息、日志、工具链信息和
`source-recipes.tar.gz`（配方、补丁、本地源码、来源说明、已使用许可证）。
展开字节数仅是 prefix 下普通文件的逻辑字节总和，不含 bundle.json 或目录开销。
`recipeSha256` 是按排序路径、长度与内容计算的根组件完整配方目录摘要（PHP 为
变体前独立固定原件；最终变体另逐树记录并经原 Git 对象重放校验），
不是仅 build.sh 的摘要。manifest 的 packages.files 是 usr 相对路径
（如 `bin/lighttpd`）；仅 tar 路径添加 `prefix/`。归档强制 USTAR，长路径无法
表示时失败，不降级为 PAX/GNU 扩展格式。

`supportStatus=active` 是待人工验证的候选声明，**不能仅因 Termux 配方存在就
视为已确认上游维护**。旧组件 `supportUntil=null`，尚未提供生命周期认证。
PHP 8.5 的候选日期参考[官方支持表](https://www.php.net/supported-versions.php)，
active 截止 2027-12-31；这不是该固定补丁版本安全性或分发生命周期认证。
正式推广前必须补上可核查的上游维护证据、更新检查日期，并人工验证 release
App/user0 与目标 ABI：安装/升级/回滚、依赖加载、前台服务启停、监听隔离、
TLS、16KiB页等。确认后由独立流程生成单一有效 release、设置 verifiedAt 并
用离线私钥签正式 catalog。**不能直接签本次 candidate fragment 冒充已验证。**
旧运行时迁移、卸载保留数据库与 APK 的 Android 执行策略由 App 侧负责。

## 配方更新与离线单测

上游没有通用 `--version` 参数。版本更新必须审核并同步修改临时 checkout 的
配方 version/revision/srcurl/source SHA、补丁和依赖闭包，更新固定 commit/
recipes 与测试，再重做维护及真机验证；不能简单 export 版本变量或跳过摘要。

```sh
python3 -m unittest discover -s scripts/native -p 'test_native.py' -v
```

需要 Python 3.10+ 和 `dpkg --compare-versions`；PHP Cargo 源码收集器另明确要求
Python 3.11+ 的 stdlib tomllib，不做弱解析降级。fixture 测试不访问网络、不需要
Docker/NDK，不会执行 native 程序。本机未执行 native 编译；远程第二轮
ci/aarch64 已取得真实候选包，并通过本地 Kotlin 消费端离线校验，未完成真机验证。

跨语言契约测试使用真实 producer 输出（仍是人工构造的 ELF fixture，不是编译结果）：

```sh
python3 scripts/native/test_native.py --write-smoke-fixture /tmp/neko-native-fixture
NEKOPORT_NATIVE_FIXTURE=/tmp/neko-native-fixture ./gradlew :app:testDebugUnitTest
```

常规 APK CI 同样生成离线 fixture 并交给 Kotlin 校验器，覆盖 tar 路径、文件所有权、
展开字节数、候选目录验签及 candidate 不可安装等生产者／消费者约定。

## 应用信任与首次安装边界

应用的 `NativeRepository` 公钥表当前刻意为空，检查目录会明确拒绝，连候选包也不能安装。
后续只有审核过的 RSA 公钥（X.509 DER Base64，至少 3072 位）可以随应用发布；
此改动没有生成生产私钥，也没有更改 APK 签名或 GitHub secrets。
正式目录固定为自有仓库的 `runtime-catalog` Release 资产 `catalog.json`，
分离签名为 `catalog.json.sig`，JSON 字段为 `keyId` 与 Base64 `signature`。
签名算法 `SHA256withRSA`，必须签目录原始字节，而非重新排版后的 JSON。
增加或轮换公钥需要代码审核与应用更新，不能把目录里的任意公钥当可信根。

目录要求递增 revision（应用独立持久化下限，卸载运行时不会重置），最长 30 天有效期；
每个 component／branch／applicationId／arch 最多一个 verified 最新版本。
`supportCheckedAt`、`supportUntil` 是 UTC 日期，其他时间是 ISO Instant。
候选 promotion 必须重新核查上游分支维护状态和最新安全补丁，不能只刷新日期延长旧声明。
归档 URL 仅允许本仓库 `runtime-*` Release 的安全文件名；重定向逐跳限制到 GitHub
及其官方资产域名。下载、解压、清单、依赖、ABI 和 SHA-256 任一不符即拒绝。

第一阶段只做首次整体安装，不进行就地升级、自动跨分支或单包更新。
旧 `prefix`／旧清单残留需要用户自行备份并明确卸载；新的 `usr`、状态、事务日志或
staging 任一残留都阻止回落到旧 Termux 安装器与自修复。
安装使用 staging → usr 与原子状态 rename；失败回滚，无法完整清理时保留日志并拒绝启动。
应用持有服务生命周期锁停全部进程，并串行化两种后端的变更；不会启动下载产物来“验证”。
完整卸载保留 MariaDB 数据，但不保留所有配置／日志，用户仍须事先备份。

## 官方依据与许可

- [官方 build environment / Docker 推荐](https://github.com/termux/termux-packages/wiki/Build-environment)
- [不同 appId 不得混用仓库包](https://github.com/termux/termux-packages/wiki/Building-packages#build-command-config)
- [固定 properties 与 usr merge](https://github.com/termux/termux-packages/blob/c4325fc626f8ebf36f2ae1d6265fcc7f4e884645/scripts/properties.sh)
- [固定 lighttpd 配方](https://github.com/termux/termux-packages/blob/c4325fc626f8ebf36f2ae1d6265fcc7f4e884645/packages/lighttpd/build.sh)
- [NDK libc++ 特例](https://github.com/termux/termux-packages/blob/c4325fc626f8ebf36f2ae1d6265fcc7f4e884645/packages/libc%2B%2B/build.sh)
- [依赖下载/循环回退代码](https://github.com/termux/termux-packages/blob/c4325fc626f8ebf36f2ae1d6265fcc7f4e884645/scripts/build/termux_step_get_dependencies.sh)
- [许可证安装逻辑](https://github.com/termux/termux-packages/blob/c4325fc626f8ebf36f2ae1d6265fcc7f4e884645/scripts/build/termux_step_install_license.sh)
- [Termux 许可证边界](https://github.com/termux/termux-packages/blob/c4325fc626f8ebf36f2ae1d6265fcc7f4e884645/LICENSE.md)

构建基础设施 Apache-2.0；包配方/补丁沿上游许可。lighttpd BSD-3-Clause，
依赖含 BSD、zlib、OpenSSL Apache-2.0、CA MPL-2.0、NDK libc++ 等各自条款。
保留实际版权与许可证，勿将整个分发件统称 Apache-2.0；人工推广仍需许可证复核。
