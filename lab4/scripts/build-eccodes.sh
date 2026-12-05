#!/bin/sh
set -eu

version=2.44.0
work=${1:-.build}
prefix=${2:-"$work/install"}
mkdir -p "$work" "$prefix"
work=$(cd "$work" && pwd)
prefix=$(cd "$prefix" && pwd)
archive="$work/eccodes-$version.tar.gz"
source_dir="$work/eccodes-$version"
url="https://codeload.github.com/ecmwf/eccodes/tar.gz/refs/tags/$version"
if [ ! -f "$archive" ]; then
    curl -fLsS --retry 3 "$url" -o "$archive.download"
    mv "$archive.download" "$archive"
fi
printf '%s  %s\n' 9d5b01a20047eb7af2531a0aeccd60e32056d9d12790a8365844de376e631e8a "$archive" | sha256sum -c -
if [ ! -f "$source_dir/.extracted" ]; then
    case "$(uname -s)" in
        MINGW*|MSYS*)
            # The upstream tarball contains symlinks, which can require elevated privileges.
            "${PYTHON:-python}" - "$archive" "$work" <<'PY'
import shutil
import sys
import tarfile
from pathlib import Path

archive, destination = sys.argv[1:]
with tarfile.open(archive) as source:
    links = [entry for entry in source.getmembers() if entry.issym()]
    source.extractall(destination, members=(entry for entry in source if not entry.issym()), filter="data")
    for link in links:
        alias = Path(destination, link.name)
        target = alias.parent / link.linkname
        if target.is_dir():
            shutil.copytree(target, alias, dirs_exist_ok=True)
        else:
            shutil.copy2(target, alias)
PY
            ;;
        *) tar -xzf "$archive" -C "$work" ;;
    esac
    touch "$source_dir/.extracted"
fi

runtime_dir=
case "$(uname -s)" in
    MINGW*|MSYS*)
        # ecCodes 2.44 applies MSVC-only warning flags to all Windows compilers.
        sed -i '/^    # Suppress compliler warnings/,/^    ecbuild_add_c_flags("\/wd4267")/d' "$source_dir/CMakeLists.txt"
        # Windows uses 32-bit unsigned long, but this lookup table stores 64-bit masks.
        sed -i -e 's/const unsigned long nbits/const unsigned long long nbits/' \
            -e 's/const unsigned long\* n = nbits/const unsigned long long* n = nbits/' \
            "$source_dir/src/eccodes/accessor/DataG1SecondOrderGeneralExtendedPacking.cc"
        # Use the installed definitions on Windows without creating a build-tree symlink.
        sed -i 's/^if( NOT EXISTS "${CMAKE_BINARY_DIR}/if( NOT WIN32 AND NOT EXISTS "${CMAKE_BINARY_DIR}/' \
            "$source_dir/definitions/CMakeLists.txt"
        runtime_dir=$(dirname "$(command -v gcc)")
        ;;
esac

cmake -G Ninja -S "$source_dir" -B "$work/build" \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$prefix" \
    -DBUILD_SHARED_LIBS=ON -DENABLE_BUILD_TOOLS=OFF -DENABLE_FORTRAN=OFF -DENABLE_NETCDF=OFF \
    -DENABLE_JPG=ON -DENABLE_JPG_LIBOPENJPEG=ON -DENABLE_JPG_LIBJASPER=OFF \
    -DENABLE_AEC=ON -DENABLE_PNG=OFF -DENABLE_EXTRA_TESTS=OFF
cmake --build "$work/build" --target eccodes eccodes.pc-pkg-config --parallel "${BUILD_JOBS:-4}"
cmake --install "$work/build" > "$work/install.log"
if [ -n "$runtime_dir" ]; then
    for dll in libaec-0.dll libopenjp2-7.dll libgcc_s_seh-1.dll libstdc++-6.dll libwinpthread-1.dll; do
        cp "$runtime_dir/$dll" "$prefix/bin/"
    done
fi
printf 'ecCodes %s installed in %s\n' "$version" "$prefix"
