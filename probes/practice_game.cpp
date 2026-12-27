// Juego de práctica: tiene siempre 512 MB de texturas y las cambia de una forma conocida mientras dibuja.
// Argumentos: d3d11 | d3d11-copy | d3d12, keep | levels | stream, segundos (30 a 600). La ventana nunca se muestra.
// Con levels, opcional: fotogramas de pausa entre soltar un nivel y crear el siguiente (0 a 600; si no se dice, 10).
//   d3d11 llena cada textura al crearla; d3d11-copy, después de crearla.
//   keep no suelta nada; levels lo cambia todo cada 10 s; stream cambia lo mismo, pieza a pieza.
// La carga destruye 128 MB de piezas de paso: quien no la separe creerá que keep suelta memoria.
#include <windows.h>
#include <d3d11.h>
#include <d3d12.h>
#include <dxgi1_4.h>
#include <wrl/client.h>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

using Microsoft::WRL::ComPtr;
constexpr UINT kSide = 2048, kPitch = kSide * 4, kPart = kSide * kPitch;
constexpr UINT kParts = 32, kPassing = 8;
constexpr ULONGLONG kPlayMs = 15000, kLevelMs = 10000;

[[noreturn]] void Fail(const char *what, HRESULT hr) {
  printf("ERR %s %lx\n", what, static_cast<long>(hr));
  fflush(stdout);
  ExitProcess(3);
}
#define TRY(name, x) if (HRESULT hr_ = (x); FAILED(hr_)) Fail(name, hr_)

// Valores que macOS no puede comprimir y distintos en cada pieza.
void Fill(void *to, uint32_t part) {
  auto *p = static_cast<uint32_t *>(to);
  uint32_t x = (part + 1) * 2654435761u | 1;
  for (UINT i = 0; i < kPart / 4; i++) {
    x ^= x << 13, x ^= x >> 17, x ^= x << 5;
    p[i] = x;
  }
}

struct Gpu {
  ComPtr<IDXGISwapChain1> chain;
  virtual ~Gpu() = default;
  virtual ComPtr<IUnknown> Texture(uint32_t part) = 0;
  virtual void Work() = 0;

  void Open(IUnknown *device) {
    HWND window = CreateWindowExW(WS_EX_NOACTIVATE, L"STATIC", L"memgov", WS_POPUP, 0, 0, 640, 360, nullptr, nullptr, nullptr, nullptr);
    ComPtr<IDXGIFactory4> factory;
    TRY("CreateDXGIFactory1", CreateDXGIFactory1(IID_PPV_ARGS(&factory)));
    DXGI_SWAP_CHAIN_DESC1 desc{640, 360, DXGI_FORMAT_R8G8B8A8_UNORM, FALSE, {1, 0}, DXGI_USAGE_RENDER_TARGET_OUTPUT, 2,
                               DXGI_SCALING_STRETCH, DXGI_SWAP_EFFECT_FLIP_DISCARD, DXGI_ALPHA_MODE_UNSPECIFIED, 0};
    TRY("CreateSwapChainForHwnd", factory->CreateSwapChainForHwnd(device, window, &desc, nullptr, nullptr, &chain));
  }

  void Frame() {
    MSG message;
    while (PeekMessageW(&message, nullptr, 0, 0, PM_REMOVE))
      DispatchMessageW(&message);
    Work();
    TRY("Present", chain->Present(0, 0));
    Sleep(8);
  }
};

struct Eleven final : Gpu {
  ComPtr<ID3D11Device> device;
  ComPtr<ID3D11DeviceContext> context;
  std::vector<uint32_t> data = std::vector<uint32_t>(kPart / 4);
  const bool copy;
  int frame = 0;

