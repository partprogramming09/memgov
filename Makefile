# llvm-mingw para x86_64: en el PATH, o make CXX=/ruta/x86_64-w64-mingw32-clang++
ifeq ($(origin CXX),default)
CXX = x86_64-w64-mingw32-clang++
endif
# sin hora ni restos de depuración: el mismo código y compilador dan siempre los mismos bytes, y se puede comprobar
FLAGS = -std=c++20 -O2 -Wall -Wextra -static -s -Wl,--no-insert-timestamp
all: build/dxgi.dll build/known_frames.exe build/cold_memory.exe build/budget_user.exe build/exam.exe build/known_memory.exe build/practice_game.exe build/planted.exe
build/dxgi.dll: wrapper/dxgi.cpp wrapper/dxgi.def
	mkdir -p build && $(CXX) $(FLAGS) -shared $^ -o $@ -ldxguid -luuid
build/planted.exe: probes/exam.cpp
build/%.exe: probes/%.cpp
	mkdir -p build && $(CXX) $(FLAGS) probes/$*.cpp -o $@ -ld3d11 -ld3d12 -ldxgi -ldxguid -luuid
test:
	python3 -m unittest -q
.PHONY: all test
