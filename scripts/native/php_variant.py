#!/usr/bin/env python3
"""Exact, offline recipe variant for the pinned Termux c4325fc PHP source.

This is a recipe transformation, not an audited dependency allowlist, a native
build, or device verification. No shell, network, credentials, or git operations
are performed. The caller must first validate its disposable checkout's commit
and pristine state, and must keep the producer's source-only guards enabled.

transform(files) is pure: keys are checkout-relative POSIX paths and values are
complete UTF-8 file contents. Supply every file of the selected recipe dirs.
It returns (complete_after_files, deleted_subpackage_paths). dependencies=False
selects PHP alone; the default additionally selects libxml2/libheif/libavif/libicu.
apply_variant(checkout) preflights the entire selection before any write and
returns JSON-compatible per-file and complete recipe-tree SHA256 evidence.
There is deliberately no command-line auto-apply entry point.
"""

from collections.abc import Mapping
import hashlib
from pathlib import Path


TERMUX_COMMIT = "c4325fc626f8ebf36f2ae1d6265fcc7f4e884645"
VARIANT_ID = "nekoport-php-fpm-cli-mysqlnd-gd-sodium-v1"
RECIPE_NAMES = ("php", "libxml2", "libheif", "libavif", "libicu")
RUNTIME_ROOTS = ("php", "php-fpm", "php-gd", "php-sodium")
REVIEW_NOTES = (
    "Recipe variant only; no compiled/ELF/device/support-status claim.",
    "AVIF_LIBYUV=LOCAL is retained: record and audit the extra libyuv source "
    "commit 644251f252a84bf8ce91ff0aca86a9b16b069ab8 and its license/source offer.",
    "ICU retains the LICENSE from its SHA256-verified 79.1 source tar and checks "
    "its exact SHA256 instead of replacing it with an unchecked network response. "
    "Remaining dependencies require review; no allowlist is expanded.",
    "Cross-component: removing libxml2 docs/doxygen also removes an incidental "
    "fmt source edge. A future MariaDB variant must declare fmt and select "
    "WITH_LIBFMT=system for target and host builds, rather than allowing its "
    "hidden MD5-only fmt ExternalProject download.",
    "PHP shell APIs still require source-built prefix/bin/sh and selected tools; "
    "OPcache still requires the compiled prefix/tmp directory.",
    "Unused Apache/PostgreSQL source patches remain byte-identical in the recipe "
    "source offer; they do not enable removed configure options/subpackages.",
)