  explicit Eleven(bool after) : copy(after) {
    TRY("D3D11CreateDevice", D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &device, nullptr, &context));
    Open(device.Get());
  }

  ComPtr<IUnknown> Texture(uint32_t part) override {
    Fill(data.data(), part);
    const D3D11_SUBRESOURCE_DATA init{data.data(), kPitch, 0};
    const D3D11_TEXTURE2D_DESC desc{kSide, kSide, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE, 0, 0};
    ComPtr<ID3D11Texture2D> t;
    TRY("CreateTexture2D", device->CreateTexture2D(&desc, copy ? nullptr : &init, &t));
    if (copy)
      context->UpdateSubresource(t.Get(), 0, nullptr, data.data(), kPitch, 0);
    return t;
  }

  void Work() override {
    ComPtr<ID3D11Texture2D> back;
    ComPtr<ID3D11RenderTargetView> view;
    TRY("GetBuffer", chain->GetBuffer(0, IID_PPV_ARGS(&back)));
    TRY("CreateRenderTargetView", device->CreateRenderTargetView(back.Get(), nullptr, &view));
    const float color[4] = {(frame++ % 100) / 100.f, 0, 0, 1};
    context->ClearRenderTargetView(view.Get(), color);
  }
};

struct Twelve final : Gpu {
  ComPtr<ID3D12Device> device;
  ComPtr<ID3D12CommandQueue> queue;
  ComPtr<ID3D12CommandAllocator> allocator;
  ComPtr<ID3D12GraphicsCommandList> list;
  ComPtr<ID3D12Fence> fence;
  ComPtr<ID3D12Resource> upload, target;
  UINT64 value = 0;

  Twelve() {
    TRY("D3D12CreateDevice", D3D12CreateDevice(nullptr, D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS(&device)));
    const D3D12_COMMAND_QUEUE_DESC q{D3D12_COMMAND_LIST_TYPE_DIRECT, 0, D3D12_COMMAND_QUEUE_FLAG_NONE, 0};
    TRY("CreateCommandQueue", device->CreateCommandQueue(&q, IID_PPV_ARGS(&queue)));
    TRY("CreateCommandAllocator", device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&allocator)));
    TRY("CreateCommandList", device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, allocator.Get(), nullptr, IID_PPV_ARGS(&list)));
    TRY("CreateFence", device->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(&fence)));
    // antes de abrir la ventana: así la cuenta solo lleva las texturas
    upload = Buffer(kPart, D3D12_HEAP_TYPE_UPLOAD, D3D12_RESOURCE_STATE_GENERIC_READ);
    target = Buffer(65536, D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COPY_DEST);
    Open(queue.Get());
  }

  ComPtr<ID3D12Resource> Create(const D3D12_RESOURCE_DESC &desc, D3D12_HEAP_TYPE type, D3D12_RESOURCE_STATES state) {
    D3D12_HEAP_PROPERTIES heap{};
    heap.Type = type;
    ComPtr<ID3D12Resource> r;
    TRY("CreateCommittedResource", device->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &desc, state, nullptr, IID_PPV_ARGS(&r)));
    return r;
  }

  ComPtr<ID3D12Resource> Buffer(UINT64 bytes, D3D12_HEAP_TYPE type, D3D12_RESOURCE_STATES state) {
    return Create({D3D12_RESOURCE_DIMENSION_BUFFER, 0, bytes, 1, 1, 1, DXGI_FORMAT_UNKNOWN, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR, D3D12_RESOURCE_FLAG_NONE}, type, state);
  }

  void Run() {
    TRY("Close", list->Close());
    ID3D12CommandList *one[] = {list.Get()};
    queue->ExecuteCommandLists(1, one);
    TRY("Signal", queue->Signal(fence.Get(), ++value));
    for (int i = 0; fence->GetCompletedValue() < value; i++) {
      if (i == 5000)
        Fail("GPU wait", HRESULT_FROM_WIN32(ERROR_TIMEOUT));
      Sleep(1);
    }
    TRY("device", device->GetDeviceRemovedReason());
    TRY("Reset", allocator->Reset());
    TRY("Reset", list->Reset(allocator.Get(), nullptr));
  }

  ComPtr<IUnknown> Texture(uint32_t part) override {
    auto t = Create({D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, kSide, kSide, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_NONE},
                    D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COPY_DEST);
    void *to = nullptr;
    const D3D12_RANGE none{0, 0};
    TRY("Map", upload->Map(0, &none, &to));
    Fill(to, part);
    upload->Unmap(0, nullptr);
    D3D12_TEXTURE_COPY_LOCATION a{}, b{};
    a.pResource = t.Get(), a.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
    b.pResource = upload.Get(), b.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT;
    b.PlacedFootprint = {0, {DXGI_FORMAT_R8G8B8A8_UNORM, kSide, kSide, 1, kPitch}};
    list->CopyTextureRegion(&a, 0, 0, 0, &b, nullptr);
    Run();
    return t;
  }

  void Work() override {
    list->CopyBufferRegion(target.Get(), 0, upload.Get(), 0, 65536);
    Run();
  }
};

