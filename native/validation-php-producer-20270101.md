# PHP producer local integration (native CI still disabled)

Historical scope: this record describes the producer integration at `30024aa2`.
The later extra-source persistence step has separate fresh prepared trees and
[its own validation record](validation-php-extra-sources-20270101.md), including
an unresolved Android Rust standard-library source-build gap. Neither step
establishes a PHP native build or complete corresponding-source offer.

## Actual checks and exact boundary

The CLI producer now recognizes the fixed `php-fpm` profile: four source roots
(`php`, `dash`, `sed`, `coreutils`), seven runtime package roots and exactly ten
materialized commands. Releases still declare the singleton `php-fpm` component.
Neither workflow's component choices enables PHP yet; no PHP Android build or
runtime artifact is established by this change.

Fresh disposable Termux checkouts at
`c4325fc626f8ebf36f2ae1d6265fcc7f4e884645` completed the actual outer prepare
entry point for both application identities. The CI-identity transformed tree
also passed the exact 61-source union on all four ABIs and generated Bash syntax
checks. The original shared audit tree was not modified.

Before writes, prepare authenticates all 61 original recipe trees and the three
ncurses auxiliary recipe files. The exact sequence is PHP five-recipe transform,
PHP same-source notices, two support-source recipes, libyuv, then reachable-source
solver. All original/final tree hashes, per-file transitions and framework guards
are recorded. The NDK libc++ exception remains explicit and unchanged.

At the PHP bundler boundary, original Git objects are read without Git environment
redirection or replacement objects into a temporary directory. Their independent
61+3 pins are checked, all five transforms and CA/identity/repository guards are
replayed, and every actual prepared tree/script is compared with the independent
result. Caller-provided after-hashes alone cannot authorize arbitrary recipes.
This authenticates recipe inputs, not the claim that a given deb was compiled.

## Notices and runtime data

The actual PHP source archive was downloaded and checked: 24,562,556 bytes,
SHA256 `d0adc061d393462c185bdea1cb597ae96670b7e18bb4968da0d7be0910fd8292`.
Seventeen fixed non-test license/notice texts are checked individually and copied
from that same source into each PHP package's independently owned doc directory
before subpackage splitting. This includes the separate copyright-bearing FPM
license, Zend acknowledgments, LGPL library notices and Lexbor NOTICE. The
intentional superset is not a claim that every binary includes every listed file,
nor a legal compatibility certificate or complete corresponding-source offer.

Runtime selection retains only the four exact PHP configuration files, GD/sodium
DSOs, ten commands, limited fontconfig/font/terminfo paths, resolver configuration,
existing TLS paths and notices. Coreutils command aliases become ordinary copies
of the source-built dispatcher bytes; no eleventh `bin/coreutils` is exposed.
An independently owned empty `tmp/.nekoport-runtime-dir` preserves compiled
`usr/tmp`; the separate environment TMPDIR at `runtime/tmp` cannot replace it.
Representative required data and correct per-package ownership are checked.

Review caught and corrected a subtle notice-check regression: an ordinary retained
PHP INI template must not satisfy the per-package license requirement. That
requirement now uses a separate license/notice-path predicate, with a negative
test retaining the template while removing all PHP notices.

## Test evidence and remaining work

- The actual Kotlin/JVM test suite passed **148 tests**, including extraction of
  a new producer-created PHP contract fixture, four older component fixtures and
  the downloaded Apache candidate. The PHP deb/ELF files in that fixture are
  synthetic; recipe authentication uses actual independently prepared sources.
  This is cross-language packaging verification, not PHP compilation/execution.
- APK CI run https://github.com/masgzy/NekoPort/actions/runs/53113735965 succeeded
  at `98be5bdd2f54ef1bfbe31b2746278a3181d1a721`, covering the earlier committed
  PHP consumer/preflight changes. It did **not** test this later producer
  integration; the native job and main-only signed CI APK steps were skipped.
- **202 Python tests passed without skips** with the fixed local fixtures and
  ResourceWarning treated as an error. Regression covers original/replayed recipes, forged/missing
  evidence, ordinary-doc license bypass, same-source notice hashes, marker,
  ownership, runtime data, ELF identity, multiple-root DFS, selected package
  versions/architectures and missing roots. Optional fixture coverage must not be
  inferred on other hosts. The prepared solver/identity/download guard scripts
  are included alongside recipes, patches and auxiliary metadata in the source
  recipe archive; this still does not include the missing upstream/crate sources.

Before enabling PHP native CI, finish complete extra-source and Cargo dependency
source/license archival and static-library source/relinking review. Then compile
all four source roots in one source-only `-F` invocation, inspect the actual deb
closure/config/data and ELF DT_NEEDED set, and perform real candidate consumer and
device tests. HEIF/AVIF remain enabled; no guard or codec was dropped to make these
local checks pass. Production keys, install transactions, SQL/auth/data migration,
main, signatures, releases and verification status remain unchanged.
