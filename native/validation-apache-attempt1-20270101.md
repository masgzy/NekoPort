# Apache first source-build attempt and license-only correction

## Actual CI result (not a successful candidate)

- Producer commit: `797114b4b985fb7c1778e87b1e9e2ed851645ae8`.
- Native run: https://github.com/masgzy/NekoPort/actions/runs/53108322979
  (job `164456455791`), CI application, aarch64, **failure**.
- The pinned source build completed: `termux - build of 'apache2' done`.
  Bundle generation then failed closed with
  `ValueError: no license material for package libuuid`.
- This run does not establish a complete runtime archive, ELF closure,
  consumer interoperability, a successful Apache launch, or device verification.
- Separate APK/test run https://github.com/masgzy/NekoPort/actions/runs/53108325922
  succeeded at the same producer commit. That is not native-runtime verification.
- Downloaded native job-log SHA256:
  `2318c957c5642fe351616de32e802dae98ea2eb6e5f97e78dcacda253ad64a2f`.

## Cause and narrow correction

The fixed util-linux recipe puts no documentation in its independently selected
`libuuid` subpackage. The runtime closure correctly does not add the util-linux
parent just to borrow its documentation. In addition, the parent's multiline
`TERMUX_PKG_LICENSE_FILE` does not match the installer's comma-separated parsing.

The license-only transform authenticates the complete 27-file util-linux recipe,
then changes only its `build.sh` and `libuuid.subpackage.sh`:

1. Express the six existing parent license paths on one comma-separated line.
2. Copy source-derived libuuid license and copyright material into
   `share/doc/libuuid/` before subpackage splitting.
3. Include that directory in libuuid's own payload. Parent notices remain intact.

The source is util-linux 2.42.4, downloaded from its pinned kernel.org URL and
verified against SHA256
`fbd62a100ab7bb8746ba0661255c3c48185b1e9021507c624da01fbc696330ec`.
Its actual `libuuid/COPYING` refers to Modified BSD and
`Documentation/licenses/COPYING.BSD-3-Clause`. Full source texts from libuuid,
the three common source files named by its Makefile, and an upstream-header
superset retain concrete copyright notices, not merely a generic license name.
The superset is expressly not a linked-file list or a legal compatibility ruling.
The hook generated ten documentation files totaling 684,309 bytes from this
verified source during the local check.

No upstream version, archive checksum, library code, dependency, configure option,
or existing patch is changed. Source-only download/cycle guards and per-package
license checks remain mandatory. No parent target package is added to the closure.

## Preparation evidence

Fresh detached checkout: Termux
`c4325fc626f8ebf36f2ae1d6265fcc7f4e884645`.

- Original complete util-linux recipe digest:
  `b6ba0b1bef0204707f3b46d765dbc087f1c973f586052b3ce6328507154c633a`.
- Transformed complete util-linux recipe digest:
  `be943a21d5d1ed77bf604a075424efe60bfd872e4d4ea519e2476ff5a9b10bf0`.
- Unchanged Apache root recipe digest:
  `d73d4a74ecc0e0233bdd0875ffba6df53270751734a688eea932424a8e08af1e`.
- Source graph still contains 19 source packages. Full per-file transformation
  evidence is emitted under `sourceVariants`, and the post-transform tree is
  checked again when bundling source recipes.
- Local producer regression: 25 tests passed. License-only transform regression:
  all 15 tests passed with no skips, including the actual pinned framework's
  license installer and subpackage split/archive functions using temporary
  synthetic package files, plus notice extraction from the verified real source.
  This fixture archive is not a compiled Android runtime.

The subsequent corrected-commit run succeeded and its actual artifact was
audited separately: [Apache candidate validation](validation-apache-20270101.md).
No result from this failed first run is relabeled as a test of the correction.
