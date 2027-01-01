# Apache corrected candidate: actual CI and artifact validation

## Identity and actual result

- Producer commit: `d1fee5089830e1da516f54aaffd9eb9b457ae5ba`.
- Successful run: https://github.com/masgzy/NekoPort/actions/runs/53111127554
  (native job `164465135089`). The separate APK job was skipped in this dispatch.
- Target: `io.github.masgzy.nekoport.ci`, `aarch64` only.
- Apache package: `1:2.4.72-1`; artifact slug retains epoch as `e1-2.4.72-r1`.
- Termux: `c4325fc626f8ebf36f2ae1d6265fcc7f4e884645`.
- Builder: `ghcr.io/termux/package-builder@sha256:670ab362bcc1d35872370544e2df3d413fb227c9ac15bbb28caa88eb65938dd8`.
- Actions artifact: `18391385011`, 21,542,944 bytes, ZIP SHA256
  `f09fe3911d32db1d8924ecab8946451b8f1f745fe50f3d2d01ff114fa866ac97`.

The GitHub-reported artifact digest was checked after downloading. The runtime
archive's own digest/size, manifest, ownership, source-recipe hashes and auxiliary
recipe hashes were then independently checked. This is a new run of the corrected
commit, not a relabeling of the failed first attempt.

## Runtime archive checks

- Runtime SHA256:
  `364a736131be43d77810aa9f042d9ee49d3271fc0ad43a807a9ad292eba66f52`.
- Compressed: 21,239,476 bytes; unpacked payload: 58,351,593 bytes.
- 15 selected Debian packages, 1,620 ordinary payload files, 142 ELF files.
- Every inspected ELF has the aarch64 identity; DT_NEEDED entries resolve to
  included runtime libraries/Apache modules or the explicit Android platform
  library set. Interpreter is the Android linker where present.
- Every inspected PT_LOAD segment meets the static 16 KiB alignment/congruence
  check. This is not an Android-device page-size or dynamic-load test.
- The only exposed command is `bin/httpd`. The 15 required Apache modules and
  `etc/apache2/mime.types` are present; no link-time dummy module, apachectl,
  apxs, suexec or CGI helper is exposed as a command.
- Runtime tar entries are ordinary files/directories, paths and manifest
  ownership agree, the CA marker/store is retained, no Java cacerts is bundled,
  and the default `com.termux` prefix does not leak into the retained payload.
- Actual Kotlin `NativeArchiveInteropTest`: **1 test passed**, using this
  downloaded candidate and the actual catalog/archive consumers. No target ELF
  was executed. This is not an APK or device test.

## Independent libuuid notice verification

The independently selected libuuid package now owns all ten notice files; the
util-linux parent binary package is not added to the 15-package runtime closure.
The complete transformed util-linux recipe digest remains
`be943a21d5d1ed77bf604a075424efe60bfd872e4d4ea519e2476ff5a9b10bf0`.

Actual notice material totals **685,813 bytes**, rather than the 684,309 bytes
from the earlier unpatched-source hook check. Investigation isolated the 1,504
byte difference to `include/pathnames.h` and `libuuid/src/uuidd.h`: the fixed
Android path patch embeds the longer CI application prefix. Replaying those two
exact patch sections with fuzz disabled against the SHA256-verified upstream
source reproduced every input-manifest hash and all ten final notice files,
byte-for-byte. The original eight license/context files were already identical.
No notice was dropped, borrowed from a parent deb, or altered to hide the mismatch.

The source-text/header superset does not assert that all included files are
linked into libuuid, that libuuid itself is GPL, or that a legal compatibility
assessment has been completed.

## Boundaries

This establishes only a successful unsigned CI/aarch64/CI-application candidate
and offline/static consumer interoperability. Release-application and other ABI
Apache candidates, server launch/HTTP/TLS/proxy/FastCGI behavior, real device
testing and full distribution/legal review remain unverified. No release,
signature/trust-root change, merge to main or promotion to verified occurred.
