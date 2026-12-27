// Una prueba de memoria por proceso. Escribe cada paso en CARPETA\out.jsonl y espera al archivo CARPETA\go<N>:
// así nadie mide a destiempo y los textos de la capa no se mezclan con los mensajes.
// Argumentos: prueba, carpeta, MB (múltiplo de 16, de 16 a 4096), semilla.
#include <windows.h>
#include <d3d11.h>
#include <d3d12.h>
#include <dxgi1_4.h>
#include <wrl/client.h>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <string>
#include <vector>

using Microsoft::WRL::ComPtr;
constexpr UINT kSide = 2048, kPitch = kSide * 4, kPart = kSide * kPitch, kPage = 4096;
constexpr int kRounds = 4;

std::string probe, folder;
int steps_sent;
uint32_t seed;

void Send(const std::string &step, const std::string &fields = "") {
  FILE *f = fopen((folder + "\\out.jsonl").c_str(), "ab");
  if (!f)
    ExitProcess(4);
  fprintf(f, "{\"v\":1,\"probe\":\"%s\",\"step\":\"%s\"%s}\n", probe.c_str(), step.c_str(), fields.c_str());
  fclose(f);
}

std::string Field(const char *name, uint64_t value) {
  return ",\"" + std::string(name) + "\":" + std::to_string(value);
}

std::string Hr(const char *name, HRESULT hr) { return Field(name, static_cast<uint32_t>(hr)); }

[[noreturn]] void Fail(const char *what, HRESULT hr) {
  Send("error", ",\"what\":\"" + std::string(what) + "\"" + Hr("hr", hr));
  ExitProcess(3);
}

#define TRY(name, x) if (HRESULT hr_ = (x); FAILED(hr_)) Fail(name, hr_)

// Mientras espera sigue dibujando: hay capas que solo sueltan memoria cuando llega trabajo nuevo a la gráfica.
void SendAndWait(const std::string &step, const std::string &fields, const std::function<void()> &draw) {
  Send(step, fields);
  const std::string go = folder + "\\go" + std::to_string(++steps_sent);
  while (GetFileAttributesA(go.c_str()) == INVALID_FILE_ATTRIBUTES) {
    draw();
    Sleep(8);
  }
}

// Valores que no se comprimen y distintos en cada parte, para notar también si dos se confunden.
uint32_t Value(uint32_t at, uint32_t part) {
  uint32_t x = (at + 1) * 2654435761u ^ seed ^ (part + 1) * 40503u * 65537u;
  x ^= x >> 16, x *= 0x85ebca6bu, x ^= x >> 13, x *= 0xc2b2ae35u;
  return x ^ x >> 16;
}

void Fill(void *to, size_t bytes, uint32_t part) {
  auto *p = static_cast<uint32_t *>(to);
  for (size_t i = 0; i < bytes / 4; i++)
    p[i] = Value(static_cast<uint32_t>(i), part);
}

bool Same(const void *from, size_t row, size_t rows, size_t pitch, uint32_t part) {
  for (size_t y = 0; y < rows; y++) {
    auto *p = reinterpret_cast<const uint32_t *>(static_cast<const char *>(from) + y * pitch);
    for (size_t x = 0; x < row / 4; x++)
      if (p[x] != Value(static_cast<uint32_t>(y * row / 4 + x), part))
        return false;
  }
  return true;
}

std::string Restored(HRESULT hr, UINT count, UINT answered, UINT changed, UINT damaged) {
  return Hr("hr", hr) + Field("count", count) + Field("answered", answered) + Field("changed", changed) + Field("damaged", damaged);
}

