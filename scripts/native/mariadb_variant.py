#!/usr/bin/env python3
"""Offline, fail-closed MariaDB recipe transform for Termux c4325fc.

transform(files) accepts the COMPLETE packages/mariadb file map (checkout-
relative POSIX names, UTF-8 text); it returns a new complete map. No shell,
network, source extraction, native compilation or automatic application occurs.
apply_variant(checkout) only writes this recipe's build.sh after full preflight.
The producer separately validates commit/pristine state and source-only guards.
This does not extend source/target allowlists or activate production support.
"""

from collections.abc import Mapping
import hashlib
from pathlib import Path


TERMUX_COMMIT = "c4325fc626f8ebf36f2ae1d6265fcc7f4e884645"
VARIANT_ID = "nekoport-mariadb-system-fmt-no-fallback-v1"
HOSTBUILD_SUFFIX = "-" + VARIANT_ID
RECIPE_PATH = "packages/mariadb/"
BUILD_PATH = RECIPE_PATH + "build.sh"
HOST_FMT_URL = "https://github.com/fmtlib/fmt/archive/refs/tags/12.2.1.tar.gz"
HOST_FMT_SHA256 = "449374d74f31b67796dece454d59b93e6f1538efcce0e9ac78000c98142c139e"
LIBFMT_REFERENCE_URL = "https://raw.githubusercontent.com/MariaDB/server/mariadb-13.1.2/cmake/libfmt.cmake"
REVIEW_NOTES = (
    "Candidate recipe transform only: MariaDB release tar contents, compilation, "
    "installed plugins/ELF and device behavior have NOT been verified here.",
    "fmt is explicitly build-only for target headers; host import_executables "
    "uses only include/ from independently SHA256-locked fmt 12.2.1 source, "
    "never target fmt ELF or target prefix include paths.",
    "Host fmt source: " + HOST_FMT_URL + "; SHA256=" + HOST_FMT_SHA256 + ". "
    "Keep the complete archive at TERMUX_PKG_CACHEDIR/nekoport-host-fmt-12.2.1.tar.gz "
    "and extracted source/license at TERMUX_PKG_HOSTBUILD_DIR/nekoport-host-fmt/LICENSE. "
    "The actual archive and license still require source-content review; the "
    "pinned fmt recipe labels its license BSD, not a new legal certification.",
    "Source-offer MUST include the complete host fmt source archive (not just "
    "headers or this URL), its actual license/copyright, complete MariaDB release "
    "source/vendors/licenses, all unchanged recipe patches and this variant.",
    "The source hook compares all bytes of public mariadb-13.1.2 cmake/libfmt.cmake "
    "before replacing only BUNDLE_LIBFMT with a fatal no-network guard and "
    "rejecting non-system mode. A release tar difference fails, not an inferred "
    "tarball audit. The normal FMT_HEADER_ONLY system compile/run probe remains.",
    "Both phases explicitly set NOT_FOR_DISTRIBUTION=OFF to keep the existing "
    "AWS SDK condition closed; the original recipe did not enable that condition "
    "and is NOT claimed to necessarily download AWS. No plugin is newly disabled.",
    "Host cache reuse and continued builds are deliberately unsupported. Before "
    "configure arguments expand, host-build uses an idempotent variant-specific "
    "directory suffix and rejects every existing private host path at recipe "
    "source time, BEFORE start_build can run even forced cleanup. The source "
    "hook checks again and sets a variant-specific marker AFTER the framework's "
    "generic assignment. Empty directories, symlinks and either marker are all "
    "rejected, never silently removed to bypass the policy. The old generic "
    "host directory is never selected or deleted by this variant; use a fresh "
    "isolated container/build workspace per job, not restored host artifacts.",
    "The early host policy runs only when this exact builder script is directly "
    "sourced by termux_step_start_build. Dependency metadata extraction also "
    "sources recipes, inheriting the caller's builder/name/host variables; it "
    "must neither change host paths nor require a host-build environment.",
    "Existing MariaDB configure features, target system SSL, host bundled SSL, "
    "all SQL/auth/source patches and datadir paths remain unchanged. Package "
    "postinst alone becomes inert: never initialize a datadir while packaging; "
    "the runtime's separate first-new-empty-datadir contract is not altered.",
    "Source graph, libxml2 recipe, dependency allowlists, controllers, credentials "
    "and repository/download guards are not changed. Other upstream/vendor or "
    "build-framework network paths still need their own source review/guards.",
)

