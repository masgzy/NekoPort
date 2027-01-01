# Lighttpd：双 applicationId × 四 ABI 真实候选矩阵

2027-01-01，[Actions run 53102503759](https://github.com/masgzy/NekoPort/actions/runs/53102503759)
的 8 个候选 job 全部成功。实际 producer 为
`a4e08ecc657545165c6521940d05b6ad702785b4`，不是后续 Nginx / FTP 改动。
固定 Termux commit、builder digest、CA 精确补丁、NDK libc++ 唯一例外沿用首轮记录。
**全是 unsigned candidate，未发布、未真机验证、未提升 verified。**

## 下载及离线验收

逐一下载全部 8 个 artifact，核对下载 ZIP 的 GitHub SHA-256、metadata 的 run/head/name、
内层 runtime SHA-256、压缩大小与 prefix 普通文件字节和；再检查唯一归属、CA marker、
不变 PEM、无 Java cacerts / 默认 com.termux prefix。
每个候选均为 11 包、86 个运行文件、46 个 ELF，ABI 正确；DT_NEEDED 均在包内库或
明确 Android 平台集合中。四种 ABI 各自构建，没有互换产物。

| applicationId 尾部 | ABI | artifact ID | runtime 压缩 bytes | 展开 bytes | 全 ELF 静态 16KiB 对齐 |
|---|---|---:|---:|---:|---|
| `.ci` | aarch64 | 18386544638 | 13253211 | 29562943 | 是 |
| 正式包名 | aarch64 | 18386537878 | 13253637 | 29562589 | 是 |
| `.ci` | arm | 18385899945 | 9356767 | 17433155 | 否，4KiB 段 |
| 正式包名 | arm | 18386118981 | 9356667 | 17433041 | 否，4KiB 段 |
| `.ci` | x86_64 | 18387396812 | 11742625 | 31188519 | 是 |
| 正式包名 | x86_64 | 18387381043 | 11742120 | 31188325 | 是 |
| `.ci` | i686 | 18386943669 | 11029339 | 25710627 | 否，4KiB 段 |
| 正式包名 | i686 | 18386218671 | 11029074 | 25710513 | 否，4KiB 段 |

完整 applicationId、每项 ZIP/runtime 摘要和包版本见同目录机器可读
`validation-lighttpd-matrix-20270101.json`。Actions artifacts 保留至 2027-01-15，
不是永久 Release 资产。64 位所有 PT_LOAD 满足 `p_align >= 16384` 及
`p_offset ≡ p_vaddr (mod 16384)`；32 位全部 ELF 为 4096 对齐，不能描述成
“四 ABI 均通过 16KiB”。这些只是静态条件，不等于任何设备页大小或 loader 认证。

## 真实 Kotlin consumer

8 份真实候选分别运行实际 `NativeArchiveInteropTest`，每份 1 项通过，
校验目录解析、真实 archive 解包与执行位，candidate 仍不可选安装。
复用先前对 Nginx 合成 fixture 跑过 136 项回归的 Kotlin classes；本轮逐产物
测试不是分别重跑 136 项。Java 17 + Android 边界 stub，不是目标 ELF 执行、
Gradle APK 构建或 Android 真机。临时测试签名 key 未加入生产信任根。

## 尚未证明

配方可追溯/包内 CA 摘要一致并非全闭包源码重现性证明。静态 NEEDED 不证明
符号版本、运行时 dlopen 或 TLS/监听/启停行为；没有覆盖设备安装事务和回滚。
上游生命周期、所有稳定/LTS 分支也不因这个固定版本矩阵成功而获得认证。

另外，后续 Nginx 实现提交 `11f1650d6406d073c6e2273e2febe96a38575579` 的
[APK CI 53103643309](https://github.com/masgzy/NekoPort/actions/runs/53103643309)
已通过离线 producer 测试、真实 Gradle/JDK 21 单元测试和 Debug APK 编译。
测试分支按现有策略跳过 main-only 签名 CI APK；该结果不覆盖再后续 FTP 修改。