int MemReset(UINT parts) {
  auto idle = [] {};
  SendAndWait("empty", "", idle);
  auto alloc = [](size_t bytes) {
    auto *p = static_cast<char *>(VirtualAlloc(nullptr, bytes, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE));
    if (!p)
      Fail("VirtualAlloc", HRESULT_FROM_WIN32(GetLastError()));
    return p;
  };
  const size_t size = static_cast<size_t>(parts) * kPart;
  char *block = alloc(size);
  // Una página de Windows dentro de una del Mac, que es cuatro veces mayor: soltarla no puede tocar a sus vecinas.
  char *small = alloc(16 * kPage);
  for (UINT i = 0; i < parts; i++)
    Fill(block + static_cast<size_t>(i) * kPart, kPart, i);
  for (UINT i = 0; i < 16; i++)
    Fill(small + i * kPage, kPage, 1000 + i);
  SendAndWait("filled", "", idle);
  auto reset = [](char *at, size_t bytes, DWORD kind) {
    return VirtualAlloc(at, bytes, kind, PAGE_READWRITE) ? S_OK : HRESULT_FROM_WIN32(GetLastError());
  };
  HRESULT hr = reset(block, size, MEM_RESET);
  if (SUCCEEDED(hr))
    hr = reset(small + 5 * kPage, kPage, MEM_RESET);
  SendAndWait("released", Hr("hr", hr), idle);
  UINT changed = 0, damaged = 0;
  // Que UNDO falle es legal y dice que se perdió; que responda bien promete que todo sigue ahí.
  if (SUCCEEDED(reset(block, size, MEM_RESET_UNDO)))
    for (UINT i = 0; i < parts; i++)
      changed += !Same(block + static_cast<size_t>(i) * kPart, kPart, 1, kPart, i);
  for (UINT i = 0; i < 16; i++)
    damaged += i != 5 && !Same(small + i * kPage, kPage, 1, kPage, 1000 + i);
  // La memoria tiene que seguir sirviendo después.
  for (UINT i = 0; i < parts; i++)
    Fill(block + static_cast<size_t>(i) * kPart, kPart, 2000 + i);
  for (UINT i = 0; i < parts; i++)
    damaged += !Same(block + static_cast<size_t>(i) * kPart, kPart, 1, kPart, 2000 + i);
  Send("restored", Restored(S_OK, parts, parts, changed, damaged));
  return 0;
}

struct Eleven {
  ComPtr<ID3D11Device> device;
  ComPtr<ID3D11DeviceContext> context;
  ComPtr<ID3D11RenderTargetView> view;
  ComPtr<ID3D11Query> query;
  int frame = 0;

  Eleven() {
    TRY("D3D11CreateDevice", D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION, &device, nullptr, &context));
    D3D11_TEXTURE2D_DESC desc{64, 64, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET, 0, 0};
    ComPtr<ID3D11Texture2D> target;
    TRY("CreateTexture2D", device->CreateTexture2D(&desc, nullptr, &target));
    TRY("CreateRenderTargetView", device->CreateRenderTargetView(target.Get(), nullptr, &view));
    D3D11_QUERY_DESC q{D3D11_QUERY_EVENT, 0};
    TRY("CreateQuery", device->CreateQuery(&q, &query));
  }

  void Draw() {
    const float color[4] = {(frame++ % 100) / 100.f, 0, 0, 1};
    context->ClearRenderTargetView(view.Get(), color);
    context->End(query.Get());
    context->Flush();
    BOOL ready = FALSE;
    for (int i = 0; i < 5000; i++) {
      const HRESULT hr = context->GetData(query.Get(), &ready, sizeof ready, 0);
      if (hr == S_OK)
        return;
      TRY("GetData", hr);
      Sleep(1);
    }
    Fail("GPU wait", HRESULT_FROM_WIN32(ERROR_TIMEOUT));
  }

  ComPtr<ID3D11Resource> Make(bool texture, bool staging, const void *data) {
    ComPtr<ID3D11Resource> out;
    const D3D11_SUBRESOURCE_DATA init{data, kPitch, 0};
    const D3D11_USAGE usage = staging ? D3D11_USAGE_STAGING : D3D11_USAGE_DEFAULT;
    const UINT access = staging ? D3D11_CPU_ACCESS_READ : 0;
    if (texture) {
      D3D11_TEXTURE2D_DESC desc{kSide, kSide, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, usage, staging ? 0u : D3D11_BIND_SHADER_RESOURCE, access, 0};
      ComPtr<ID3D11Texture2D> t;
      TRY("CreateTexture2D", device->CreateTexture2D(&desc, data ? &init : nullptr, &t));
      out = t;
    } else {
      D3D11_BUFFER_DESC desc{kPart, usage, staging ? 0u : D3D11_BIND_VERTEX_BUFFER, access, 0, 0};
      ComPtr<ID3D11Buffer> b;
      TRY("CreateBuffer", device->CreateBuffer(&desc, data ? &init : nullptr, &b));
      out = b;
    }
    return out;
  }
};