# Complete fixed recipe contexts. Every original patch is retained byte-for-byte.
PINNED_FILES = {
    BUILD_PATH: r'''TERMUX_PKG_HOMEPAGE=https://mariadb.org
TERMUX_PKG_DESCRIPTION="A fast, stable and multi-user, multi-threaded SQL database server"
TERMUX_PKG_LICENSE="GPL-2.0"
TERMUX_PKG_MAINTAINER="@termux"
TERMUX_PKG_VERSION="2:13.1.2"
TERMUX_PKG_REVISION=2
TERMUX_PKG_SRCURL="https://mirror.mariadb.org/mariadb-${TERMUX_PKG_VERSION#*:}/source/mariadb-${TERMUX_PKG_VERSION#*:}.tar.gz"
TERMUX_PKG_SHA256=097bf3b7692ebbe8106a854af4ada1f4ecb0759c93ebd946b536fe9ef78eaa7a
TERMUX_PKG_DEPENDS="libandroid-support, libbz2, libc++, libcrypt, libedit, liblz4, libxml2, liblzma, ncurses, openssl, pcre2, zlib, zstd"
TERMUX_PKG_BREAKS="mariadb-dev"
TERMUX_PKG_CONFLICTS="mysql"
TERMUX_PKG_REPLACES="mariadb-dev"
TERMUX_PKG_SERVICE_SCRIPT=("mysqld" "exec mysqld --basedir=$TERMUX_PREFIX --datadir=$TERMUX_PREFIX/var/lib/mysql 2>&1")
TERMUX_PKG_HOSTBUILD=true
TERMUX_PKG_CMAKE_BUILD="Unix Makefiles"
TERMUX_PKG_AUTO_UPDATE=true
TERMUX_PKG_EXTRA_CONFIGURE_ARGS="
-DBISON_EXECUTABLE=$(command -v bison)
-DGETCONF=$(command -v getconf)
-DBUILD_CONFIG=mysql_release
-DCAT_EXECUTABLE=$(command -v cat)
-DGIT_EXECUTABLE=$(command -v git)
-DHAVE_SYSTEM_LIBFMT_EXITCODE=0
-DGSSAPI_FOUND=NO
-DGRN_WITH_LZ4=yes
-DENABLED_LOCAL_INFILE=ON
-DHAVE_UCONTEXT_H=False
-DIMPORT_EXECUTABLES=$TERMUX_PKG_HOSTBUILD_DIR/import_executables.cmake
-DINSTALL_LAYOUT=DEB
-DINSTALL_UNIX_ADDRDIR=$TERMUX_PREFIX/var/run/mysqld.sock
-DINSTALL_SBINDIR=$TERMUX_PREFIX/bin
-DMYSQL_DATADIR=$TERMUX_PREFIX/var/lib/mysql
-DPLUGIN_AUTH_GSSAPI_CLIENT=OFF
-DPLUGIN_AUTH_GSSAPI=NO
-DPLUGIN_AUTH_PAM=NO
-DPLUGIN_CONNECT=NO
-DPLUGIN_DAEMON_EXAMPLE=NO
-DPLUGIN_EXAMPLE=NO
-DPLUGIN_GSSAPI=OFF
-DPLUGIN_ROCKSDB=NO
-DPLUGIN_TOKUDB=NO
-DPLUGIN_SERVER_AUDIT=NO
-DSTACK_DIRECTION=-1
-DTMPDIR=$TERMUX_PREFIX/tmp
-DWITH_EXTRA_CHARSETS=complex
-DWITH_JEMALLOC=OFF
-DWITH_MARIABACKUP=OFF
-DWITH_PCRE=system
-DWITH_LZ4=system
-DWITH_READLINE=OFF
-DWITH_SSL=system
-DWITH_WSREP=False
-DWITH_ZLIB=system
-DWITH_INNODB_BZIP2=OFF
-DWITH_INNODB_LZ4=ON
-DWITH_INNODB_LZMA=ON
-DWITH_INNODB_LZO=OFF
-DWITH_INNODB_SNAPPY=OFF
-DWITH_UNIT_TESTS=OFF
-DSTAT_EMPTY_STRING_BUG_EXITCODE=0
-DLSTAT_FOLLOWS_SLASHED_SYMLINK_EXITCODE=0
-DMASK_LONGDOUBLE_EXITCODE=1
-DINSTALL_SYSCONFDIR=$TERMUX_PREFIX/etc
"
TERMUX_PKG_RM_AFTER_INSTALL="
bin/rcmysql
bin/mysqltest*
share/man/man1/mysql-test-run.pl.1
share/mariadb/mariadb-test
mysql-test
sql-bench
"

termux_step_host_build() {
	termux_setup_cmake

	cmake -G "Unix Makefiles" \
		$TERMUX_PKG_SRCDIR \
		-DWITH_SSL=bundled \
		-DCMAKE_BUILD_TYPE=Release
	make -j $TERMUX_PKG_MAKE_PROCESSES import_executables
}

termux_step_pre_configure() {
	# Certain packages are not safe to build on device because their
	# build.sh script deletes specific files in $TERMUX_PREFIX.
	if $TERMUX_ON_DEVICE_BUILD; then
		termux_error_exit "Package '$TERMUX_PKG_NAME' is not safe for on-device builds."
	fi

	CPPFLAGS+=" -Dushort=u_short"
	CXXFLAGS+=" -Wno-register"

	if [ $TERMUX_ARCH_BITS = 32 ]; then
		CPPFLAGS+=" -D__off64_t_defined"
	fi

	export PATH=$TERMUX_PKG_HOSTBUILD_DIR/strings:$PATH
}

termux_step_post_massage() {
	mkdir -p $TERMUX_PKG_MASSAGEDIR/$TERMUX_PREFIX/etc/my.cnf.d

	# move vendored groonga docs to resolve file conflict with groonga
	mv $TERMUX_PKG_MASSAGEDIR/$TERMUX_PREFIX/share/{groonga{,-normalizer-mysql},doc/mariadb/}
}

termux_step_create_debscripts() {
	echo "if [ ! -e "$TERMUX_PREFIX/var/lib/mysql" ]; then" > postinst
	echo "  echo 'Initializing mysql data directory...'" >> postinst
	echo "  mkdir -p $TERMUX_PREFIX/var/lib/mysql" >> postinst
	echo "  $TERMUX_PREFIX/bin/mariadb-install-db --user=root --auth-root-authentication-method=normal --datadir=$TERMUX_PREFIX/var/lib/mysql" >> postinst
	echo "fi" >> postinst
	echo "exit 0" >> postinst
	chmod 0755 postinst
}
''',
    RECIPE_PATH + "CMakeLists.txt.patch": '''--- a/CMakeLists.txt
+++ b/CMakeLists.txt
@@ -465,7 +465,6 @@
   OPTION (WITH_EMBEDDED_SERVER "Compile MariaDB with embedded server" OFF)
   IF(WITH_EMBEDDED_SERVER)
     ADD_SUBDIRECTORY(libmysqld)
-    ADD_SUBDIRECTORY(libmysqld/examples)
     ADD_SUBDIRECTORY(unittest/embedded)
   ENDIF(WITH_EMBEDDED_SERVER)
   IF(NOT WIN32)
@@ -597,7 +596,6 @@
    mariadb-plugin
    mariadb-show
    mariadb-slap
-   mariadb-test
    mariadb-tzinfo-to-sql
    mariadb-upgrade
    mariadbd
''',
    RECIPE_PATH + "client-CMakeLists.txt.patch": ('''--- a/client/CMakeLists.txt
+++ b/client/CMakeLists.txt
@@ -44,12 +44,6 @@
   SET_TARGET_PROPERTIES(mariadb PROPERTIES ENABLE_EXPORTS TRUE)
 ENDIF(UNIX)
''' " \n" '''-MYSQL_ADD_EXECUTABLE(mariadb-test mysqltest.cc ${CMAKE_SOURCE_DIR}/sql/sql_string.cc COMPONENT Test)
-SET_SOURCE_FILES_PROPERTIES(mysqltest.cc PROPERTIES COMPILE_FLAGS "-DTHREADS ${PCRE2_DEBIAN_HACK}")
-TARGET_LINK_LIBRARIES(mariadb-test  ${CLIENT_LIB} pcre2-posix pcre2-8)
-SET_TARGET_PROPERTIES(mariadb-test PROPERTIES ENABLE_EXPORTS TRUE)
-
-
 MYSQL_ADD_EXECUTABLE(mariadb-check mysqlcheck.c)
 TARGET_LINK_LIBRARIES(mariadb-check ${CLIENT_LIB})
''' " \n" '''@@ -95,7 +89,7 @@
 SET_TARGET_PROPERTIES (mariadb-check mariadb-dump mariadb-import mariadb-upgrade mariadb-show mariadb-slap mariadb-plugin async_example
 PROPERTIES HAS_CXX TRUE)
''' " \n" '''-FOREACH(t mariadb mariadb-test mariadb-check mariadb-dump mariadb-import mariadb-upgrade mariadb-show mariadb-plugin mariadb-binlog
+FOREACH(t mariadb mariadb-check mariadb-dump mariadb-import mariadb-upgrade mariadb-show mariadb-plugin mariadb-binlog
   mariadb-admin mariadb-slap async_example)
   ADD_DEPENDENCIES(${t} GenError ${CLIENT_LIB})
 ENDFOREACH()
'''),
    RECIPE_PATH + "cmake-install_layout.cmake.patch": '''--- a/cmake/install_layout.cmake
+++ b/cmake/install_layout.cmake
@@ -173,7 +173,6 @@
 SET(INSTALL_SBINDIR_DEB                 "sbin")
 SET(INSTALL_SCRIPTDIR_DEB               "bin")
 SET(INSTALL_SYSCONFDIR_DEB              "/etc")
-SET(INSTALL_SYSCONF2DIR_DEB             "/etc/mysql/mariadb.conf.d")
 #
 SET(INSTALL_LIBDIR_DEB                  "lib/${CMAKE_CXX_LIBRARY_ARCHITECTURE}")
 SET(INSTALL_PLUGINDIR_DEB               "lib/mysql/plugin")
''',
    RECIPE_PATH + "cmake-mariadb_connector_c.cmake.patch.beforehostbuild": '''Patch to make host build work without gnutls.

--- a/cmake/mariadb_connector_c.cmake
+++ b/cmake/mariadb_connector_c.cmake
@@ -18,7 +18,7 @@ IF(NOT CONC_WITH_SSL)
     IF(WIN32)
       SET(CONC_WITH_SSL "SCHANNEL")
     ELSE()
-      SET(CONC_WITH_SSL "GNUTLS") # that's what debian wants, right?
+      SET(CONC_WITH_SSL "OPENSSL")
     ENDIF()
   ELSE()
     SET(CONC_WITH_SSL "OPENSSL")
''',
    RECIPE_PATH + "libmariadb-mariadb_config-mariadb_config.c.patch": '''--- a/libmariadb/mariadb_config/mariadb_config.c.in
+++ b/libmariadb/mariadb_config/mariadb_config.c.in
@@ -225,7 +225,7 @@
   }
   if (!p || !p[0])
   {
-    strncpy(installation_dir, "@CMAKE_SYSROOT@@CMAKE_INSTALL_PREFIX@", PATH_MAX - 1);
+    strncpy(installation_dir, "@CMAKE_INSTALL_PREFIX@", PATH_MAX - 1);
     return;
   }
 }
''',
    RECIPE_PATH + "my_rdtsc.h.patch": '''https://github.com/termux/termux-packages/issues/4319

--- a/include/my_rdtsc.h
+++ b/include/my_rdtsc.h
@@ -26,7 +26,7 @@
 # ifndef __has_builtin
 #  define __has_builtin(x) 0 /* Compatibility with non-clang compilers */
 # endif
-# if __has_builtin(__builtin_readcyclecounter)
+# if __has_builtin(__builtin_readcyclecounter) && !defined(__ANDROID__)
 # elif defined _WIN32
 #  include <intrin.h>
 # elif defined __i386__ || defined __x86_64__
@@ -152,7 +152,7 @@
 */
 static inline ulonglong my_timer_cycles(void)
 {
-# if __has_builtin(__builtin_readcyclecounter) && !defined (__aarch64__) && !(defined(__linux__) && defined(__riscv))
+# if __has_builtin(__builtin_readcyclecounter) && !defined (__aarch64__) && !(defined(__linux__) && defined(__riscv)) && !defined(__ANDROID__)
   #define MY_TIMER_ROUTINE_CYCLES MY_TIMER_ROUTINE_AARCH64
   return __builtin_readcyclecounter();
 # elif defined _M_IX86  || defined _M_X64  || defined __i386__ || defined __x86_64__
''',
    RECIPE_PATH + "plugin-disks-information_schema_disks.cc.patch": '''--- a/plugin/disks/information_schema_disks.cc
+++ b/plugin/disks/information_schema_disks.cc
@@ -222,8 +222,10 @@
 #endif
         // Try to keep to real storage by excluding
         // read only mounts, and mount points that aren't directories
+#if !defined __ANDROID__ || __ANDROID_API__ >= 26
         if (hasmntopt(pEnt, MNTOPT_RO) != NULL)
             continue;
+#endif
         if (stat(path, &f))
             continue;
         if (!S_ISDIR(f.st_mode))
''',
    RECIPE_PATH + "scripts-mysql_install_db.sh.patch": (r'''--- a/scripts/mysql_install_db.sh
+++ b/scripts/mysql_install_db.sh
@@ -492,47 +492,8 @@
     fi
     chmod 700 "$dir"
   fi
-  if test -n "$user"
-  then
-    if test -z "$group"
-    then
-      chown $user $dir
-    else
-      chown $user:$group $dir
-    fi
-    if test $? -ne 0
-    then
-      echo "Cannot change ownership of the database directories to the '$user'"
-      echo "user.  Check that you have the necessary permissions and try again."
-      exit 1
-    fi
-  fi
 done
''' " \n" r'''-if test -n "$user"
-then
-  if test -z "$srcdir" -a "$in_rpm" -eq 0 -a -d "$pamtooldir/auth_pam_tool_dir"
-  then
-    chown 0 "$pamtooldir/auth_pam_tool_dir/auth_pam_tool" && \
-    chmod 04755 "$pamtooldir/auth_pam_tool_dir/auth_pam_tool"
-    if test $? -ne 0
-    then
-        echo "Couldn't set an owner to '$pamtooldir/auth_pam_tool_dir/auth_pam_tool'."
-        echo "It must be root, the PAM authentication plugin doesn't work otherwise.."
-        echo
-    fi
-    chown $user "$pamtooldir/auth_pam_tool_dir" && \
-    chmod 0700 "$pamtooldir/auth_pam_tool_dir"
-    if test $? -ne 0
-    then
-        echo "Cannot change ownership of the '$pamtooldir/auth_pam_tool_dir' directory"
-        echo "to the '$user' user. Check that you have the necessary permissions and try again."
-        echo
-    fi
-  fi
-  args="$args --user=$user"
-fi
-
 #To be enabled if/when we enable --group as an option to mariadbd
 #if test -n "$group"
 #then
'''),
    RECIPE_PATH + "support-files.patch": ('''--- a/support-files/mysql-multi.server.sh
+++ b/support-files/mysql-multi.server.sh
@@ -77,8 +77,8 @@
 then
   print_defaults="@bindir@/mysql_print_defaults"
 else
-  # Try to find basedir in /etc/my.cnf
-  conf=/etc/my.cnf
+  # Try to find basedir in @TERMUX_PREFIX@/etc/my.cnf
+  conf=@TERMUX_PREFIX@/etc/my.cnf
   print_defaults=
   if test -r $conf
   then
--- a/support-files/mysql.server.sh
+++ b/support-files/mysql.server.sh
@@ -160,8 +160,8 @@
 if test -x "$bindir/my_print_defaults";  then
   print_defaults="$bindir/my_print_defaults"
 else
-  # Try to find basedir in /etc/my.cnf
-  conf=/etc/my.cnf
+  # Try to find basedir in @TERMUX_PREFIX@/etc/my.cnf
+  conf=@TERMUX_PREFIX@/etc/my.cnf
   print_defaults=
   if test -r $conf
   then
@@ -185,11 +185,7 @@
 user='@MYSQLD_USER@'
''' " \n" ''' su_kill() {
-  if test "$USER" = "$user"; then
     kill $* >/dev/null 2>&1
-  else
-    su - $user -s /bin/sh -c "kill $*" >/dev/null 2>&1
-  fi
 }
''' " \n" ''' #
--- a/support-files/policy/apparmor/usr.sbin.mysqld
+++ b/support-files/policy/apparmor/usr.sbin.mysqld
@@ -29,7 +29,7 @@
   /etc/hosts.deny r,
   /etc/ld.so.cache r,
   /etc/mtab r,
-  /etc/my.cnf r,
+  @TERMUX_PREFIX@/etc/my.cnf r,
   /etc/mysql/*.cnf r,
   /etc/mysql/*.pem r,
   /etc/mysql/conf.d/ r,
@@ -81,7 +81,7 @@
     /bin/which rix,
     /dev/tty rw,
     /etc/ld.so.cache r,
-    /etc/my.cnf r,
+    @TERMUX_PREFIX@/etc/my.cnf r,
     /proc/ r,
     /proc/*/cmdline r,
     /proc/*/fd/ r,
--- a/support-files/rpm/my.cnf
+++ b/support-files/rpm/my.cnf
@@ -7,5 +7,5 @@
 #
 # include *.cnf from the config directory
 #
-!includedir /etc/my.cnf.d
+!includedir @TERMUX_PREFIX@/etc/my.cnf.d
''' " \n"),
    RECIPE_PATH + "tpool-tpool_generic.cc.patch": '''This requires libaio or liburing

--- a/tpool/tpool_generic.cc
+++ b/tpool/tpool_generic.cc
@@ -296,7 +296,7 @@
 #ifdef _WIN32
   aio *create_native_aio(int max_io, aio_implementation) override
   { return create_win_aio(this, max_io); }
-#elif defined __linux__
+#elif defined __linux__ && !defined(__ANDROID__)
   aio *create_native_aio(int max_io, aio_implementation impl) override
   { return create_linux_aio(this, max_io, impl); }
 #else
''',
}

