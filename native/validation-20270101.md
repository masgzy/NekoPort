# Lighttpd 第一阶段：真实候选验证记录

这是首个 ci/aarch64 的历史记录；后续两种包名 × 四 ABI 的独立构建结果见
`validation-lighttpd-matrix-20270101.md`，勿把本文单次结果外推为整个矩阵。

## 结果及不可外推的范围

2027-01-01，**仅 ci applicationId / aarch64** 完成原生源码构建和完整候选打包。
产物保持 unsigned `candidate`，`verifiedAt=null`、`deviceTested=false`。
没有发布 Release、合并 main、修改 secrets 或将测试公钥配置为应用生产可信根。
其他 ABI、正式 applicationId、上游维护生命周期、Android 真机均未据此获得认证。

## 可核查输入与 Actions 证据

- 分支：`test/native-runtime-stage1-20270101`。
- 实际构建的 producer commit：`bbbe3d7b10e4b8c49e6540a7175ca2f3844151a5`。
  后续仅文档提交不属于这次构建输入。
- [成功构建 53101019681](https://github.com/masgzy/NekoPort/actions/runs/53101019681)，
  candidate job `164433847034`；编译、工具链取证、打包、上传均成功。
- Termux 固定 commit：`c4325fc626f8ebf36f2ae1d6265fcc7f4e884645`。
- 官方镜像：`ghcr.io/termux/package-builder@sha256:670ab362bcc1d35872370544e2df3d413fb227c9ac15bbb28caa88eb65938dd8`。
  GHCR manifest body 摘要与响应 digest 核对一致，镜像平台 linux/amd64；不是可变 tag 输入。
- 工具链实际取证：NDK r30 `30.0.16248370`，NDK Clang `21.0.0`，
  宿主 Ubuntu Clang `21.1.8`。NDK 编译器 `--version` 显示宿主默认 target，
  不作为目标 ABI 证据；产物 ELF header 才是 aarch64 静态依据。
- [Actions artifact 18386117389](https://github.com/masgzy/NekoPort/actions/runs/53101019681/artifacts/18386117389)：
  `native-candidate-io.github.masgzy.nekoport.ci-aarch64-53101019681-1`，13,419,015 bytes。
  下载后核对 GitHub artifact SHA-256：
  `34657b0d08a0865e88d564215fd0cfed8faff27fb84a24d41d32b8add2f586ec`。
  Actions 保留期至 2027-01-15，链接不是永久发行资产。

## 候选本体

- lighttpd `1.4.85-1`，11 个目标依赖闭包包，86 个运行时普通文件、46 个 ELF 文件。
- 目标：`io.github.masgzy.nekoport.ci` / `aarch64` / minSdk 26。
- 固定 prefix：`/data/data/io.github.masgzy.nekoport.ci/files/runtime/usr`。
- runtime tar.gz：13,253,211 bytes；prefix 普通文件逻辑字节和：29,562,943。
- runtime tar.gz SHA-256：
  `109e7951a2baa727b540aa3e7ceda4d368e10605edbe88bad1ed2dd2455af68b`。
- lighttpd 配方目录摘要：
  `b9ce48f0928690c4e5fb34312eaac00b85a7676b8c1602ca8d6dd1ecab0653bc`。
  这不是全依赖闭包摘要；产品修改后的 CA 配方另有摘要：
  `551200e42c24f37100d53bb8eae5ffcc6bc5b249850de5674790b52755e12c4d`。
- 完整依赖版本与各 deb 摘要在 artifact 的 candidate/provenance.json 中。
  libc++ `30` 是固定 NDK 提供的唯一目标工具链 runtime 例外，不能称为 LLVM 全源码重编译。

## 本次实际执行的检查

1. 远程 21 项 Python fixture 测试通过，干净 checkout 及依赖源码构建 guard 生效。
   build.log 记录 lighttpd 与全部闭包配方构建完成；未允许从 Termux 仓库补目标预编译包。
2. 首轮打包严格拒绝 OpenSSL 悬空证书目录；第二轮采用精确 CA 配方补丁，
   未取消全链接安全校验、未引入 Java 子包。零字节 marker 在 CA 主包名下，
   source-recipes 内的修改后配方与 provenance 摘要一致。
3. 下载外层 ZIP 后核对 GitHub SHA-256；内层 runtime 摘要、压缩大小、展开字节和、
   bundle/catalog 一致，归档仅普通文件与目录，所有运行时文件有唯一包归属。
4. PEM CA bundle 未改变，SHA-256 仍为上游固定值
   `e356a5219f234da64b8589947e3a6f1ed9fc0906358c8d354d804bf3c0ff2f12`。
   OpenSSL 3 的 PEM 别名内容一致；无 Java cacerts、无默认 com.termux 私有 prefix 泄漏。
5. 46 个 ELF 均为 little-endian ELF64/AArch64；readelf 静态读取的 DT_NEEDED
   均在包内或预期 Android 平台库集合中。lighttpd interpreter 为
   `/system/bin/linker64`，RUNPATH 为上述 ci 固定 prefix 的 lib 目录。
   此项不证明符号版本、运行时 dlopen 模块、Android loader 或所有 API 可用。
   另逐个解析 46 个 ELF 的全部 PT_LOAD，均满足 `p_align >= 16384` 且
   `p_offset ≡ p_vaddr (mod 16384)`；这仅是 16KiB 段对齐静态检查，未在 16KiB 设备运行。
6. 把**真实下载的候选目录**交给现有 Kotlin consumer interop 测试，
   本地 JVM harness 136 项测试通过：真实目录验签路径、tar 解包、字节数和文件归属校验通过，
   candidate 仍不可安装。测试用临时 RSA key 仅存在于 JVM 测试进程，未改生产可信根。
   harness 使用 Java 17 与 Android Context/Build/manager/logger 边界 stub，
   不是本轮 APK 构建、Android 安装或真机运行。

## 后续门槛

候选 URL 是未来 Release 路径约定，不表示已经发布或可供生产应用安装。
正式应用目前公钥表为空，保持拒绝联网安装候选的边界。
推广前仍需正式 appId/目标 ABI 独立构建，上游维护与许可证复核，以及真机
Android loader/API、16KiB 页、服务启停、监听隔离、TLS、安装事务与回滚等测试。
不得直接把本次 fragment 改成 verified 或签名冒充已验证发行件。