int Offer(UINT parts, bool texture) {
  Eleven gpu;
  ComPtr<IDXGIDevice2> dxgi;
  TRY("IDXGIDevice2", gpu.device.As(&dxgi));
  auto draw = [&] { gpu.Draw(); };
  SendAndWait("empty", "", draw);
  std::vector<ComPtr<ID3D11Resource>> kept;
  std::vector<ComPtr<IDXGIResource>> owners(parts);
  std::vector<IDXGIResource *> list;
  {
    std::vector<uint32_t> data(kPart / 4);
    for (UINT i = 0; i < parts; i++) {
      Fill(data.data(), kPart, i);
      kept.push_back(gpu.Make(texture, false, nullptr));
      gpu.context->UpdateSubresource(kept[i].Get(), 0, nullptr, data.data(), kPitch, 0);
      gpu.Draw();
      TRY("IDXGIResource", kept[i].As(&owners[i]));
      list.push_back(owners[i].Get());
    }
  }
  SendAndWait("filled", "", draw);
  const HRESULT offered = dxgi->OfferResources(parts, list.data(), DXGI_OFFER_RESOURCE_PRIORITY_LOW);
  gpu.Draw();
  SendAndWait("released", Hr("hr", offered), draw);
  if (FAILED(offered))
    return 0;
  constexpr BOOL kUntouched = 0x5A5A;
  std::vector<BOOL> lost(parts, kUntouched);
  const HRESULT hr = dxgi->ReclaimResources(parts, list.data(), lost.data());
  UINT answered = 0, changed = 0;
  if (SUCCEEDED(hr)) {
    ComPtr<ID3D11Resource> staging = gpu.Make(texture, true, nullptr);
    for (UINT i = 0; i < parts; i++) {
      answered += lost[i] == TRUE || lost[i] == FALSE;
      if (lost[i] != FALSE)
        continue;
      gpu.context->CopyResource(staging.Get(), kept[i].Get());
      D3D11_MAPPED_SUBRESOURCE map{};
      TRY("Map", gpu.context->Map(staging.Get(), 0, D3D11_MAP_READ, 0, &map));
      changed += !(texture ? Same(map.pData, kPitch, kSide, map.RowPitch, i) : Same(map.pData, kPart, 1, kPart, i));
      gpu.context->Unmap(staging.Get(), 0);
    }
  }
  Send("restored", Restored(hr, parts, answered, changed, 0));
  return 0;
}

int Destroy11(UINT parts) {
  Eleven gpu;
  auto draw = [&] { gpu.Draw(); };
  for (int i = 0; i < 5; i++)
    draw();
  SendAndWait("empty", "", draw);
  std::vector<uint32_t> data(kPart / 4);
  for (int round = 1; round <= kRounds; round++) {
    std::vector<ComPtr<ID3D11Resource>> kept;
    for (UINT i = 0; i < parts; i++) {
      Fill(data.data(), kPart, round * 1000 + i);
      kept.push_back(gpu.Make(true, false, data.data()));
    }
    for (int i = 0; i < 5; i++)
      draw();
    if (round == kRounds)
      SendAndWait("filled", "", draw);
    kept.clear();
    for (int i = 0; i < 40; i++)
      draw();
  }
  SendAndWait("released", Hr("hr", S_OK), draw);
  return 0;
}

struct Twelve {
  ComPtr<ID3D12Device> device;
  ComPtr<ID3D12CommandQueue> queue;
  ComPtr<ID3D12CommandAllocator> allocator;
  ComPtr<ID3D12GraphicsCommandList> list;
  ComPtr<ID3D12Fence> fence;
  ComPtr<ID3D12Resource> transfer[2], tiny[2];  // subida, lectura; y una copia mínima que hace de dibujo
  D3D12_PLACED_SUBRESOURCE_FOOTPRINT layout{0, {DXGI_FORMAT_R8G8B8A8_UNORM, kSide, kSide, 1, kPitch}};
  UINT64 value = 0;

