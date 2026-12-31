# llvm-mingw para x86_64: en el PATH, o make CXX=/ruta/x86_64-w64-mingw32-clang++
ifeq ($(origin CXX),default)
CXX = x86_64-w64-mingw32-clang++
endif
# el mismo compilador trae el de 32 bits al lado
CXX32 = $(subst x86_64-w64,i686-w64,$(CXX))
CXXARM64 = $(subst x86_64-w64,aarch64-w64,$(CXX))
# con otro nombre de compilador saldrían programas de 64 bits llamados «32»
NEEDS32 = @[ "$(CXX32)" != "$(CXX)" ] || { echo "set CXX32 to the i686-w64-mingw32 compiler" >&2; exit 1; }
NEEDSARM64 = @[ "$(CXXARM64)" != "$(CXX)" ] || { echo "set CXXARM64 to the aarch64-w64-mingw32 compiler" >&2; exit 1; }
# sin hora ni restos de depuración: el mismo código y compilador dan siempre los mismos bytes, y se puede comprobar
FLAGS = -std=c++20 -O2 -Wall -Wextra -static -s -Wl,--no-insert-timestamp
all: build/dxgi.dll build/known_frames.exe build/cold_memory.exe build/budget_user.exe build/exam.exe build/known_memory.exe build/practice_game.exe build/planted.exe build/gallery.exe build/demos.exe \
     build/dxgi32.dll build/exam32.exe build/known_frames32.exe build/known_memory32.exe build/demos32.exe \
     build/dxgiarm64.dll build/examarm64.exe build/known_framesarm64.exe build/known_memoryarm64.exe build/demosarm64.exe
build/dxgi.dll: wrapper/dxgi.cpp wrapper/dxgi.def
	mkdir -p build && $(CXX) $(FLAGS) -shared $^ -o $@ -ldxguid -luuid
build/dxgi32.dll: wrapper/dxgi.cpp wrapper/dxgi.def
	$(NEEDS32)
	mkdir -p build && $(CXX32) $(FLAGS) -shared $^ -o $@ -ldxguid -luuid
build/dxgiarm64.dll: wrapper/dxgi.cpp wrapper/dxgi.def
	$(NEEDSARM64)
	mkdir -p build && $(CXXARM64) $(FLAGS) -shared $^ -o $@ -ldxguid -luuid
build/%arm64.exe: probes/%.cpp
	$(NEEDSARM64)
	mkdir -p build && $(CXXARM64) $(FLAGS) $< -o $@ -ld3d11 -ld3d12 -ldxgi -ldxguid -luuid
build/planted.exe build/gallery.exe: probes/exam.cpp
build/demos.exe build/demos32.exe build/demosarm64.exe: probes/exam.cpp probes/common.hpp
build/%32.exe: probes/%.cpp
	$(NEEDS32)
	mkdir -p build && $(CXX32) $(FLAGS) $< -o $@ -ld3d11 -ld3d12 -ldxgi -ldxguid -luuid
build/%.exe: probes/%.cpp
	mkdir -p build && $(CXX) $(FLAGS) probes/$*.cpp -o $@ -ld3d11 -ld3d12 -ldxgi -ldxguid -luuid
test:
	python3 -m unittest -q
test-fast:
	python3 tools/run_tests.py
.PHONY: all test test-fast