# Public upstream text, NOT a claim that the release tar was downloaded/audited.
# The generated source hook refuses any release-tar difference before writing.
UPSTREAM_LIBFMT = r'''INCLUDE (CheckCXXSourceRuns)
INCLUDE (ExternalProject)

SET(WITH_LIBFMT "auto" CACHE STRING
   "Which libfmt to use (possible values are 'bundled', 'system', or 'auto')")

MACRO(BUNDLE_LIBFMT)
  SET(dir "${CMAKE_BINARY_DIR}/extra/libfmt")
  SET(LIBFMT_INCLUDE_DIR "${dir}/src/libfmt/include")

  SET(fmt_byproducts BUILD_BYPRODUCTS ${LIBFMT_INCLUDE_DIR}/fmt/format-inl.h)

  IF(CMAKE_CXX_COMPILER_ID STREQUAL "GNU" AND CMAKE_CXX_COMPILER_VERSION VERSION_LESS "4.9")
    # it's for RHEL-7, gcc 4.8.5
    # with newer fmt it complains about missing space in operator""_a()
    SET(source URL "https://github.com/fmtlib/fmt/releases/download/11.0.2/fmt-11.0.2.zip"
               URL_MD5 c622dca45ec3fc95254c48370a9f7a1d)
  ELSE()
    SET(source URL "https://github.com/fmtlib/fmt/releases/download/12.2.0/fmt-12.2.0.zip"
               URL_MD5 6083253772ad29e73a4d5920be08918e)
  ENDIF()

  ExternalProject_Add(
    libfmt
    PREFIX   "${dir}"
    ${source}
    INSTALL_COMMAND ""
    CONFIGURE_COMMAND ""
    BUILD_COMMAND ""
    ${fmt_byproducts}
  )
ENDMACRO()

MACRO (CHECK_LIBFMT)
  IF(WITH_LIBFMT STREQUAL "system" OR WITH_LIBFMT STREQUAL "auto")
    SET(CMAKE_REQUIRED_INCLUDES ${LIBFMT_INCLUDE_DIR})
    CHECK_CXX_SOURCE_RUNS(
    "#define FMT_HEADER_ONLY 1
     #include <fmt/args.h>
     int main() {
       using ArgStore= fmt::dynamic_format_arg_store<fmt::format_context>;
       ArgStore arg_store;
       int answer= 4321;
       arg_store.push_back(answer);
       return fmt::vformat(\"{}\", arg_store).compare(\"4321\");
     }" HAVE_SYSTEM_LIBFMT)
    SET(CMAKE_REQUIRED_INCLUDES)
  ENDIF()
  IF(NOT HAVE_SYSTEM_LIBFMT OR WITH_LIBFMT STREQUAL "bundled")
    IF (WITH_LIBFMT STREQUAL "system")
      MESSAGE(FATAL_ERROR "system libfmt library is not found or unusable")
    ENDIF()
    BUNDLE_LIBFMT()
  ELSE()
    FIND_FILE(Libfmt_core_h fmt/core.h) # for build_depends.cmake
  ENDIF()
ENDMACRO()

MARK_AS_ADVANCED(LIBFMT_INCLUDE_DIR)
'''