  Twelve() {
    TRY("D3D12CreateDevice", D3D12CreateDevice(nullptr, D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS(&device)));
    D3D12_COMMAND_QUEUE_DESC q{D3D12_COMMAND_LIST_TYPE_DIRECT, 0, D3D12_COMMAND_QUEUE_FLAG_NONE, 0};
    TRY("CreateCommandQueue", device->CreateCommandQueue(&q, IID_PPV_ARGS(&queue)));
    TRY("CreateCommandAllocator", device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&allocator)));
    TRY("CreateCommandList", device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, allocator.Get(), nullptr, IID_PPV_ARGS(&list)));
    TRY("CreateFence", device->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(&fence)));
    transfer[0] = Buffer(kPart, D3D12_HEAP_TYPE_UPLOAD, D3D12_RESOURCE_STATE_GENERIC_READ);
    transfer[1] = Buffer(kPart, D3D12_HEAP_TYPE_READBACK, D3D12_RESOURCE_STATE_COPY_DEST);
    tiny[0] = Buffer(65536, D3D12_HEAP_TYPE_UPLOAD, D3D12_RESOURCE_STATE_GENERIC_READ);
    tiny[1] = Buffer(65536, D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COPY_DEST);
  }

  ComPtr<ID3D12Resource> Create(const D3D12_RESOURCE_DESC &desc, D3D12_HEAP_TYPE type, D3D12_RESOURCE_STATES state) {
    D3D12_HEAP_PROPERTIES heap{};
    heap.Type = type;
    ComPtr<ID3D12Resource> out;
    TRY("CreateCommittedResource", device->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &desc, state, nullptr, IID_PPV_ARGS(&out)));
    return out;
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
    // si el dispositivo se pierde, el fence devuelve el valor máximo y parecería terminado
    TRY("device", device->GetDeviceRemovedReason());
    TRY("Reset", allocator->Reset());
    TRY("Reset", list->Reset(allocator.Get(), nullptr));
  }

  void Draw() {
    list->CopyBufferRegion(tiny[1].Get(), 0, tiny[0].Get(), 0, 65536);
    Run();
  }

  void Copy(ID3D12Resource *texture, bool up) {
    D3D12_TEXTURE_COPY_LOCATION a{}, b{};
    a.pResource = texture, a.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
    b.pResource = transfer[up ? 0 : 1].Get(), b.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT, b.PlacedFootprint = layout;
    list->CopyTextureRegion(up ? &a : &b, 0, 0, 0, up ? &b : &a, nullptr);
  }

  ComPtr<ID3D12Resource> Texture(uint32_t part) {
    auto out = Create({D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, kSide, kSide, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_NONE},
                      D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COPY_DEST);
    void *data = nullptr;
    const D3D12_RANGE none{0, 0};
    TRY("Map", transfer[0]->Map(0, &none, &data));
    Fill(data, kPart, part);
    transfer[0]->Unmap(0, nullptr);
    Copy(out.Get(), true);
    D3D12_RESOURCE_BARRIER barrier{};
    barrier.Transition = {out.Get(), 0, D3D12_RESOURCE_STATE_COPY_DEST, D3D12_RESOURCE_STATE_COPY_SOURCE};
    list->ResourceBarrier(1, &barrier);
    Run();
    return out;
  }

  bool Intact(ID3D12Resource *texture, uint32_t part) {
    Copy(texture, false);
    Run();
    void *data = nullptr;
    const D3D12_RANGE all{0, kPart}, none{0, 0};
    TRY("Map", transfer[1]->Map(0, &all, &data));
    const bool same = Same(data, kPitch, kSide, kPitch, part);
    transfer[1]->Unmap(0, &none);
    return same;
  }
};

int Destroy12(UINT parts) {
  Twelve gpu;
  auto draw = [&] { gpu.Draw(); };
  gpu.Intact(gpu.Texture(0).Get(), 0);
  SendAndWait("empty", "", draw);
  for (int round = 1; round <= kRounds; round++) {
    std::vector<ComPtr<ID3D12Resource>> kept;
    for (UINT i = 0; i < parts; i++)
      kept.push_back(gpu.Texture(round * 1000 + i));
    if (round == kRounds)
      SendAndWait("filled", "", draw);
    kept.clear();
    for (int i = 0; i < 40; i++)
      draw();
  }
  SendAndWait("released", Hr("hr", S_OK), draw);
  return 0;
}

// Cambia de nivel como un juego: suelta todo, unos fotogramas de pausa y carga otro igual, a un fotograma por textura.
// Hay capas que sueltan a intervalos fijos de un segundo: cada cambio cae en otro cuarto de segundo para no depender de la suerte.
int Reload(UINT parts, const std::function<ComPtr<IUnknown>(uint32_t)> &make, const std::function<void()> &draw) {
  auto frame = [&] {
    draw();
    Sleep(8);
  };
  make(0);
  for (int i = 0; i < 5; i++)
    frame();
  SendAndWait("empty", "", draw);
  std::vector<ComPtr<IUnknown>> kept;
  auto load = [&](uint32_t round) {
    for (UINT i = 0; i < parts; i++) {
      kept.push_back(make(round * 1000 + i));
      frame();
    }
  };
  load(1);
  const ULONGLONG begun = GetTickCount64();
  for (int round = 0; round < kRounds; round++) {
    // jugar un rato: que lo que quede de más sea del cambio y no de la carga anterior
    const ULONGLONG played = GetTickCount64() + 3000;
    while (GetTickCount64() < played || (GetTickCount64() - begun) % 1000 / 250 != static_cast<ULONGLONG>(round))
      frame();
    kept.clear();
    for (int i = 0; i < 10; i++)
      frame();
    load(round + 2);
  }
  SendAndWait("filled", "", draw);
  return 0;
}

