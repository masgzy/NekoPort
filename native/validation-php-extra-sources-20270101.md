# PHP 额外源码持久化与真实 Cargo 归档检查

本轮是本地 producer 工程验证，**PHP 原生 CI 仍关闭**。没有 PHP Android
编译、实际 runtime 候选或设备验证；不改变唯一 NDK libc++ 目标预编译例外。
前一阶段 producer 记录仍保留其原测试范围，不把旧准备树冒充本轮结果。

## 已实现和实际执行

- 新独立变体在固定 support/libyuv 变体之后、source solver 之前接入。
  精确核对三棵完整输入配方，再添加独立宿主收集器及挂钩；独立 prepared
  replay 同样重放它，调用方自报 after-hash 不能授权修改后的收集器。
- SELinux 在每次源校验成功后、原 Makefile/header 复制之前保存完整源；
  libyuv 从 `cache/nekoport-libyuv-<固定commit>/source-offer/libyuv` 保存
  187 个普通文件；rav1e 保存已核 SHA/长度的完整原 tar，而非仅 notices。
- 输出为 `$TERMUX_OUTPUT_DIR/nekoport-source-*`，不是容器内临时 src/cache。
  固定框架默认把该目录放在挂载的 checkout/output，宿主能读取。全量预检
  后独占创建，任何已有输出都拒绝，不静默覆盖、复用或删除重试状态。
- SELinux 唯一已知 link 在独立源码输出中物化为已验证目标的普通文件；
  清单保留原路径、link target 原字节摘要及物化来源/摘要。未知链接、特殊文件、
  源漂移、额外空目录、ELF/ar 文件及 symlink 祖先均拒绝。
- rav1e 保留原来的 target fetch，另在子 shell 去掉 `CARGO_BUILD_TARGET`
  做无 target 的 `fetch --locked`，仍经原前后 lock guard；随后离线收集
  **整个固定 lock 的 registry superset**，不是声称每份依赖都链接进 Android。
  未覆盖 Cargo 配置；若已有配置仍限制下载，缺包检查会失败，不退让。
  [Cargo fetch 说明](https://doc.rust-lang.org/cargo/commands/cargo-fetch.html)。

真实下载并离线核对了 **271 份 `.crate`，47,072,738 字节**，全部匹配
固定 Cargo.lock checksum。原始 crate 完整保存，另记录实际 Cargo.toml 的
license/license-file 与 494 个按文件名发现的非测试 notice 文件摘要。
这次下载来自官方 static.crates.io，**未执行 Cargo fetch、Rust 或构建脚本**，
不能由此宣称真实 Termux Cargo 构建已通过。

收集器目前只接受 `registry/cache/index.crates.io-<16hex>` 默认 sparse
布局；旧 git-protocol 布局会失败。多个同名候选即便字节相同也拒绝。
原始 crate 内部允许 stdlib 应用后的 PAX/GNU 路径元数据，但不解包到文件系统，
有效路径、重复、链接、特殊/稀疏文件、trailer 和资源上限仍严格检查。
这不等于放宽外层 runtime/source artifact 的 USTAR 规则。

## 局部源码审计包（不是完整 source offer）

本地另实际生成并逐原始 tar header 检查了一个独立局部审计包：

- 2,374 个普通文件，逻辑字节 **87,085,296**；外层只有 USTAR 普通文件/目录。
- 压缩 **56,453,509** 字节，SHA256
  `72d2236d75b3159a79738cbe7f2736a7e247e76dc33c73dee73088e0d94b41c0`。
- 全部普通文件解读后逐字节 SHA 重验；SELinux 为 1,906 原普通文件加
  1 个已知 link 的物化副本，libyuv 187 文件，rav1e 原 tar 与全锁 crate 原件。
- 这是本地局部审计，不与尚不存在的 PHP runtime release 绑定，也尚未集成最终
  CI/source artifact 上传；不是完整 61 源、长期源码分发或静态库重链接证明。

有 10 个 crate 未按当前 notice 文件名策略发现正文，清单保留其原 license
表达式而不猜测/补造许可证：anes 0.1.6、difflib 0.4.0、profiling 1.0.16、
profiling-procmacros 1.0.16、r-efi 5.2.0、simd_helpers 0.1.0、valuable 0.1.1、
winapi-i686-pc-windows-gnu 0.4.0、winapi-x86_64-pc-windows-gnu 0.4.0、
wit-bindgen-rt 0.39.0。这不等于证明正文在整个 upstream 中不存在。
原 crate 也可能含其他平台的非源码文件；完整原件保存不表示其全部为纯源码
或均成为 Android 编译输入。法律/许可兼容性仍未认证。

## 本轮回归结果

- **282 Python 测试通过、无 skips**，ResourceWarning 按错误处理；含真实
  三份固定源码、全部 271 crate、snapshot/collector/fetch 失败传播和收集器漂移负测。
  显式 mutation-opt-in 的单独 prepare 集成用例未选入此计数，实际 outer prepare
  由下述独立步骤执行，不冒称运行过未选入的用例。
- 新建两个固定 commit 的一次性 checkout，实际 outer prepare 分别完成 release/ci
  applicationId；独立 replay 均通过。CI 树四 ABI 的源码 union 均精确为 61，
  生成配方 Bash 语法通过。未修改原审核树或历史准备树；历史准备证据被新链拒绝。
- **148 Kotlin/JVM 测试通过**，使用新 producer 合同夹具、四个原组件夹具及
  真实 Apache 候选。PHP deb/ELF 仍为合成数据，只有配方认证是真实源码；
  Android 边界仍为桩，不是 PHP 原生编译或设备执行。

局部审计的基础 producer HEAD 是 `30024aa2a273c0241a5db0a50e48932f4ef75761`，
审计发生于本轮代码提交前，机器记录另外绑定实际评估的四个 producer 文件 SHA。
不能把该基础 HEAD 说成本轮源码收集器已存在的提交。

## 新发现的目标 Rust 标准库缺口与继续条件

固定 `termux_setup_rust.sh` 会执行两次 `rustup target add`，下载 Android
target 的 rust-std。该标准库不是只在宿主执行的工具，**不能并入既有 host
预编译例外**。rav1e 默认 features 含 binaries/threading；配方未关闭默认
features，现有改动也没有实际重建目标标准库。尚未观察最终链接结果，但
仅此下载/构建输入路径已足以阻止宣称 source-only 目标闭包完整。

后续须固定并归档匹配的 Rust 标准库源码及其依赖，实际验证目标 std 源码
重建/重链接路径；不扩大预编译例外、不通过删除 AVIF 或许可文件绕过问题。
另外仍需普通上游归档和辅助输入保留、静态 libsepol 的完整可重建材料及
实际重链接验证、上述 notice 缺项审核、最终 artifact/release 绑定和保留策略。

下一阶段的只读配方归纳还明确：ca-certificates 的固定 PEM 在 make_install
才下载；readline 另在 pre_configure 下载六个固定 SHA 补丁；libandroid-support
有两个原包，ncurses 有五个。libandroid-glob、libandroid-posix-semaphore、
resolv-conf 则是 recipe-local 源码/生成数据，不能制造不存在的原 tar。
固定 TTF 仍按字体数据归档，不声称重建字体。后续必须使用独立固定输入表
精确保留这些材料，不递归收集整个 HOME/cache，也不把 host JAR、NDK 或
Rust target std 混入“普通纯源码”集合。

`sourceOfferComplete`、`sourceOfferPackaged`、法律认证与 static-libsepol
重链接材料完成旗标继续为 false。main、生产公钥、secrets、安装事务、认证、
旧数据迁移、发布和 verified 状态均未更改。