// Hora del Mac en cada paso, para cruzarla con el consumo medido desde fuera.
void Say(const char *step) {
  FILETIME now;
  GetSystemTimePreciseAsFileTime(&now);
  const ULONGLONG ticks = (static_cast<ULONGLONG>(now.dwHighDateTime) << 32) | now.dwLowDateTime;
  printf("STEP %s %.0f\n", step, (ticks - 116444736000000000ULL) / 1e4);
}

int main(int argc, char **argv) {
  const bool right = argc == 4 || argc == 5;
  const std::string api = right ? argv[1] : "", pattern = right ? argv[2] : "";
  const unsigned long seconds = right ? strtoul(argv[3], nullptr, 10) : 0;
  char *end = nullptr;
  const unsigned long pause = argc == 5 ? strtoul(argv[4], &end, 10) : 10;
  if ((api != "d3d11" && api != "d3d11-copy" && api != "d3d12") || (pattern != "keep" && pattern != "levels" && pattern != "stream")
      || seconds < 30 || seconds > 600 || (end && (end == argv[4] || *end || pattern != "levels")) || pause > 600) {
    puts("ERR usage: practice_game d3d11|d3d11-copy|d3d12 keep|levels|stream SECONDS [PAUSE_FRAMES, levels only]");
    return 2;
  }
  Gpu *gpu = api == "d3d12" ? static_cast<Gpu *>(new Twelve) : new Eleven(api == "d3d11-copy");
  uint32_t made = 0, gone = 0;
  std::vector<ComPtr<IUnknown>> parts(kParts);
  auto drop = [&](UINT i) { parts[i].Reset(), gone++; };
  auto make = [&](UINT i) { parts[i] = gpu->Texture(made++); };

  const ULONGLONG begun = GetTickCount64();
  auto elapsed = [&] { return GetTickCount64() - begun; };
  for (UINT i = 0; i < kPassing; i++) {
    make(0);
    gpu->Frame();
    drop(0);
    gpu->Frame();
  }
  for (UINT i = 0; i < kParts; i++) {
    make(i);
    gpu->Frame();
  }
  if (elapsed() > kPlayMs)
    Fail("load took too long", E_FAIL);
  uint32_t changed = 0;
  while (elapsed() < seconds * 1000) {
    gpu->Frame();
    if (pattern == "keep" || elapsed() < kPlayMs)
      continue;
    const ULONGLONG playing = elapsed() - kPlayMs;
    if (pattern == "levels" && playing / kLevelMs * kParts > changed) {
      Say("drop");
      for (UINT i = 0; i < kParts; i++)
        drop(i);
      // la pantalla de carga entre dos niveles
      for (unsigned long i = 0; i < pause; i++)
        gpu->Frame();
      Say("create");
      for (UINT i = 0; i < kParts; i++) {
        make(i);
        gpu->Frame();
      }
      Say("created");
      changed += kParts;
    } else if (pattern == "stream" && playing * kParts / kLevelMs > changed) {
      const UINT i = changed++ % kParts;
      drop(i);
      make(i);
    }
  }
  // tiempo para que la capa suelte lo último y el wrapper lo anote
  for (int i = 0; i < 60; i++)
    gpu->Frame();
  printf("DONE made_mb=%u destroyed_mb=%u\n", made * 16, gone * 16);
  fflush(stdout);
  ExitProcess(0);
}