# Whole-file contexts intentionally fail closed even on whitespace drift. These
# are recipe inputs, not copies of generated configure scripts or upstream code.
PINNED_FILES = {
    "packages/php/build.sh": r'''TERMUX_PKG_HOMEPAGE=https://php.net
TERMUX_PKG_DESCRIPTION="Server-side, HTML-embedded scripting language"
TERMUX_PKG_LICENSE="PHP-3.01"
TERMUX_PKG_LICENSE_FILE=LICENSE
TERMUX_PKG_MAINTAINER="@termux"
# Please revbump php-* extensions along with "minor" bump (e.g. 8.1.x to 8.2.0)
TERMUX_PKG_VERSION="8.5.14"
TERMUX_PKG_REVISION=2
TERMUX_PKG_SRCURL="https://github.com/php/php-src/archive/refs/tags/php-${TERMUX_PKG_VERSION}.tar.gz"
TERMUX_PKG_SHA256=d0adc061d393462c185bdea1cb597ae96670b7e18bb4968da0d7be0910fd8292
# Build native php for phar to build (see pear-Makefile.frag.patch):
TERMUX_PKG_HOSTBUILD=true
# Build the native php without xml support as we only need phar:
TERMUX_PKG_EXTRA_HOSTBUILD_CONFIGURE_ARGS="--disable-libxml --disable-dom --disable-simplexml --disable-xml --disable-xmlreader --disable-xmlwriter --without-pear --disable-sqlite3 --without-libxml --without-sqlite3 --without-pdo-sqlite"
TERMUX_PKG_DEPENDS="capstone, libandroid-glob, libandroid-support, libbz2, libc++, libcurl, libffi, libgmp, libiconv, libicu, libresolv-wrapper, libsqlite, libxml2, libxslt, libzip, oniguruma, openssl, pcre2, readline, tidy, zlib"
TERMUX_PKG_BUILD_DEPENDS="postgresql"
TERMUX_PKG_CONFLICTS="php-mysql, php-dev"
TERMUX_PKG_REPLACES="php-mysql, php-dev"
TERMUX_PKG_AUTO_UPDATE=true
# Update this guard regex along with bumps to PHP's "minor" version.
TERMUX_PKG_UPDATE_VERSION_REGEXP="^php-\K8\.5\.\d+$"
TERMUX_PKG_RM_AFTER_INSTALL="php/php/fpm"
TERMUX_PKG_SERVICE_SCRIPT=("php-fpm" "mkdir -p $TERMUX_ANDROID_HOME/.php\nif [ -f \"$TERMUX_ANDROID_HOME/.php/php-fpm.conf\" ]; then CONFIG=\"$TERMUX_ANDROID_HOME/.php/php-fpm.conf\"; else CONFIG=\"$TERMUX_PREFIX/etc/php-fpm.conf\"; fi\nexec php-fpm -F -y \$CONFIG -c ~/.php/php.ini 2>&1")
TERMUX_PKG_EXTRA_CONFIGURE_ARGS="
ac_cv_func_res_nsearch=no
ac_cv_phpdbg_userfaultfd_writefault=no
php_cv_lib_gd_gdImageCreateFromPng=yes
php_cv_lib_gd_gdImageCreateFromAvif=yes
php_cv_lib_gd_gdImageCreateFromWebp=yes
php_cv_lib_gd_gdImageCreateFromJpeg=yes
php_cv_lib_gd_gdImageCreateFromBmp=yes
php_cv_lib_gd_gdImageCreateFromTga=yes
--enable-bcmath
--enable-calendar
--enable-exif
--enable-mbstring
--with-capstone
--enable-pcntl
--enable-sockets
--mandir=$TERMUX_PREFIX/share/man
--with-bz2=$TERMUX_PREFIX
--with-config-file-path=$TERMUX_PREFIX/etc/$TERMUX_PKG_NAME
--with-config-file-scan-dir=$TERMUX_PREFIX/etc/$TERMUX_PKG_NAME/conf.d
--with-curl=$TERMUX_PREFIX
--with-ldap=shared,$TERMUX_PREFIX
--with-ldap-sasl
--with-openssl=$TERMUX_PREFIX
--with-readline=$TERMUX_PREFIX
--with-sodium=shared,$TERMUX_PREFIX
--with-zlib
--with-pgsql=shared,$TERMUX_PREFIX
--with-pdo-pgsql=shared,$TERMUX_PREFIX
--with-mysqli=mysqlnd
--with-pdo-mysql=mysqlnd
--with-mysql-sock=$TERMUX_PREFIX/tmp/mysqld.sock
--with-apxs2=$TERMUX_PKG_TMPDIR/apxs-wrapper.sh
--with-iconv=$TERMUX_PREFIX
--enable-fpm
--enable-gd=shared,$TERMUX_PREFIX
--with-external-gd
--with-external-pcre
--with-zip
--with-xsl
--with-gmp
--with-ffi
--with-tidy=$TERMUX_PREFIX
--enable-intl
--sbindir=$TERMUX_PREFIX/bin
"

termux_step_host_build() {
	# Native host version of PHP for phar.
	(cd "$TERMUX_PKG_SRCDIR" && ./buildconf --force)
	"$TERMUX_PKG_SRCDIR/configure" ${TERMUX_PKG_EXTRA_HOSTBUILD_CONFIGURE_ARGS}
	make -j "$TERMUX_PKG_MAKE_PROCESSES"
}

termux_step_pre_configure() {
	# warning: static library libclang_rt.builtins-aarch64-android.a is not portable
	local _libgcc_file _libgcc_path _libgcc_name
	_libgcc_file="$($CC -print-libgcc-file-name)"
	_libgcc_path="$(dirname "$_libgcc_file")"
	_libgcc_name="$(basename "$_libgcc_file")"
	LDFLAGS+=" -lresolv_wrapper -landroid-glob -llog -L$_libgcc_path -l:$_libgcc_name -lm"

	export PATH="$PATH:$TERMUX_PKG_HOSTBUILD_DIR/sapi/cli/"
	export NATIVE_PHP_EXECUTABLE="$TERMUX_PKG_HOSTBUILD_DIR/sapi/cli/php"
	export NATIVE_MINILUA_EXECUTABLE="$TERMUX_PKG_HOSTBUILD_DIR/ext/opcache/jit/ir/minilua"
	if [[ "$TERMUX_ARCH" == "aarch64" ]]; then
		CFLAGS+=" -march=armv8-a+crc"
		CXXFLAGS+=" -march=armv8-a+crc"
	fi
	# Regenerate configure again since we have patched config.m4 files.
	./buildconf --force

	# Use a wrapper since bin/apxs has the Termux shebang:
	echo "perl $TERMUX_PREFIX/bin/apxs \$@" > "$TERMUX_PKG_TMPDIR/apxs-wrapper.sh"
	chmod +x "$TERMUX_PKG_TMPDIR/apxs-wrapper.sh"
	cat "$TERMUX_PKG_TMPDIR/apxs-wrapper.sh"

	# Fix overlinking (unneeded DT_NEEDED entries) with libtool:
	local wrapper_bin="$TERMUX_PKG_BUILDDIR/_wrapper/bin" _cc
	_cc="$(basename "$CC")"
	rm -rf "$wrapper_bin"
	mkdir -p "$wrapper_bin"
	cat <<-EOF > "$wrapper_bin/$_cc"
		#!$(command -v sh)
		exec $(command -v "$_cc") \
			--start-no-unused-arguments \
			-Wl,--as-needed \
			--end-no-unused-arguments \
			"\$@"
	EOF
	chmod 0700 "$wrapper_bin/$_cc"
	export PATH="$wrapper_bin:$PATH"
}

termux_step_configure() {
	:
}

termux_step_make() {
	:
}

termux_step_make_install() {
	local build
	for build in php php-apache; do
	(
		TERMUX_PKG_BUILDDIR+="/${build}"
		mkdir -p "${TERMUX_PKG_BUILDDIR}"
		cd "${TERMUX_PKG_BUILDDIR}"
		# PREFIX/lib/php        for php, php-config, php-fpm
		# PREFIX/lib/php-apache for libexec/apache2/libphp.so
		export EXTENSION_DIR="${TERMUX_PREFIX}/lib/${build}"
		termux_step_configure_autotools
		# Avoid src/ext/gd/gd.c trying to include <X11/xpm.h>:
		sed -i 's/#define HAVE_GD_XPM 1//' "$TERMUX_PKG_BUILDDIR/main/php_config.h"
		# Avoid src/ext/standard/dns.c trying to use struct __res_state:
		sed -i 's/#define HAVE_RES_NSEARCH 1//' "$TERMUX_PKG_BUILDDIR/main/php_config.h"
		# fix error: call to undeclared function pthread_* (https://github.com/php/php-src/blob/php-8.4.1/sapi/phpdbg/phpdbg_watch.c#L314)
		sed -i 's/#define HAVE_USERFAULTFD_WRITEFAULT 1//' "$TERMUX_PKG_BUILDDIR/main/php_config.h"
	)
	done

	(
		TERMUX_PKG_BUILDDIR+="/php"
		cd "${TERMUX_PKG_BUILDDIR}"
		make -j"${TERMUX_PKG_MAKE_PROCESSES}" install
	)
	(
		TERMUX_PKG_BUILDDIR+="/php-apache"
		cd "${TERMUX_PKG_BUILDDIR}"
		make -j"${TERMUX_PKG_MAKE_PROCESSES}" install \
			INSTALL_ROOT="${TERMUX_PKG_BUILDDIR}/install"

		install -Dm644 -t "${TERMUX_PREFIX}/libexec/apache2" \
			"${TERMUX_PKG_BUILDDIR}/install/${TERMUX_PREFIX}/libexec/apache2/libphp.so"
	)

	TERMUX_PKG_BUILDDIR+="/php"
	cd "${TERMUX_PKG_BUILDDIR}"
	mkdir -p "$TERMUX_PREFIX/etc/php-fpm.d"
	cp sapi/fpm/php-fpm.conf "$TERMUX_PREFIX/etc/"
	cp sapi/fpm/www.conf "$TERMUX_PREFIX/etc/php-fpm.d/"

	docdir="$TERMUX_PREFIX/share/doc/php"
	mkdir -p "$docdir"
	local suffix
	for suffix in development production; do
		cp "$TERMUX_PKG_SRCDIR/php.ini-$suffix" "$docdir/"
	done

	local extdir="$TERMUX_PREFIX/etc/$TERMUX_PKG_NAME/conf.d"
	mkdir -p "$extdir"
	local ext
	for ext in gd ldap pgsql pdo_pgsql sodium; do
		echo "extension=$ext" > "$extdir/$ext.ini"
	done

	sed -i 's/SED=.*/SED=sed/' "$TERMUX_PREFIX/bin/phpize"

	# Shared extensions for PHP/Apache
	mkdir -p "$TERMUX_PREFIX/lib/php-apache"
	local f
	for f in gd ldap pdo_pgsql pgsql sodium; do
		local so="$TERMUX_PREFIX/lib/php-apache/${f}.so"
		rm -f "${so}"
		cp -T "$TERMUX_PREFIX/lib/php/${f}.so" "${so}"
		patchelf --set-rpath "$TERMUX_PREFIX/libexec/apache2:$TERMUX_PREFIX/lib" \
			--add-needed libphp.so \
			"${so}"
	done
}
''',
    "packages/php/php-fpm.subpackage.sh": '''TERMUX_SUBPKG_INCLUDE="bin/php-fpm etc/php-fpm.* share/man/man8/php-fpm.8.gz var/service/php-fpm"
TERMUX_SUBPKG_CONFFILES="etc/php-fpm.conf etc/php-fpm.d/www.conf"
TERMUX_SUBPKG_DESCRIPTION="FastCGI Process Manager for PHP"
TERMUX_SUBPKG_BREAKS="php (<< 8.1.12)"
TERMUX_SUBPKG_REPLACES="php (<< 8.1.12)"
''',
    "packages/php/php-gd.subpackage.sh": '''TERMUX_SUBPKG_INCLUDE="etc/php/conf.d/gd.ini lib/php/gd.so"
TERMUX_SUBPKG_DEPENDS="libgd"
TERMUX_SUBPKG_DESCRIPTION="gd module for PHP"
''',
    "packages/php/php-sodium.subpackage.sh": '''TERMUX_SUBPKG_INCLUDE="etc/php/conf.d/sodium.ini lib/php/sodium.so"
TERMUX_SUBPKG_DEPENDS="libsodium"
TERMUX_SUBPKG_DESCRIPTION="Sodium module for PHP"
''',
    "packages/php/php-ldap.subpackage.sh": '''TERMUX_SUBPKG_INCLUDE="etc/php/conf.d/ldap.ini lib/php/ldap.so"
TERMUX_SUBPKG_DEPENDS="openldap"
TERMUX_SUBPKG_DESCRIPTION="LDAP module for PHP"
''',
    "packages/php/php-pgsql.subpackage.sh": '''TERMUX_SUBPKG_INCLUDE="etc/php/conf.d/pgsql.ini etc/php/conf.d/pdo_pgsql.ini lib/php/pgsql.so lib/php/pdo_pgsql.so"
TERMUX_SUBPKG_DEPENDS="postgresql"
TERMUX_SUBPKG_DESCRIPTION="PostgreSQL modules for PHP"
''',
    "packages/php/php-apache.subpackage.sh": r'''TERMUX_SUBPKG_DESCRIPTION="Apache 2.0 Handler module for PHP"
TERMUX_SUBPKG_DEPENDS="apache2, apr-util"
TERMUX_SUBPKG_INCLUDE="libexec/apache2/libphp.so"

termux_step_create_subpkg_debscripts() {
	cat <<- EOF > ./postinst
	#!$TERMUX_PREFIX/bin/sh
	echo
	echo "    Extensions for PHP/Apache are packaged under the name of 'php-apache-*'"
	echo "    and are installed under the directory '\\\$PREFIX/lib/php-apache/'."
	echo
	echo "    (Extensions under '\\\$PREFIX/lib/php/' will not work with PHP/Apache.)"
	echo
	EOF
}
''',
    "packages/php/php-apache-gd.subpackage.sh": '''TERMUX_SUBPKG_INCLUDE="lib/php-apache/gd.so"
TERMUX_SUBPKG_DEPENDS="libgd, php-apache"
TERMUX_SUBPKG_DESCRIPTION="gd module for PHP/Apache"
''',
    "packages/php/php-apache-ldap.subpackage.sh": '''TERMUX_SUBPKG_INCLUDE="lib/php-apache/ldap.so"
TERMUX_SUBPKG_DEPENDS="openldap, php-apache"
TERMUX_SUBPKG_DESCRIPTION="LDAP module for PHP/Apache"
''',
    "packages/php/php-apache-pgsql.subpackage.sh": '''TERMUX_SUBPKG_INCLUDE="lib/php-apache/pgsql.so lib/php-apache/pdo_pgsql.so"
TERMUX_SUBPKG_DEPENDS="php-apache, postgresql"
TERMUX_SUBPKG_DESCRIPTION="PostgreSQL modules for PHP/Apache"
''',
    "packages/php/php-apache-sodium.subpackage.sh": '''TERMUX_SUBPKG_INCLUDE="lib/php-apache/sodium.so"
TERMUX_SUBPKG_DEPENDS="libsodium, php-apache"
TERMUX_SUBPKG_DESCRIPTION="Sodium module for PHP/Apache"
''',
    "packages/libxml2/build.sh": r'''TERMUX_PKG_HOMEPAGE=https://gitlab.gnome.org/GNOME/libxml2/-/wikis/home
TERMUX_PKG_DESCRIPTION="Library for parsing XML documents"
TERMUX_PKG_LICENSE="MIT"
TERMUX_PKG_MAINTAINER="@termux"
TERMUX_PKG_VERSION="2.15.4"
TERMUX_PKG_REVISION="1"
TERMUX_PKG_SRCURL="https://download.gnome.org/sources/libxml2/${TERMUX_PKG_VERSION%.*}/libxml2-${TERMUX_PKG_VERSION}.tar.xz"
TERMUX_PKG_SHA256=98087fd181d9070724f3fbc65c7377db03038eb92bd882374daff44940138821
TERMUX_PKG_DEPENDS="libandroid-glob, libiconv, zlib"
TERMUX_PKG_BUILD_DEPENDS="doxygen, python, readline"
TERMUX_PKG_BREAKS="libxml2-dev"
TERMUX_PKG_REPLACES="libxml2-dev"
TERMUX_PKG_AUTO_UPDATE=true
TERMUX_PKG_HOSTBUILD=true
TERMUX_PKG_SETUP_PYTHON=true
# disabled due to compiler warnings
#	-Dthread-alloc=enabled
#	-Dtls=enabled
TERMUX_PKG_EXTRA_CONFIGURE_ARGS="
	-Ddocs=enabled
	-Dhttp=enabled
	-Dlegacy=enabled
"
# Python bindings
TERMUX_PKG_EXTRA_CONFIGURE_ARGS+="
	-Dpython=enabled
"
# `xmllint` history support
TERMUX_PKG_EXTRA_CONFIGURE_ARGS+="
	-Dhistory=enabled
	-Dreadline=enabled
"
TERMUX_PKG_RM_AFTER_INSTALL="
share/doc/libxml2/html
share/doc/libxml2/xmlcatalog.html
share/doc/libxml2/xmllint.html
"

termux_step_host_build() {
	if [[ "$TERMUX_ON_DEVICE_BUILD" == "false" ]]; then
		# We need doxygen, other packages are it's dependencies
		termux_download_ubuntu_packages doxygen libfmt10 libspdlog1.15 libxapian30
	fi
}

termux_step_configure() {
	if [[ "$TERMUX_ON_DEVICE_BUILD" == "false" ]]; then
		export LD_LIBRARY_PATH="$TERMUX_PKG_HOSTBUILD_DIR/ubuntu_packages/usr/lib/x86_64-linux-gnu"
		export PATH="$TERMUX_PKG_HOSTBUILD_DIR/ubuntu_packages/usr/bin:$PATH"
	fi

	LDFLAGS+=" -landroid-glob"
	# This directory is usually made by doxygen
	# and python/generator.py expects it to be there.
	mkdir -p "$TERMUX_PKG_BUILDDIR/python/doc/xml"
	# # SOVERSION suffix is needed for SONAME of shared libs to avoid conflict
	# # with system ones (in /system/lib64 or /system/lib):
	export TERMUX_MESON_ENABLE_SOVERSION=1
	termux_step_configure_meson
}

termux_step_post_massage() {
	# Check if SONAME is properly set:
	if ! readelf -d lib/libxml2.so | grep -q '(SONAME).*\[libxml2\.so\.'; then
		termux_error_exit "SONAME for libxml2.so is not properly set."
	fi

	# If this has been bumped, remember to rebuild all reverse dependencies of libxml2!
	# `./scripts/bin/revbump --dependencies libxml2` can find them for you.
	local _SOVERSION=16
	if [[ ! -e "lib/libxml2.so.${_SOVERSION}" ]]; then
		echo "ERROR - Expected: lib/libxml2.so.${_SOVERSION}" >&2
		echo "ERROR - Found   : $(find lib/libxml2* -regex '.*so\.[0-9]+')" >&2
		termux_error_exit "Not proceeding with update."
	fi
}
''',
    "packages/libxml2/libxml2-python.subpackage.sh": '''TERMUX_SUBPKG_INCLUDE="
lib/python*
"
TERMUX_SUBPKG_DESCRIPTION="Python bindings for libxml2"
TERMUX_SUBPKG_DEPENDS="python"
''',
    "packages/libxml2/libxml2-utils.subpackage.sh": '''TERMUX_SUBPKG_INCLUDE="
bin/xmllint
bin/xmlcatalog
share/man/man1/xmllint.1.gz
share/man/man1/xmlcatalog.1.gz
"
TERMUX_SUBPKG_DESCRIPTION="XML utilities"
TERMUX_SUBPKG_DEPENDS="readline"
TERMUX_SUBPKG_PROVIDES="xmllint"
''',
    "packages/libheif/build.sh": r'''TERMUX_PKG_HOMEPAGE=https://github.com/strukturag/libheif
TERMUX_PKG_DESCRIPTION="HEIF (HEIC/AVIF) image encoding and decoding library"
TERMUX_PKG_LICENSE="LGPL-3.0, MIT"
TERMUX_PKG_LICENSE_FILE="COPYING"
TERMUX_PKG_MAINTAINER="@termux"
TERMUX_PKG_VERSION="1.23.7"
TERMUX_PKG_REVISION=1
TERMUX_PKG_SRCURL="https://github.com/strukturag/libheif/releases/download/v${TERMUX_PKG_VERSION}/libheif-${TERMUX_PKG_VERSION}.tar.gz"
TERMUX_PKG_SHA256=f7483e818503ea6224c8863e4a56ac02c7089021a98472c811c12aa19faf2475
TERMUX_PKG_AUTO_UPDATE=true
TERMUX_PKG_DEPENDS="gdk-pixbuf, glib, libaom, libc++, libdav1d, libde265, librav1e, libx264, libx265"
TERMUX_PKG_BUILD_DEPENDS="libaom-static"
TERMUX_PKG_EXTRA_CONFIGURE_ARGS="
-DENABLE_PLUGIN_LOADING=OFF
"

termux_step_pre_configure() {
	# SOVERSION suffix is needed for SONAME of shared libs to avoid conflict
	# with system ones (in /system/lib64 or /system/lib):
	TERMUX_PKG_EXTRA_CONFIGURE_ARGS+=" -DCMAKE_SYSTEM_NAME=Linux"
}

termux_step_post_massage() {
	# Do not forget to bump revision of reverse dependencies and rebuild them
	# after SOVERSION is changed.
	local _SOVERSION_GUARD_FILES="lib/libheif.so.1"
	local f
	for f in ${_SOVERSION_GUARD_FILES}; do
		if [ ! -e "${f}" ]; then
			termux_error_exit "SOVERSION guard check failed."
		fi
	done

	# Check if SONAME is properly set:
	if ! readelf -d lib/libheif.so | grep -q '(SONAME).*\[libheif\.so\.'; then
		termux_error_exit "SONAME for libheif.so is not properly set."
	fi
}
''',
    "packages/libheif/libheif-progs.subpackage.sh": '''TERMUX_SUBPKG_DESCRIPTION="Programs for manipulating HEIF (HEIC/AVIF) image files"
TERMUX_SUBPKG_INCLUDE="bin/ share/man/man1/"
TERMUX_SUBPKG_LICENSE="MIT"
TERMUX_SUBPKG_LICENSE_FILE="examples/COPYING"
TERMUX_SUBPKG_DEPENDS="libjpeg-turbo, libpng"
''',
    "packages/libavif/build.sh": '''TERMUX_PKG_HOMEPAGE=https://github.com/AOMediaCodec/libavif
TERMUX_PKG_DESCRIPTION="Library for encoding and decoding .avif files"
TERMUX_PKG_LICENSE="custom"
TERMUX_PKG_LICENSE_FILE="LICENSE"
TERMUX_PKG_MAINTAINER="@termux"
TERMUX_PKG_VERSION="1.4.2"
TERMUX_PKG_SRCURL="https://github.com/AOMediaCodec/libavif/archive/refs/tags/v$TERMUX_PKG_VERSION.tar.gz"
TERMUX_PKG_SHA256=2b645287340ba5a631d268b551dc2d72bd73ac33335962dd36dcdb6d8366921d
TERMUX_PKG_AUTO_UPDATE=true
TERMUX_PKG_DEPENDS="libaom, libc++, libdav1d, libjpeg-turbo, libpng, libwebp, librav1e, svt-av1"
TERMUX_PKG_EXTRA_CONFIGURE_ARGS="
-DAVIF_BUILD_APPS=ON
-DAVIF_BUILD_MAN_PAGES=ON
-DAVIF_BUILD_GDK_PIXBUF=ON
-DAVIF_CODEC_AOM=SYSTEM
-DAVIF_CODEC_DAV1D=SYSTEM
-DAVIF_CODEC_RAV1E=SYSTEM
-DAVIF_CODEC_SVT=SYSTEM
-DAVIF_LIBYUV=LOCAL
"
''',
    "packages/libicu/build.sh": '''TERMUX_PKG_HOMEPAGE=http://site.icu-project.org/home
TERMUX_PKG_DESCRIPTION='International Components for Unicode library'
TERMUX_PKG_LICENSE="custom"
# We override TERMUX_PKG_SRCDIR termux_step_post_get_source so need to do
# this hack to be able to find the license file.
TERMUX_PKG_LICENSE_FILE="../LICENSE"
TERMUX_PKG_MAINTAINER="@termux"
# Never forget to always bump revision of reverse dependencies and rebuild them
# when bumping "major" version.
TERMUX_PKG_VERSION="79.1"
TERMUX_PKG_SRCURL="https://github.com/unicode-org/icu/releases/download/release-${TERMUX_PKG_VERSION}/icu4c-${TERMUX_PKG_VERSION}-sources.tgz"
TERMUX_PKG_SHA256=06fa63ecb521048f8082f12ad988f6b678d90cbd88aafce24cbc94902b191d99
TERMUX_PKG_AUTO_UPDATE=true
TERMUX_PKG_UPDATE_METHOD=repology
TERMUX_PKG_DEPENDS="libc++"
TERMUX_PKG_BREAKS="libicu-dev"
TERMUX_PKG_REPLACES="libicu-dev"
TERMUX_PKG_HOSTBUILD=true
TERMUX_PKG_EXTRA_HOSTBUILD_CONFIGURE_ARGS="--disable-samples --disable-tests"
TERMUX_PKG_EXTRA_CONFIGURE_ARGS="--disable-samples --disable-tests --with-cross-build=$TERMUX_PKG_HOSTBUILD_DIR"

termux_step_post_get_source() {
	rm "$TERMUX_PKG_SRCDIR/LICENSE"
	curl -L "https://raw.githubusercontent.com/unicode-org/icu/release-${TERMUX_PKG_VERSION//./-}/LICENSE" -o "$TERMUX_PKG_SRCDIR/LICENSE"
	TERMUX_PKG_SRCDIR+="/source"
	find . -type f -print0 | xargs -0 touch
}

termux_step_post_massage() {
	local _GUARD_FILE="lib/libicuuc.so.79"
	if [[ ! -e "${_GUARD_FILE}" ]]; then
		termux_error_exit "file ${_GUARD_FILE} not found."
	fi
}
''',
    "packages/libicu/icu-devtools.subpackage.sh": '''TERMUX_SUBPKG_INCLUDE="bin/ share/man/man1/ share/man/man8"
TERMUX_SUBPKG_DESCRIPTION="Development utilities for International Components for Unicode"
''',
}

