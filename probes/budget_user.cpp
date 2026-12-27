// Llena texturas según el límite de memoria (obey: la cuarta parte, hasta 1 GB) o siempre 512 MB (ignore).
// Sirve para comprobar que el simulador cambia a quien pregunta y no a quien no. La ventana nunca se muestra.
#include <windows.h>
#include <d3d11.h>
#include <dxgi1_4.h>
#include <wrl/client.h>
#include <algorithm>
#include <cstdio>
#include <cstring>
#include <vector>

using Microsoft::WRL::ComPtr;
#define TRY(x) if (HRESULT hr = (x); FAILED(hr)) { printf("ERR %s %lx\n", #x, static_cast<long>(hr)); return 3; }

int main(int argc, char **argv) {
  if (argc != 2 || (strcmp(argv[1], "obey") && strcmp(argv[1], "ignore"))) {
    puts("ERR usage: budget_user obey|ignore");
    return 2;
  }
  ComPtr<IDXGIFactory2> factory;
  TRY(CreateDXGIFactory1(IID_PPV_ARGS(&factory)));
  ComPtr<IDXGIAdapter1> adapter;
  TRY(factory->EnumAdapters1(0, &adapter));
  UINT64 mb = 512;
  if (!strcmp(argv[1], "obey")) {
    ComPtr<IDXGIAdapter3> three;
    TRY(adapter.As(&three));
    DXGI_QUERY_VIDEO_MEMORY_INFO info{};
    TRY(three->QueryVideoMemoryInfo(0, DXGI_MEMORY_SEGMENT_GROUP_LOCAL, &info));
    DXGI_ADAPTER_DESC1 desc{};
    TRY(adapter->GetDesc1(&desc));
    printf("BUDGET mb=%llu dedicated_mb=%llu\n", info.Budget >> 20, static_cast<UINT64>(desc.DedicatedVideoMemory) >> 20);
    mb = std::min<UINT64>(info.Budget >> 22, 1024);
  }
  ComPtr<ID3D11Device> device;
  ComPtr<ID3D11DeviceContext> context;
  TRY(D3D11CreateDevice(adapter.Get(), D3D_DRIVER_TYPE_UNKNOWN, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &device, nullptr, &context));
  HWND window = CreateWindowExW(WS_EX_NOACTIVATE, L"STATIC", L"memgov", WS_POPUP, 0, 0, 320, 240, nullptr, nullptr, nullptr, nullptr);
  DXGI_SWAP_CHAIN_DESC1 chain_desc{320, 240, DXGI_FORMAT_R8G8B8A8_UNORM, FALSE, {1, 0}, DXGI_USAGE_RENDER_TARGET_OUTPUT, 2,
                                   DXGI_SCALING_STRETCH, DXGI_SWAP_EFFECT_FLIP_DISCARD, DXGI_ALPHA_MODE_UNSPECIFIED, 0};
  ComPtr<IDXGISwapChain1> chain;
  TRY(factory->CreateSwapChainForHwnd(device.Get(), window, &chain_desc, nullptr, nullptr, &chain));

  std::vector<unsigned> noise(16 << 18);
  unsigned x = 2463534242u;
  for (unsigned &v : noise)
    v = x ^= x << 13, x ^= x >> 17, x ^= x << 5;
  D3D11_TEXTURE2D_DESC desc{2048, 2048, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE, 0, 0};
  std::vector<ComPtr<ID3D11Texture2D>> kept(mb / 16);
  for (auto &texture : kept) {
    TRY(device->CreateTexture2D(&desc, nullptr, &texture));
    context->UpdateSubresource(texture.Get(), 0, nullptr, noise.data(), 2048 * 4, 0);
    TRY(chain->Present(0, 0));
  }
  for (int i = 0; i < 500; i++) {
    Sleep(10);
    TRY(chain->Present(0, 0));
  }
  printf("DONE filled_mb=%llu\n", static_cast<UINT64>(kept.size()) * 16);
}
