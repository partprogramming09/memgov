// Crea, destruye, presta y aparta cantidades conocidas de memoria gráfica, para comprobar lo que cuenta el wrapper.
// Argumento: d3d11 | d3d12. La ventana nunca se muestra.
// Con d3d11, también «ask»: pregunta si se podría crear un buffer, sin crearlo.
// Con d3d12, también «new»: lo mismo con las funciones de ID3D12Device8 y 10; el resultado debe ser igual.
// Crea 12 texturas de 16 MB, una BC1 de 1024x1024 con todos sus niveles y un buffer de 1 MB; destruye 9 texturas.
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
  if (argc < 2 || argc > 3 || (strcmp(argv[1], "d3d11") && strcmp(argv[1], "d3d12")) ||
      (argc == 3 && strcmp(argv[2], strcmp(argv[1], "d3d12") ? "ask" : "new"))) {
    puts("ERR usage: known_memory d3d11 [ask] | d3d12 [new]");
    return 2;
  }
  const bool twelve = !strcmp(argv[1], "d3d12");
  HWND window = CreateWindowExW(WS_EX_NOACTIVATE, L"STATIC", L"memgov", WS_POPUP, 0, 0, 320, 240, nullptr, nullptr, nullptr, nullptr);
  ComPtr<IDXGIFactory4> factory;
  TRY(CreateDXGIFactory1(IID_PPV_ARGS(&factory)));
  ComPtr<ID3D11Device> d11;
  ComPtr<ID3D11DeviceContext> context;
  ComPtr<ID3D12Device> d12;
  ComPtr<ID3D12Device10> d12new;
  ComPtr<ID3D12CommandQueue> queue;
  if (twelve) {
    TRY(D3D12CreateDevice(nullptr, D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS(&d12)));
    D3D12_COMMAND_QUEUE_DESC q{D3D12_COMMAND_LIST_TYPE_DIRECT, 0, D3D12_COMMAND_QUEUE_FLAG_NONE, 0};
    TRY(d12->CreateCommandQueue(&q, IID_PPV_ARGS(&queue)));
    if (argc == 3)
      TRY(d12.As(&d12new));
  } else {
    TRY(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &d11, nullptr, &context));
  }
  DXGI_SWAP_CHAIN_DESC1 desc{320, 240, DXGI_FORMAT_R8G8B8A8_UNORM, FALSE, {1, 0}, DXGI_USAGE_RENDER_TARGET_OUTPUT, 2,
                             DXGI_SCALING_STRETCH, DXGI_SWAP_EFFECT_FLIP_DISCARD, DXGI_ALPHA_MODE_UNSPECIFIED, 0};
  ComPtr<IDXGISwapChain1> chain;
  TRY(factory->CreateSwapChainForHwnd(twelve ? static_cast<IUnknown *>(queue.Get()) : d11.Get(), window, &desc, nullptr, nullptr, &chain));
  auto frames = [&](int n) {
    for (; n; n--) {
      chain->Present(0, 0);
      Sleep(10);
    }
  };
  frames(10);

  ComPtr<IUnknown> kept[14];
  for (int i = 0; i < 13; i++) {
    const bool small = i == 12;
    const UINT side = small ? 1024 : 2048;
    const DXGI_FORMAT format = small ? DXGI_FORMAT_BC1_UNORM : DXGI_FORMAT_R8G8B8A8_UNORM;
    if (twelve) {
      const D3D12_HEAP_PROPERTIES heap{D3D12_HEAP_TYPE_DEFAULT, D3D12_CPU_PAGE_PROPERTY_UNKNOWN, D3D12_MEMORY_POOL_UNKNOWN, 0, 0};
      const D3D12_RESOURCE_DESC t{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, side, side, 1, static_cast<UINT16>(small ? 0 : 1), format, {1, 0},
                                  D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_NONE};
      ComPtr<ID3D12Resource> r;
      const D3D12_RESOURCE_DESC1 t1{t.Dimension, t.Alignment, t.Width, t.Height, t.DepthOrArraySize, t.MipLevels, t.Format, t.SampleDesc,
                                    t.Layout, t.Flags, {0, 0, 0}};
      if (!d12new) {
        TRY(d12->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &t, D3D12_RESOURCE_STATE_COPY_DEST, nullptr, IID_PPV_ARGS(&r)));
      } else if (i % 2) {
        TRY(d12new->CreateCommittedResource2(&heap, D3D12_HEAP_FLAG_NONE, &t1, D3D12_RESOURCE_STATE_COPY_DEST, nullptr, nullptr, IID_PPV_ARGS(&r)));
      } else {
        TRY(d12new->CreateCommittedResource3(&heap, D3D12_HEAP_FLAG_NONE, &t1, D3D12_BARRIER_LAYOUT_COMMON, nullptr, nullptr, 0, nullptr, IID_PPV_ARGS(&r)));
      }
      kept[i] = r;
    } else {
      const D3D11_TEXTURE2D_DESC t{side, side, small ? 0u : 1u, 1, format, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE, 0, 0};
      ComPtr<ID3D11Texture2D> r;
      TRY(d11->CreateTexture2D(&t, nullptr, &r));
      kept[i] = r;
    }
  }
  if (twelve) {
    const D3D12_HEAP_DESC block{1 << 20, {D3D12_HEAP_TYPE_DEFAULT, D3D12_CPU_PAGE_PROPERTY_UNKNOWN, D3D12_MEMORY_POOL_UNKNOWN, 0, 0}, 0,
                                D3D12_HEAP_FLAG_ALLOW_ONLY_BUFFERS};
    ComPtr<ID3D12Heap> r;
    TRY(d12->CreateHeap(&block, IID_PPV_ARGS(&r)));
    kept[13] = r;
    ComPtr<ID3D12Pageable> a, b;
    TRY(kept[0].As(&a));
    TRY(kept[1].As(&b));
    ID3D12Pageable *list[] = {a.Get(), b.Get()};
    d12->Evict(2, list);
    if (d12new) {
      ComPtr<ID3D12Fence> fence;
      TRY(d12->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(&fence)));
      TRY(d12new->EnqueueMakeResident(D3D12_RESIDENCY_FLAG_NONE, 2, list, fence.Get(), 1));
    } else {
      d12->MakeResident(2, list);
    }
  } else {
    const D3D11_BUFFER_DESC b{1 << 20, D3D11_USAGE_DEFAULT, D3D11_BIND_VERTEX_BUFFER, 0, 0, 0};
    ComPtr<ID3D11Buffer> r;
    TRY(d11->CreateBuffer(&b, nullptr, &r));
    kept[13] = r;
    // aparte, porque la DXMT de CrossOver 26.3 se cierra con esta pregunta
    if (argc == 3)
      d11->CreateBuffer(&b, nullptr, nullptr);
    ComPtr<IDXGIDevice2> dxgi;
    TRY(d11.As(&dxgi));
    ComPtr<IDXGIResource> one, two;
    TRY(kept[0].As(&one));
    TRY(kept[1].As(&two));
    IDXGIResource *list[] = {one.Get(), two.Get()};
    BOOL lost[2];
    dxgi->OfferResources(2, list, DXGI_OFFER_RESOURCE_PRIORITY_LOW);
    dxgi->ReclaimResources(2, list, lost);
  }
  frames(20);
  for (int i = 0; i < 9; i++)
    kept[i].Reset();
  frames(100);
  puts("DONE");
  fflush(stdout);
  // sin destruir lo que queda: así el resultado esperado es fijo
  ExitProcess(0);
}