UNCHANGED_PATCHES = {
    "php": (
        "ext-opcache-config.m4.patch", "ext-opcache-jit-Makefile.frag.patch",
        "ext-opcache-zend_accelerator_module.c.patch", "ext-pgsql-config.m4.patch",
        "ext-phar-Makefile.frag.patch", "ext-standard-dns.c.patch",
        "ext-standard-php_fopen_wrapper.c.patch", "ext-standard-proc_open.c.patch",
        "pear-Makefile.frag.patch", "php-fpm.patch",
        "sapi-apache2handler-config.m4.patch", "use-local-fastcgi-header.patch",
    ),
    "libxml2": ("revert-Make-xmlFreeNodeList-non-recursive.patch",),
    "libheif": (),
    "libavif": (),
    "libicu": ("icu-22132.patch", "source-Makefile.in.patch", "source-common-putil.cpp.patch"),
}
DELETE_SUBPACKAGES = (
    "packages/php/php-apache.subpackage.sh",
    "packages/php/php-apache-gd.subpackage.sh",
    "packages/php/php-apache-ldap.subpackage.sh",
    "packages/php/php-apache-pgsql.subpackage.sh",
    "packages/php/php-apache-sodium.subpackage.sh",
    "packages/php/php-ldap.subpackage.sh",
    "packages/php/php-pgsql.subpackage.sh",
    "packages/libxml2/libxml2-python.subpackage.sh",
    "packages/libheif/libheif-progs.subpackage.sh",
)


