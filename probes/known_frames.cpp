// Presenta 600 fotogramas con tres paradas de 150 ms a propósito y 10 consultas del límite.
// Argumento: d3d11 | d3d12. La ventana nunca se muestra.
#include <windows.h>
#include <d3d11.h>
#include <d3d12.h>
#include <dxgi1_4.h>
#include <wrl/client.h>
#include <cstdio>
#include <cstring>

using Microsoft::WRL::ComPtr;
#define TRY(x) if (HRESULT hr = (x); FAILED(hr)) { printf("ERR %s %lx\n", #x, static_cast<long>(hr)); return 3; }

int main(int argc, char **argv) {
  if (argc != 2 || (strcmp(argv[1], "d3d11") && strcmp(argv[1], "d3d12"))) {
    puts("ERR usage: known_frames d3d11|d3d12");
    return 2;
  }
  const bool twelve = !strcmp(argv[1], "d3d12");
  HWND window = CreateWindowExW(WS_EX_NOACTIVATE, L"STATIC", L"memgov", WS_POPUP, 0, 0, 320, 240, nullptr, nullptr, nullptr, nullptr);
  ComPtr<IDXGIFactory4> factory;
  TRY(CreateDXGIFactory1(IID_PPV_ARGS(&factory)));
  ComPtr<IDXGIAdapter1> adapter;
  TRY(factory->EnumAdapters1(0, &adapter));

  ComPtr<ID3D11Device> d11;
  ComPtr<ID3D11DeviceContext> context;
  ComPtr<ID3D12Device> d12;
  ComPtr<ID3D12CommandQueue> queue;
  IUnknown *device;
  if (twelve) {
    TRY(D3D12CreateDevice(adapter.Get(), D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS(&d12)));
    D3D12_COMMAND_QUEUE_DESC q{D3D12_COMMAND_LIST_TYPE_DIRECT, 0, D3D12_COMMAND_QUEUE_FLAG_NONE, 0};
    TRY(d12->CreateCommandQueue(&q, IID_PPV_ARGS(&queue)));
    device = queue.Get();
  } else {
    TRY(D3D11CreateDevice(adapter.Get(), D3D_DRIVER_TYPE_UNKNOWN, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &d11, nullptr, &context));
    device = d11.Get();
  }
  DXGI_SWAP_CHAIN_DESC1 desc{320, 240, DXGI_FORMAT_R8G8B8A8_UNORM, FALSE, {1, 0}, DXGI_USAGE_RENDER_TARGET_OUTPUT, 2,
                             DXGI_SCALING_STRETCH, DXGI_SWAP_EFFECT_FLIP_DISCARD, DXGI_ALPHA_MODE_UNSPECIFIED, 0};
  ComPtr<IDXGISwapChain1> chain;
  TRY(factory->CreateSwapChainForHwnd(device, window, &desc, nullptr, nullptr, &chain));

  ComPtr<IDXGIAdapter3> three;
  TRY(adapter.As(&three));
  DXGI_QUERY_VIDEO_MEMORY_INFO info{};
  for (int i = 0; i < 10; i++)
    TRY(three->QueryVideoMemoryInfo(0, DXGI_MEMORY_SEGMENT_GROUP_LOCAL, &info));

  // un error que la capa debe seguir devolviendo igual con el wrapper puesto
  const HRESULT bad = chain->Present(99, 0);
  const DXGI_PRESENT_PARAMETERS whole{};
  int ok = 0;
  for (int i = 0; i < 600; i++) {
    Sleep(i == 200 || i == 300 || i == 400 ? 150 : 10);
    ok += i % 2 ? chain->Present(0, 0) == S_OK : chain->Present1(0, 0, &whole) == S_OK;
  }
  printf("DONE frames=%d bad=%lx budget=%s\n", ok, static_cast<long>(bad), info.Budget ? "yes" : "no");
}