def _replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("pinned MariaDB context changed: " + old)
    return text.replace(old, new, 1)


_BUNDLE_START = UPSTREAM_LIBFMT.index("MACRO(BUNDLE_LIBFMT)\n")
_BUNDLE_END = UPSTREAM_LIBFMT.index("ENDMACRO()\n", _BUNDLE_START) + len("ENDMACRO()\n")
NO_DOWNLOAD_LIBFMT = _replace_once(
    UPSTREAM_LIBFMT, UPSTREAM_LIBFMT[_BUNDLE_START:_BUNDLE_END],
    '''IF(NOT WITH_LIBFMT STREQUAL "system")
  MESSAGE(FATAL_ERROR "NekoPort requires explicitly supplied system fmt headers")
ENDIF()

MACRO(BUNDLE_LIBFMT)
  MESSAGE(FATAL_ERROR "NekoPort forbids libfmt fallback downloads")
ENDMACRO()
''')

# The shell hook checks the complete original before any source write. Keeping
# Python as a separate constant lets tests compile/exercise it without a shell.
LIBFMT_GUARD_PYTHON = (
    "from pathlib import Path\n"
    "import sys\n"
    "host = Path(sys.argv[2])\n"
    "if sys.argv[3] != 'false':\n"
    "    raise SystemExit('NekoPort: continued builds are unsupported')\n"
    "if not host.name.endswith(" + repr(HOSTBUILD_SUFFIX) + "):\n"
    "    raise SystemExit('NekoPort: host directory is not variant-private')\n"
    "if host.is_symlink() or host.exists():\n"
    "    raise SystemExit('NekoPort: existing private host cache is forbidden; use a fresh workspace')\n"
    "path = Path(sys.argv[1])\n"
    "if path.is_symlink() or not path.is_file():\n"
    "    raise SystemExit('NekoPort: libfmt.cmake must be a regular file')\n"
    "before = path.read_bytes()\n"
    "expected = " + repr(UPSTREAM_LIBFMT.encode("utf-8")) + "\n"
    "after = " + repr(NO_DOWNLOAD_LIBFMT.encode("utf-8")) + "\n"
    "if before != expected:\n"
    "    raise SystemExit('NekoPort: pinned cmake/libfmt.cmake changed')\n"
    "if path.is_symlink() or path.read_bytes() != before:\n"
    "    raise SystemExit('NekoPort: libfmt.cmake changed during preflight')\n"
    "path.write_bytes(after)\n"
)
_HOSTBUILD_START_POLICY = (
    '# Isolate host outputs BEFORE IMPORT_EXECUTABLES/include paths are expanded.\n'
    ': "${TERMUX_PKG_HOSTBUILD_DIR:?NekoPort: missing host build directory}"\n'
    'TERMUX_PKG_HOSTBUILD_DIR="${TERMUX_PKG_HOSTBUILD_DIR%' + HOSTBUILD_SUFFIX + '}'
    + HOSTBUILD_SUFFIX + '"\n'
    '# Reject BEFORE start_build can delete a cache under forced cleanup flags.\n'
    'if [ -e "$TERMUX_PKG_HOSTBUILD_DIR" ] || [ -L "$TERMUX_PKG_HOSTBUILD_DIR" ]; then\n'
    '\ttermux_error_exit "NekoPort: existing private host cache is forbidden; use a fresh workspace"\n'
    'fi\n'
    '# A continued build skips post_get_source and cannot prove this source policy.\n'
    'if [ "${TERMUX_CONTINUE_BUILD:-false}" != "false" ]; then\n'
    '\ttermux_error_exit "NekoPort: continued MariaDB builds are unsupported"\n'
    'fi\n'
)
HOSTBUILD_RECIPE_SETUP = (
    '# Metadata extraction also sources recipes; only the actual build may set host policy.\n'
    'if [[ "${FUNCNAME[1]:-}" == "termux_step_start_build" && \\\n'
    '      "${BASH_SOURCE[0]}" == "${TERMUX_PKG_BUILDER_SCRIPT:-}" ]]; then\n'
    + "".join("\t" + line for line in _HOSTBUILD_START_POLICY.splitlines(keepends=True))
    + 'fi\n'
)
POST_GET_SOURCE = (
    "termux_step_post_get_source() {\n"
    "\t# start_build sets its generic marker before this hook; override it here.\n"
    '\tTERMUX_HOSTBUILD_MARKER="$TERMUX_PKG_HOSTBUILD_DIR/TERMUX_BUILT_FOR_${TERMUX_PKG_VERSION}_'
    + VARIANT_ID + '"\n'
    "\t# Reject cache/continue bypasses before any source write or framework cleanup.\n"
    '\tpython3 - "$TERMUX_PKG_SRCDIR/cmake/libfmt.cmake" "$TERMUX_PKG_HOSTBUILD_DIR" \\\n'
    '\t\t"${TERMUX_CONTINUE_BUILD:-false}" <<\'NEKOPORT_LIBFMT_PY\' || termux_error_exit "NekoPort: source/host preflight failed"\n'
    + LIBFMT_GUARD_PYTHON + "NEKOPORT_LIBFMT_PY\n"
    "}\n\n"
)
HOST_BUILD_ORIGINAL = r'''termux_step_host_build() {
	termux_setup_cmake

	cmake -G "Unix Makefiles" \
		$TERMUX_PKG_SRCDIR \
		-DWITH_SSL=bundled \
		-DCMAKE_BUILD_TYPE=Release
	make -j $TERMUX_PKG_MAKE_PROCESSES import_executables
}
'''
HOST_BUILD_SYSTEM_FMT = r'''termux_step_host_build() {
	termux_setup_cmake

	# Independent source archive: host headers only, never target fmt ELF.
	local _fmt_archive="$TERMUX_PKG_CACHEDIR/nekoport-host-fmt-12.2.1.tar.gz"
	local _fmt_source="$TERMUX_PKG_HOSTBUILD_DIR/nekoport-host-fmt"
	termux_download \
		"https://github.com/fmtlib/fmt/archive/refs/tags/12.2.1.tar.gz" \
		"$_fmt_archive" \
		"449374d74f31b67796dece454d59b93e6f1538efcce0e9ac78000c98142c139e"
	# Keep complete source and LICENSE for the source-offer, not headers alone.
	[ ! -e "$_fmt_source" ] || termux_error_exit "NekoPort: host fmt source already exists"
	mkdir -p "$_fmt_source"
	tar -xf "$_fmt_archive" -C "$_fmt_source" --strip-components=1
	[ -f "$_fmt_source/include/fmt/args.h" ] || termux_error_exit "NekoPort: missing host fmt headers"
	[ -f "$_fmt_source/LICENSE" ] || termux_error_exit "NekoPort: missing host fmt LICENSE"

	cmake -G "Unix Makefiles" \
		$TERMUX_PKG_SRCDIR \
		-DWITH_SSL=bundled \
		-DWITH_LIBFMT=system \
		-DLIBFMT_INCLUDE_DIR="$_fmt_source/include" \
		-DNOT_FOR_DISTRIBUTION=OFF \
		-DCMAKE_BUILD_TYPE=Release
	make -j $TERMUX_PKG_MAKE_PROCESSES import_executables
}
'''
POSTINST_ORIGINAL = r'''termux_step_create_debscripts() {
	echo "if [ ! -e "$TERMUX_PREFIX/var/lib/mysql" ]; then" > postinst
	echo "  echo 'Initializing mysql data directory...'" >> postinst
	echo "  mkdir -p $TERMUX_PREFIX/var/lib/mysql" >> postinst
	echo "  $TERMUX_PREFIX/bin/mariadb-install-db --user=root --auth-root-authentication-method=normal --datadir=$TERMUX_PREFIX/var/lib/mysql" >> postinst
	echo "fi" >> postinst
	echo "exit 0" >> postinst
	chmod 0755 postinst
}
'''
POSTINST_INERT = '''termux_step_create_debscripts() {
\t# Packaging must never initialize, migrate or inspect a runtime datadir.
\tprintf '%s\\n' '#!/bin/sh' 'exit 0' > postinst
\tchmod 0755 postinst
}
'''