def _selection(dependencies):
    if type(dependencies) is not bool:
        raise ValueError("dependencies must be a bool")
    return RECIPE_NAMES if dependencies else ("php",)


def _manifest(names):
    return {p for p in PINNED_FILES if p.split("/")[1] in names} | {
        "packages/" + name + "/" + patch
        for name in names for patch in UNCHANGED_PATCHES[name]
    }


def _replace(text, old, new):
    if not old or text.count(old) != 1:
        raise ValueError("pinned upstream context changed: " + old)
    return text.replace(old, new, 1)


def _php(text):
    for block in (
        'TERMUX_PKG_BUILD_DEPENDS="postgresql"\n',
        '--with-ldap=shared,$TERMUX_PREFIX\n--with-ldap-sasl\n',
        '--with-pgsql=shared,$TERMUX_PREFIX\n--with-pdo-pgsql=shared,$TERMUX_PREFIX\n',
        '--with-apxs2=$TERMUX_PKG_TMPDIR/apxs-wrapper.sh\n',
    ):
        text = _replace(text, block, "")
    wrapper_start = '\t# Use a wrapper since bin/apxs has the Termux shebang:\n'
    wrapper_end = '\t# Fix overlinking (unneeded DT_NEEDED entries) with libtool:\n'
    start, end = text.index(wrapper_start), text.index(wrapper_end)
    text = _replace(text, text[start:end], "")

    # Replace the two-SAPI configure/install sequence with one PHP/FPM build.
    # Keep every existing Android/GD/phpdbg workaround, hostbuild and linker
    # wrapper. Removing the latter would silently change core functionality.
    start = text.index('termux_step_make_install() {\n')
    end = text.index('\tmkdir -p "$TERMUX_PREFIX/etc/php-fpm.d"\n', start)
    text = _replace(text, text[start:end], '''termux_step_make_install() {
	TERMUX_PKG_BUILDDIR+="/php"
	mkdir -p "${TERMUX_PKG_BUILDDIR}"
	cd "${TERMUX_PKG_BUILDDIR}"
	export EXTENSION_DIR="${TERMUX_PREFIX}/lib/php"
	termux_step_configure_autotools
	# Avoid src/ext/gd/gd.c trying to include <X11/xpm.h>:
	sed -i 's/#define HAVE_GD_XPM 1//' "$TERMUX_PKG_BUILDDIR/main/php_config.h"
	# Avoid src/ext/standard/dns.c trying to use struct __res_state:
	sed -i 's/#define HAVE_RES_NSEARCH 1//' "$TERMUX_PKG_BUILDDIR/main/php_config.h"
	# fix error: call to undeclared function pthread_* (https://github.com/php/php-src/blob/php-8.4.1/sapi/phpdbg/phpdbg_watch.c#L314)
	sed -i 's/#define HAVE_USERFAULTFD_WRITEFAULT 1//' "$TERMUX_PKG_BUILDDIR/main/php_config.h"
	make -j"${TERMUX_PKG_MAKE_PROCESSES}" install

''')
    text = _replace(text, '\tfor ext in gd ldap pgsql pdo_pgsql sodium; do\n',
                    '\tfor ext in gd sodium; do\n')
    start = text.index('\n\t# Shared extensions for PHP/Apache\n')
    text = _replace(text, text[start:], '\n}\n')
    return text


