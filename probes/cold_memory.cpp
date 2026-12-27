// Guarda memoria sin usarla y la relee por trozos, uno cada 4 s, mientras presenta fotogramas. Si macOS la
// mandó al disco, ese fotograma se alarga. Entre trozo y trozo hace una parada a propósito, que no debe coincidir.
// Argumento: MB a guardar (64 a 4096). La ventana nunca se muestra.
#include <windows.h>
#include <d3d11.h>
#include <dxgi1_2.h>
#include <wrl/client.h>
#include <cstdint>
#include <cstdio>
#include <cstdlib>

using Microsoft::WRL::ComPtr;
#define TRY(x) if (HRESULT hr = (x); FAILED(hr)) { printf("ERR %s %lx\n", #x, static_cast<long>(hr)); return 3; }

double UnixMs() {
  FILETIME t;
  GetSystemTimePreciseAsFileTime(&t);
  return (((static_cast<ULONGLONG>(t.dwHighDateTime) << 32) | t.dwLowDateTime) - 116444736000000000ULL) / 1e4;
}

int main(int argc, char **argv) {
  constexpr size_t kMb = 1 << 20, kPart = 64 * kMb, kPage = 4096;
  const size_t size = argc == 2 ? strtoul(argv[1], nullptr, 10) * kMb : 0;
  if (size < kPart || size > 4096 * kMb) {
    puts("ERR usage: cold_memory MB (64-4096)");
    return 2;
  }
  auto *cold = static_cast<uint64_t *>(VirtualAlloc(nullptr, size, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE));
  if (!cold) {
    puts("ERR VirtualAlloc");
    return 3;
  }
  // valores que no se comprimen: si no, macOS los guardaría en RAM y nunca llegarían al disco
  uint64_t x = 88172645463325252ULL;
  for (size_t i = 0; i < size / 8; i++) {
    x ^= x << 13, x ^= x >> 7, x ^= x << 17;
    cold[i] = x;
  }

  HWND window = CreateWindowExW(WS_EX_NOACTIVATE, L"STATIC", L"memgov", WS_POPUP, 0, 0, 320, 240, nullptr, nullptr, nullptr, nullptr);
  ComPtr<IDXGIFactory2> factory;
  TRY(CreateDXGIFactory1(IID_PPV_ARGS(&factory)));
  ComPtr<ID3D11Device> device;
  TRY(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &device, nullptr, nullptr));
  DXGI_SWAP_CHAIN_DESC1 desc{320, 240, DXGI_FORMAT_R8G8B8A8_UNORM, FALSE, {1, 0}, DXGI_USAGE_RENDER_TARGET_OUTPUT, 2,
                             DXGI_SCALING_STRETCH, DXGI_SWAP_EFFECT_FLIP_DISCARD, DXGI_ALPHA_MODE_UNSPECIFIED, 0};
  ComPtr<IDXGISwapChain1> chain;
  TRY(factory->CreateSwapChainForHwnd(device.Get(), window, &desc, nullptr, nullptr, &chain));

  volatile uint64_t sink = 0;
  for (size_t part = 0; part < size / kPart; part++) {
    for (int frame = 0; frame < 400; frame++) {
      if (frame != 200 && frame != 399) {
        Sleep(10);
      } else {
        const double from = UnixMs();
        if (frame == 200)
          Sleep(150);
        else
          for (size_t at = part * kPart; at < (part + 1) * kPart; at += kPage)
            sink = sink + cold[at / 8];
        // la hora real de cada causa: con ella se comprueba la etiqueta que puso el observador
        printf("%s %.1f %.1f\n", frame == 200 ? "PAUSE" : "READ", from, UnixMs());
        fflush(stdout);
      }
      TRY(chain->Present(0, 0));
    }
  }
  puts("DONE");
}