def transform(files):
    """Return the complete MariaDB recipe map, rejecting drift/repeat/extra files."""
    if not isinstance(files, Mapping):
        raise ValueError("MariaDB files must be a complete UTF-8 mapping")
    if set(files) != set(PINNED_FILES):
        raise ValueError("pinned MariaDB file manifest changed")
    for path, original in PINNED_FILES.items():
        if not isinstance(files[path], str) or files[path] != original:
            raise ValueError("pinned MariaDB file changed or variant already applied: " + path)
    text = files[BUILD_PATH]
    text = _replace_once(text, 'TERMUX_PKG_BREAKS="mariadb-dev"\n',
                         'TERMUX_PKG_BUILD_DEPENDS="fmt"\nTERMUX_PKG_BREAKS="mariadb-dev"\n')
    text = _replace_once(text, 'TERMUX_PKG_HOSTBUILD=true\n',
                         'TERMUX_PKG_HOSTBUILD=true\n' + HOSTBUILD_RECIPE_SETUP)
    text = _replace_once(text, '-DHAVE_SYSTEM_LIBFMT_EXITCODE=0\n',
                         '-DHAVE_SYSTEM_LIBFMT_EXITCODE=0\n'
                         '-DWITH_LIBFMT=system\n'
                         '-DLIBFMT_INCLUDE_DIR=$TERMUX_PREFIX/include\n'
                         '-DNOT_FOR_DISTRIBUTION=OFF\n')
    text = _replace_once(text, HOST_BUILD_ORIGINAL, POST_GET_SOURCE + HOST_BUILD_SYSTEM_FMT)
    text = _replace_once(text, POSTINST_ORIGINAL, POSTINST_INERT)
    result = dict(files)
    result[BUILD_PATH] = text
    return result


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _recipe_digest(files):
    """prepare.digest_tree's sorted relative-path NUL length NUL bytes scheme."""
    digest = hashlib.sha256()
    for path in sorted(files):
        data = files[path].encode("utf-8")
        digest.update(path[len(RECIPE_PATH):].encode("utf-8") + b"\0")
        digest.update(str(len(data)).encode("ascii") + b"\0" + data)
    return digest.hexdigest()


