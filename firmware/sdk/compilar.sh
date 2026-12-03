#!/bin/sh
# Compila las dos bibliotecas nativas del SDK (necesita un compilador de C++: Xcode CLT en macOS, g++ en Linux).
set -e
cd "$(dirname "$0")"
EXT=so; [ "$(uname)" = "Darwin" ] && EXT=dylib
( cd sharcasm && c++ -O2 -std=c++17 -fPIC -shared -include emu.h -o liboracle.$EXT oracle.cpp sharc_dasm.cpp )
( cd sharcsim && c++ -O2 -std=c++20 -fPIC -shared -o libsharcsim.$EXT sim.cpp sharcops_table_min.cpp )
echo "listo: sharcasm/liboracle.$EXT y sharcsim/libsharcsim.$EXT"