def _libxml2(text):
    for line in ('TERMUX_PKG_BUILD_DEPENDS="doxygen, python, readline"\n',
                 'TERMUX_PKG_HOSTBUILD=true\n', 'TERMUX_PKG_SETUP_PYTHON=true\n'):
        text = _replace(text, line, "")
    start = text.index('TERMUX_PKG_EXTRA_CONFIGURE_ARGS="\n')
    end = text.index('termux_step_configure() {\n', start)
    text = _replace(text, text[start:end], '''TERMUX_PKG_EXTRA_CONFIGURE_ARGS="
	-Ddocs=disabled
	-Dhttp=enabled
	-Dlegacy=enabled
	-Dpython=disabled
	-Dhistory=disabled
	-Dreadline=disabled
"

''')
    start = text.index('termux_step_configure() {\n')
    end = text.index('\t# # SOVERSION suffix is needed', start)
    text = _replace(text, text[start:end], '''termux_step_configure() {
	LDFLAGS+=" -landroid-glob"
''')
    return text


def _libheif(text):
    text = _replace(text,
                    'TERMUX_PKG_DEPENDS="gdk-pixbuf, glib, libaom, libc++, libdav1d, libde265, librav1e, libx264, libx265"\n',
                    'TERMUX_PKG_DEPENDS="libaom, libc++, libdav1d, libde265, librav1e, libx264, libx265"\n')
    return _replace(text, '-DENABLE_PLUGIN_LOADING=OFF\n', '''-DENABLE_PLUGIN_LOADING=OFF
-DWITH_GDK_PIXBUF=OFF
-DWITH_EXAMPLES=OFF
-DBUILD_TESTING=OFF
-DBUILD_DOCUMENTATION=OFF
''')