def _read_recipe(root):
    packages = root / "packages"
    directory = root / RECIPE_PATH
    if packages.is_symlink() or not packages.is_dir():
        raise ValueError("packages must be a real directory")
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("MariaDB recipe must be a real directory")
    files = {}
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            raise ValueError("MariaDB recipe symlink not supported: " + str(path))
        if path.is_file():
            try:
                files[path.relative_to(root).as_posix()] = path.read_bytes().decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError("MariaDB recipe is not UTF-8: " + str(path)) from exc
        elif not path.is_dir():
            raise ValueError("MariaDB recipe special file not supported: " + str(path))
    return files


def apply_variant(checkout):
    """Preflight an idle disposable checkout, write only build.sh, return evidence.

    This is not a transaction against concurrent filesystem writers/I/O errors;
    full original bytes and manifest are rechecked immediately before writing.
    No commit/pristine check, source download, build or test is performed here.
    """
    root = Path(checkout).resolve(strict=True)
    before = _read_recipe(root)
    after = transform(before)
    evidence = {
        "variantId": VARIANT_ID,
        "termuxCommitRequired": TERMUX_COMMIT,
        "runtimeRoots": ["mariadb"],
        "verification": "candidate",
        "deviceTested": False,
        "sourceDependencyAllowlistChanged": False,
        "targetRepositoryGuardChanged": False,
        "hostBuildDirectorySuffix": HOSTBUILD_SUFFIX,
        "hostBuildCacheReuseAllowed": False,
        "continuedBuildAllowed": False,
        "changedFiles": [BUILD_PATH],
        "deletedSubpackages": [],
        "files": {
            path: {"beforeSha256": _sha(before[path].encode("utf-8")),
                   "afterSha256": _sha(after[path].encode("utf-8"))}
            for path in sorted(before)
        },
        "sourceRecipes": {
            "mariadb": {"beforeSha256": _recipe_digest(before),
                        "afterSha256": _recipe_digest(after)}
        },
        "auxiliarySources": [{
            "name": "host-fmt", "version": "12.2.1", "role": "host-headers-only",
            "url": HOST_FMT_URL, "sha256": HOST_FMT_SHA256,
            "archive": "TERMUX_PKG_CACHEDIR/nekoport-host-fmt-12.2.1.tar.gz",
            "licensePath": "TERMUX_PKG_HOSTBUILD_DIR/nekoport-host-fmt/LICENSE",
            "sourceOfferRequiresCompleteSource": True,
            "sourceContentsVerified": False,
        }],
        "sourceTransforms": {
            "cmake/libfmt.cmake": {
                "referenceUrl": LIBFMT_REFERENCE_URL,
                "beforeSha256": _sha(UPSTREAM_LIBFMT.encode("utf-8")),
                "afterSha256": _sha(NO_DOWNLOAD_LIBFMT.encode("utf-8")),
                "releaseTarContentsVerified": False,
            }
        },
        "reviewNotes": list(REVIEW_NOTES),
    }
    if _read_recipe(root) != before:
        raise ValueError("MariaDB recipe changed during variant preflight")
    (root / BUILD_PATH).write_bytes(after[BUILD_PATH].encode("utf-8"))
    return evidence