int Reload11(UINT parts) {
  Eleven gpu;
  std::vector<uint32_t> data(kPart / 4);
  return Reload(parts, [&](uint32_t part) {
    Fill(data.data(), kPart, part);
    return ComPtr<IUnknown>(gpu.Make(true, false, data.data()));
  }, [&] { gpu.Draw(); });
}

int Reload12(UINT parts) {
  Twelve gpu;
  return Reload(parts, [&](uint32_t part) { return ComPtr<IUnknown>(gpu.Texture(part)); }, [&] { gpu.Draw(); });
}

int Evict12(UINT parts) {
  Twelve gpu;
  auto draw = [&] { gpu.Draw(); };
  gpu.Intact(gpu.Texture(0).Get(), 0);
  SendAndWait("empty", "", draw);
  std::vector<ComPtr<ID3D12Resource>> kept;
  std::vector<ID3D12Pageable *> list;
  for (UINT i = 0; i < parts; i++) {
    kept.push_back(gpu.Texture(i));
    list.push_back(kept[i].Get());
  }
  SendAndWait("filled", "", draw);
  const HRESULT evicted = gpu.device->Evict(parts, list.data());
  SendAndWait("released", Hr("hr", evicted), draw);
  if (FAILED(evicted))
    return 0;
  const HRESULT hr = gpu.device->MakeResident(parts, list.data());
  UINT changed = 0;
  if (SUCCEEDED(hr))
    for (UINT i = 0; i < parts; i++)
      changed += !gpu.Intact(kept[i].Get(), i);
  Send("restored", Restored(hr, parts, parts, changed, 0));
  return 0;
}

int Budget() {
  ComPtr<IDXGIFactory1> factory;
  TRY("CreateDXGIFactory1", CreateDXGIFactory1(IID_PPV_ARGS(&factory)));
  ComPtr<IDXGIAdapter1> adapter;
  TRY("EnumAdapters1", factory->EnumAdapters1(0, &adapter));
  ComPtr<IDXGIAdapter3> three;
  TRY("IDXGIAdapter3", adapter.As(&three));
  DXGI_QUERY_VIDEO_MEMORY_INFO info{};
  const HRESULT hr = three->QueryVideoMemoryInfo(0, DXGI_MEMORY_SEGMENT_GROUP_LOCAL, &info);
  HANDLE event = CreateEventW(nullptr, FALSE, FALSE, nullptr);
  if (!event)
    TRY("CreateEventW", HRESULT_FROM_WIN32(GetLastError()));
  DWORD cookie = 0;
  const HRESULT notice = three->RegisterVideoMemoryBudgetChangeNotificationEvent(event, &cookie);
  Send("budget", Hr("hr", hr) + Field("budget_mb", info.Budget >> 20) + Hr("notice_hr", notice));
  if (SUCCEEDED(notice))
    three->UnregisterVideoMemoryBudgetChangeNotification(cookie);
  CloseHandle(event);
  return 0;
}

// La versión que da el propio Wine: la de la ficha la escribe una persona y puede quedarse vieja. Vacía si no es Wine.
std::string WineVersion() {
  using GetVersion = const char *(CDECL *)();
  const FARPROC found = GetProcAddress(GetModuleHandleW(L"ntdll.dll"), "wine_get_version");
  return found ? reinterpret_cast<GetVersion>(reinterpret_cast<void *>(found))() : "";
}

int main(int argc, char **argv) {
  const unsigned long mb = argc == 5 ? strtoul(argv[3], nullptr, 10) : 0;
  if (mb < 16 || mb > 4096 || mb % 16) {
    puts("ERR usage: exam PROBE FOLDER MB SEED");
    return 2;
  }
  probe = argv[1], folder = argv[2], seed = strtoul(argv[4], nullptr, 10);
  const UINT parts = mb / 16;
  int code = 2;
  if (probe == "mem_reset")
    code = MemReset(parts);
  else if (probe == "offer_texture" || probe == "offer_buffer")
    code = Offer(parts, probe == "offer_texture");
  else if (probe == "destroy11")
    code = Destroy11(parts);
  else if (probe == "destroy12")
    code = Destroy12(parts);
  else if (probe == "reload11")
    code = Reload11(parts);
  else if (probe == "reload12")
    code = Reload12(parts);
  else if (probe == "evict12")
    code = Evict12(parts);
  else if (probe == "budget")
    code = Budget();
  if (!code)
    Send("done", ",\"wine\":\"" + WineVersion() + "\"");
  // Sin destruir nada más: los fallos al cerrar no son parte de la prueba.
  fflush(stdout);
  ExitProcess(code);
}