def _libavif(text):
    return _replace(text, '''-DAVIF_BUILD_APPS=ON
-DAVIF_BUILD_MAN_PAGES=ON
-DAVIF_BUILD_GDK_PIXBUF=ON
''', '''-DAVIF_BUILD_APPS=OFF
-DAVIF_BUILD_MAN_PAGES=OFF
-DAVIF_BUILD_GDK_PIXBUF=OFF
-DAVIF_BUILD_TESTS=OFF
''')


def _libicu(text):
    # Verified from the pinned 28,162,455-byte upstream tar, not the mutable raw
    # URL. Preserve its Unicode V3 and third-party notices byte-for-byte.
    return _replace(text, '''	rm "$TERMUX_PKG_SRCDIR/LICENSE"
	curl -L "https://raw.githubusercontent.com/unicode-org/icu/release-${TERMUX_PKG_VERSION//./-}/LICENSE" -o "$TERMUX_PKG_SRCDIR/LICENSE"
''', r'''	printf '%s  %s\n' 'e09827667e0bb3c808b2a463548ba814a5e6249b67353234d70c8dfc2bcc417d' "$TERMUX_PKG_SRCDIR/LICENSE" | sha256sum -c - || termux_error_exit "ICU source LICENSE changed"
''')


def transform(files, *, dependencies=True):
    """Return (all transformed files, removed subpackages); never mutate files.

    All shell recipes/subpackages must match whole-file contexts. Patch files
    are retained unchanged and included in the returned complete-tree digests;
    the caller must compare those original digests with its audited baseline.
    Unknown/missing files, context drift, and repeat application are errors.
    """
    names = _selection(dependencies)
    if not isinstance(files, Mapping):
        raise ValueError("files must be a mapping")
    if any(not isinstance(p, str) or not isinstance(t, str) for p, t in files.items()):
        raise ValueError("expected POSIX path -> UTF-8 text mapping")
    expected = _manifest(names)
    if set(files) != expected:
        raise ValueError("recipe file manifest changed; missing=" +
                         repr(sorted(expected - set(files))) + " extra=" +
                         repr(sorted(set(files) - expected)))
    for path in sorted(expected & PINNED_FILES.keys()):
        if files[path] != PINNED_FILES[path]:
            raise ValueError("pinned upstream context changed: " + path)
    # Validate every context first; operations below are still memory-only.
    result = dict(files)
    operations = {"php": _php, "libxml2": _libxml2,
                  "libheif": _libheif, "libavif": _libavif, "libicu": _libicu}
    for name in names:
        path = "packages/" + name + "/build.sh"
        result[path] = operations[name](files[path])
    if "libxml2" in names:
        path = "packages/libxml2/libxml2-utils.subpackage.sh"
        text = _replace(files[path], 'TERMUX_SUBPKG_DEPENDS="readline"\n', "")
        result[path] = _replace(text, 'share/man/man1/xmllint.1.gz\nshare/man/man1/xmlcatalog.1.gz\n', "")
    deleted = tuple(p for p in DELETE_SUBPACKAGES if p in result)
    for path in deleted:
        del result[path]
    return result, deleted


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _recipe_digest(files, name):
    """Same path-NUL-length-NUL-bytes algorithm as prepare.digest_tree."""
    prefix = "packages/" + name + "/"
    selected = sorted(p for p in files if p.startswith(prefix))
    if not selected:
        raise ValueError("empty recipe: " + name)
    digest = hashlib.sha256()
    for path in selected:
        data = files[path].encode("utf-8")
        digest.update(path[len(prefix):].encode("utf-8") + b"\0")
        digest.update(str(len(data)).encode("ascii") + b"\0" + data)
    return digest.hexdigest()


