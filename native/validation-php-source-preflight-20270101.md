# PHP/MariaDB opt-in source preflight (not a runtime build)

These helpers are not yet connected to the native workflow, prepare entry point,
or bundler in this change. No PHP or MariaDB Android candidate is established.
The production trust roots, install transaction and singleton-component boundary
remain unchanged; a PHP-FPM profile is not arbitrary component mixing.

## Fixed inputs and narrow transformations

- Termux: `c4325fc626f8ebf36f2ae1d6265fcc7f4e884645`.
- PHP 8.5.14 revision 2: FPM/CLI/mysqlnd/GD/sodium; remove only the reviewed
  Apache/LDAP/PostgreSQL build paths and unused GUI/documentation integrations.
  HEIF/AVIF codecs remain. ICU retains and hashes the actual source-tar LICENSE.
- A reachable-source solver avoids unrelated removed PHP subpackages while
  retaining missing-dependency, ABI, duplicate-name and real-cycle rejection.
  This source graph is not the Debian runtime dependency closure.
- The PHP profile fixes four build roots, seven runtime roots and ten commands.
  It pins all 61 original recipe trees and three ncurses auxiliary metadata
  files. The 63 candidate target identities have independent source/version/ABI
  mappings; `tcl` is build-only. All 61 literal original tree hashes were
  mechanically cross-checked against separately collected original-tree pins.
- SELinux pins the official commit/tree and actual regular-file digest, and
  separately checks the complete symlink set. rav1e preserves its pinned
  Cargo.lock and uses locked/offline target build steps after locked fetch.
- libyuv pins commit/tree, all 187 ordinary source files and its LICENSE. The
  libavif-local path builds the checked source rather than accepting a cached
  imported archive or using its original download fallback.
- MariaDB explicitly selects pinned system fmt in both host and target builds,
  disables the MD5-only fmt fallback, and rejects reuse of its private host cache
  before the framework's cleanup can hide it. No SQL/auth/datadir migration is
  introduced.

The NDK r30 `libc++_shared.so` exception remains explicit. Existing host-tool
prebuilt exceptions remain; this is not a claim that every host tool is rebuilt.

## Actual local checks

- 161 Python tests passed, no skips, with the fixed Termux and verified source
  fixtures enabled and `ResourceWarning` treated as an error. This includes ten
  PHP profile tests and the existing producer/Apache license regression tests.
- Host CMake configuration against the actual fixed libavif/libyuv sources
  confirmed a static `yuv` target, its alias, PIC/local selection and unchanged
  parent `BUILD_SHARED_LIBS`. An added prebuilt `libyuv.a` was rejected by the
  complete source digest/count guard. This is host configure, not Android build.
- 148 JVM tests passed using the actual Kotlin runtime/catalog/archive helpers
  with documented Android boundary stubs. PHP synthetic positive/negative tests
  cover four ABIs, all commands, extensions, INI bytes and profile roots.
  Producer-to-Kotlin interop in that run still used only the four older component
  fixtures; there is no PHP producer fixture or actual PHP runtime interop yet.

## Still blocking PHP/MariaDB candidate completion

- Integrate the exact original-to-variant preparation chain, multi-root source
  build and complete versioned Debian closure into the producer.
- Give independently selected PHP subpackages their own source-derived notices;
  do not borrow parent-package documentation or relax the per-package check.
- Retain necessary PHP/fontconfig/fonts/terminfo/resolver runtime data, not just
  shared libraries, and validate actual target ELF dependencies.
- Complete extra-source/Cargo dependency source and license archival, including
  static-library relinking/source obligations. A retained libyuv cache snapshot
  and a frozen Cargo.lock alone are not a complete distribution source offer.
- Review MariaDB's actual runtime/support/SQL/vendor closure and then compile it.

No legal compatibility certification, device verification, reproducible-build
guarantee, lifecycle certification, release, merge to main or candidate promotion
is claimed by these checks.
