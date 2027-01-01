# Nginx 首个真实候选（仅 ci / aarch64）

2027-01-01，[Actions 53103640568](https://github.com/masgzy/NekoPort/actions/runs/53103640568)
成功完成 Nginx 和依赖源码编译、工具链取证、安全打包和上传。
实际 producer commit：`11f1650d6406d073c6e2273e2febe96a38575579`。
不是其他包名/ABI 矩阵，也不覆盖之后 FTP 修改。

## 固定输入及真实产物

- Termux commit：`c4325fc626f8ebf36f2ae1d6265fcc7f4e884645`。
- Builder：`ghcr.io/termux/package-builder@sha256:670ab362bcc1d35872370544e2df3d413fb227c9ac15bbb28caa88eb65938dd8`。
- Nginx `1.31.11-1`，固定 mainline 配方，不冒称稳定/LTS 或生命周期认证。
- 根配方完整目录 SHA-256：
  `7067587420d580d1fdc78870d53f5b5de29ca5c7069e0d2bd280569d5a4c3a10`，不是全闭包摘要。
- 目标：`io.github.masgzy.nekoport.ci` / `aarch64`，固定私有 runtime prefix。
- [artifact 18387421687](https://github.com/masgzy/NekoPort/actions/runs/53103640568/artifacts/18387421687)：
  13,087,962 bytes；下载 ZIP SHA-256
  `73792ccc70baa228db0974af4cf46c1092401240775306ba2c7fd6ba5326f975`。
- runtime tar.gz 12,925,163 bytes，prefix 普通文件合计 28,457,180 bytes；SHA-256
  `14b65383abace9b2082d2f28e01e55aaf67ece60c5d83e7140ee03e8b119faac`。
- 8 包：nginx、libandroid-glob、libcrypt、openssl、openssl3、pcre2、zlib、ca-certificates。
  47 个运行文件 / 22 个 ELF；实际闭包不需要 libc++，尽管 provenance 保留唯一允许的
  固定 NDK runtime 例外说明。每个 deb 的版本和摘要保存在原 artifact 的 provenance。

## 已做的离线检查

ZIP 的 GitHub digest、producer/run、runtime 摘要、压缩/展开大小、manifest、唯一文件归属、
完整 CA keeper patch 与不变 PEM 一致；无 Java cacerts 或默认 Termux prefix 泄漏。
22 个 ELF 均为 little-endian AArch64，NEEDED 在包内/Android 平台集合内；全部 PT_LOAD
满足 `p_align >= 16384` 且 `p_offset ≡ p_vaddr (mod 16384)`。

真实下载候选运行实际 Kotlin `NativeArchiveInteropTest`：1 项通过。
本次复用对 FTP 合成 fixture 跑过 137 项的实际 runtime classes（Java 17 + Android边界stub），
不是 APK/设备运行，临时测试 key 未进入生产信任根。相同 producer 的
[Gradle/JDK21 + Debug APK CI](https://github.com/masgzy/NekoPort/actions/runs/53103643309)
另已通过；main-only 签名 CI APK 在测试分支刻意跳过。

## 仍然是不可安装的候选

保留 `candidate`、`verifiedAt=null`、`deviceTested=false`；无 Release、无合并 main、
无 secrets 修改。App 生产公钥仍空，候选不能安装；单组件 bundle 不能增量混装第二组件。

已审核 App 生成配置覆盖 log/pid/五类 temp 路径，并预建可写目录；不能据此声称
上游默认配置空目录、实际 loader、TLS、监听范围、静态站点、FPM 或服务生命周期已经真机通过。
静态 ELF/NEEDED/16KiB 检查不替代这些测试，也不证明可重现构建。