def _read_selection(root, names):
    packages = root / "packages"
    if packages.is_symlink() or not packages.is_dir():
        raise ValueError("packages must be a real directory")
    files = {}
    for name in names:
        directory = packages / name
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError("recipe must be a real directory: " + name)
        for path in sorted(directory.rglob("*")):
            if path.is_symlink():
                raise ValueError("recipe symlink not supported: " + str(path))
            if path.is_file():
                try:
                    files[path.relative_to(root).as_posix()] = path.read_bytes().decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise ValueError("recipe is not UTF-8: " + str(path)) from exc
            elif not path.is_dir():
                raise ValueError("recipe special file not supported: " + str(path))
    return files


def apply_variant(checkout, *, dependencies=True):
    """Preflight a disposable checkout, then apply and return provenance data.

    Context errors cannot cause partial writes: every selected file is loaded,
    validated, transformed and rechecked before writing/deleting any file.
    This is not a filesystem transaction against concurrent writers or I/O
    failures. The caller must own an otherwise idle disposable checkout.
    """
    names = _selection(dependencies)
    root = Path(checkout).resolve(strict=True)
    before = _read_selection(root, names)
    after, deleted = transform(before, dependencies=dependencies)
    evidence = {
        "variantId": VARIANT_ID,
        "termuxCommitRequired": TERMUX_COMMIT,
        "runtimeRoots": list(RUNTIME_ROOTS),
        "verification": "candidate",
        "deviceTested": False,
        "deletedSubpackages": list(deleted),
        "changedFiles": sorted(p for p in before if before[p] != after.get(p)),
        "files": {
            p: {"beforeSha256": _sha(before[p].encode("utf-8")),
                "afterSha256": _sha(after[p].encode("utf-8")) if p in after else None}
            for p in sorted(before)
        },
        "sourceRecipes": {
            name: {"beforeSha256": _recipe_digest(before, name),
                   "afterSha256": _recipe_digest(after, name)}
            for name in names
        },
        "reviewNotes": list(REVIEW_NOTES),
    }
    if _read_selection(root, names) != before:
        raise ValueError("recipe tree changed during variant preflight")
    # All contexts and the full manifest passed before any side effects.
    for relative in evidence["changedFiles"]:
        path = root / relative
        if relative in after:
            path.write_bytes(after[relative].encode("utf-8"))
        else:
            # The target was just resolved/read and is a fixed manifest member.
            if path.resolve(strict=True) != root / relative:
                raise ValueError("delete target no longer matches manifest")
            path.unlink()
    return evidence
