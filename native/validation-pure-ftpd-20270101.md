# Pure-FTPd 首个真实候选（仅 ci / aarch64）

2027-01-01，[Actions 53104694182](https://github.com/masgzy/NekoPort/actions/runs/53104694182)
源码构建、安全打包、上传全部成功，实际 producer
`fab42fbdf131ec86e819c13691e291a329ee2ee2`。仍为不可安装的 unsigned candidate，
无 Release、无合并 main、无 secrets 或生产公钥更改、未真机验证。

- 固定 Termux commit：`c4325fc626f8ebf36f2ae1d6265fcc7f4e884645`；builder digest：
  `sha256:670ab362bcc1d35872370544e2df3d413fb227c9ac15bbb28caa88eb65938dd8`。
- Pure-FTPd 包版本严格 `1.0.55`，省略 revision=0 时不加 `-0`。
  根配方树 SHA-256：`2f11b018826f79fc05b00c382dbd673690d926904a53948104fd3e9ff6a29a29`。
- [artifact 18388221735](https://github.com/masgzy/NekoPort/actions/runs/53104694182/artifacts/18388221735)：
  11,930,583 bytes；下载 ZIP SHA-256
  `0e62df06b73655046ff70c2515153cbbc058f4acaf921e34775bf55ca03f3be1`。
- runtime 11,782,927 压缩 bytes / 25,873,434 prefix 普通文件 bytes；SHA-256
  `032e3db4a24cd075207c01ab86491392b1ffd66e1f0408864f13a3ba179574f4`。
- 6 包：pure-ftpd、libcrypt、openssl、openssl3、ca-certificates、zlib；30 文件 / 18 ELF。
  实际闭包不含 libc++。唯一可执行命令为 pure-ftpd、pure-pw，各 0755；其他普通文件 0644。

下载初次只读连接超时，未生成文件；之后重新下载并核对 GitHub digest，通过后才审计。
真实 tar 的根配方树摘要、文件模式、manifest、包归属、CA keeper/不变 PEM、
默认 Termux prefix 排除均通过；18 ELF ABI/NEEDED 静态检查通过，全部 PT_LOAD 满足
16KiB 段对齐条件。使用真实 Kotlin consumer 的 1 项互操作通过（Java17 + Android边界stub），
测试临时 key 未进生产信任根，不执行目标 ELF，不等于设备安装/登录/FTP收发/TLS通过。

源码构建禁用目标仓库 guard 保留；只打包两个已审命令，不带 pure-config.pl 等脚本。
nonroot 配方不提供 chroot 隔离，TLS 编译支持也不等于已配置或强制 FTPS。
仅证明上述 ci/aarch64 候选；不能外推其他包名/ABI、生命周期认证或可重现构建。

同 producer 的 [APK CI 53104699535](https://github.com/masgzy/NekoPort/actions/runs/53104699535)
已通过。随后三组件互操作覆盖提交 `98dffa25b61c75fdd0924b0849479d574e18e3d9` 的
[Gradle/JDK21 + Debug APK CI 53105118823](https://github.com/masgzy/NekoPort/actions/runs/53105118823)
也已成功，包含 Lighttpd/Nginx/Pure-FTPd 三份合成 fixture；不覆盖后续 Apache/PHP/MariaDB 改动。
测试分支均刻意跳过 main-only 签名 CI APK。
