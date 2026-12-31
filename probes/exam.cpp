// Una prueba de memoria por proceso. Escribe cada paso en CARPETA\out.jsonl y espera al archivo CARPETA\go<N>:
// así nadie mide a destiempo y los textos de la capa no se mezclan con los mensajes.
// Argumentos: prueba, carpeta, MB (múltiplo de 16, de 16 a 4096), semilla.
#include <windows.h>
#include <d3d11.h>
#include <d3d12.h>
#include <d3dcompiler.h>
#include <dxgi1_4.h>
#include <wrl/client.h>
#include <algorithm>
#include <cmath>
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
  // sin carpeta, a la pantalla: la galería no tiene a nadie midiendo
  FILE *f = folder.empty() ? stdout : fopen((folder + "\\out.jsonl").c_str(), "ab");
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
  // Páginas de solo lectura: MEM_RESET no mira la protección que se le pasa, así que no puede cambiarla.
  char *locked = alloc(16 * kPage);
  Fill(locked, 16 * kPage, 3000);
  DWORD before = 0;
  if (!VirtualProtect(locked, 16 * kPage, PAGE_READONLY, &before))
    Fail("VirtualProtect", HRESULT_FROM_WIN32(GetLastError()));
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
  // rechazarlas no se juzga: Microsoft no aclara si valen
  reset(locked, 16 * kPage, MEM_RESET);
  SendAndWait("released", Hr("hr", hr), idle);
  UINT changed = 0, damaged = 0;
  MEMORY_BASIC_INFORMATION now{};
  const bool unlocked = !VirtualQuery(locked, &now, sizeof now) || now.Protect != PAGE_READONLY || now.State != MEM_COMMIT;
  // Que UNDO falle es legal y dice que se perdió; que responda bien promete que todo sigue ahí.
  if (SUCCEEDED(reset(block, size, MEM_RESET_UNDO)))
    for (UINT i = 0; i < parts; i++)
      changed += !Same(block + static_cast<size_t>(i) * kPart, kPart, 1, kPart, i);
  for (UINT i = 0; i < 16; i++)
    damaged += i != 5 && !Same(small + i * kPage, kPage, 1, kPage, 1000 + i);
  // La memoria tiene que seguir sirviendo después.
  for (UINT i = 0; i < parts; i++)
    Fill(block + static_cast<size_t>(i) * kPart, kPart, 2000 + i);
  // Y volver a contar: si macOS no la ve, el juego ocupa más de lo que nadie sabe.
  SendAndWait("rewritten", Field("unlocked", unlocked), idle);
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

// Lo que un juego presta a la capa y luego pide de vuelta.
struct Lender {
  static constexpr BOOL kUntouched = 0x5A5A;  // si sigue ahí, la capa no contestó
  Eleven gpu;
  ComPtr<IDXGIDevice2> dxgi;
  bool texture;
  std::vector<ComPtr<ID3D11Resource>> kept;
  std::vector<ComPtr<IDXGIResource>> owners;
  std::vector<IDXGIResource *> list;
  std::vector<BOOL> lost;
  ComPtr<ID3D11Resource> staging;

  explicit Lender(bool pictures) : texture(pictures) { TRY("IDXGIDevice2", gpu.device.As(&dxgi)); }

  void Make(UINT parts) {
    std::vector<uint32_t> data(kPart / 4);
    owners.resize(parts);
    for (UINT i = 0; i < parts; i++) {
      Fill(data.data(), kPart, i);
      kept.push_back(gpu.Make(texture, false, nullptr));
      gpu.context->UpdateSubresource(kept[i].Get(), 0, nullptr, data.data(), kPitch, 0);
      gpu.Draw();
      TRY("IDXGIResource", kept[i].As(&owners[i]));
      list.push_back(owners[i].Get());
    }
  }

  HRESULT Lend() {
    const HRESULT hr = dxgi->OfferResources(static_cast<UINT>(list.size()), list.data(), DXGI_OFFER_RESOURCE_PRIORITY_LOW);
    gpu.Draw();
    return hr;
  }

  HRESULT AskBack() {
    lost.assign(list.size(), kUntouched);
    return dxgi->ReclaimResources(static_cast<UINT>(list.size()), list.data(), lost.data());
  }

  bool Intact(UINT i) {
    if (!staging)
      staging = gpu.Make(texture, true, nullptr);
    gpu.context->CopyResource(staging.Get(), kept[i].Get());
    D3D11_MAPPED_SUBRESOURCE map{};
    TRY("Map", gpu.context->Map(staging.Get(), 0, D3D11_MAP_READ, 0, &map));
    const bool same = texture ? Same(map.pData, kPitch, kSide, map.RowPitch, i) : Same(map.pData, kPart, 1, kPart, i);
    gpu.context->Unmap(staging.Get(), 0);
    return same;
  }
};

int Offer(UINT parts, bool texture) {
  Lender lender(texture);
  auto draw = [&] { lender.gpu.Draw(); };
  SendAndWait("empty", "", draw);
  lender.Make(parts);
  SendAndWait("filled", "", draw);
  const HRESULT offered = lender.Lend();
  SendAndWait("released", Hr("hr", offered), draw);
  if (FAILED(offered))
    return 0;
  const HRESULT hr = lender.AskBack();
  UINT answered = 0, changed = 0;
  for (UINT i = 0; SUCCEEDED(hr) && i < parts; i++) {
    answered += lender.lost[i] != Lender::kUntouched;
    // solo se comprueba lo que dice que sigue intacto: es lo único que promete
    changed += lender.lost[i] == FALSE && !lender.Intact(i);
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

  // ¿Falta memoria de verdad? 64 MB son mucho más que lo que se acaba de negar.
  HRESULT Spare() {
    const D3D12_HEAP_PROPERTIES heap{D3D12_HEAP_TYPE_DEFAULT, D3D12_CPU_PAGE_PROPERTY_UNKNOWN, D3D12_MEMORY_POOL_UNKNOWN, 0, 0};
    const D3D12_RESOURCE_DESC big{D3D12_RESOURCE_DIMENSION_BUFFER, 0, 64 << 20, 1, 1, 1, DXGI_FORMAT_UNKNOWN, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR, D3D12_RESOURCE_FLAG_NONE};
    ComPtr<ID3D12Resource> extra;
    return device->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &big, D3D12_RESOURCE_STATE_COMMON, nullptr, IID_PPV_ARGS(&extra));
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

  void Turn(ID3D12Resource *which, D3D12_RESOURCE_STATES before, D3D12_RESOURCE_STATES after) {
    D3D12_RESOURCE_BARRIER barrier{};
    barrier.Transition = {which, D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES, before, after};
    list->ResourceBarrier(1, &barrier);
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
    Turn(out.Get(), D3D12_RESOURCE_STATE_COPY_DEST, D3D12_RESOURCE_STATE_COPY_SOURCE);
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

ComPtr<ID3DBlob> Compile(const std::string &text, const char *kind = "cs_5_0") {
  // se busca al usarlo: si faltara, solo fallarían las pruebas con shaders y no todas
  static const FARPROC found = [] {
    const HMODULE library = LoadLibraryW(L"d3dcompiler_47.dll");
    return library ? GetProcAddress(library, "D3DCompile") : nullptr;
  }();
  if (!found)
    Fail("d3dcompiler_47", HRESULT_FROM_WIN32(GetLastError()));
  ComPtr<ID3DBlob> code, errors;
  TRY("D3DCompile", reinterpret_cast<pD3DCompile>(reinterpret_cast<void *>(found))(text.data(), text.size(), nullptr, nullptr, nullptr, "main", kind, 0, 0, &code, &errors));
  return code;
}

// Tres vueltas iguales tras una de calentamiento: lo que crece en todas no tiene un tope a la vista.
int Laps(UINT count, const std::function<void(UINT)> &lap, const std::function<void()> &draw) {
  const std::string n = Field("count", count);
  lap(0);
  SendAndWait("start", n, draw);
  for (UINT i = 1; i <= 3; i++) {
    lap(i);
    SendAndWait("lap" + std::to_string(i), n, draw);
  }
  return 0;
}

// los de DX12 son menos: hay capas que tardan 0,1 s en cada uno
UINT cycle_count = 400, shader11_count = 200, shader12_count = 100;
constexpr UINT kSmall = 256;

// Lo que un juego crea y suelta sin parar, pequeño y variado: una fuga de pocos KB solo se nota tras cientos de veces.
int Cycles11() {
  Eleven gpu;
  auto device = gpu.device;
  std::vector<uint32_t> data(kSmall * kSmall);
  Fill(data.data(), data.size() * 4, 0);
  auto once = [&](UINT i) {
    data[0] = i;
    const D3D11_SUBRESOURCE_DATA init{data.data(), kSmall * 4, 0};
    const D3D11_BUFFER_DESC vertices{65536, D3D11_USAGE_DEFAULT, D3D11_BIND_VERTEX_BUFFER, 0, 0, 0};
    const D3D11_TEXTURE2D_DESC picture{kSmall, kSmall, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE | D3D11_BIND_RENDER_TARGET, 0, 0};
    const D3D11_QUERY_DESC question{D3D11_QUERY_TIMESTAMP, 0};
    D3D11_SAMPLER_DESC sampler{};
    sampler.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR, sampler.AddressU = sampler.AddressV = sampler.AddressW = D3D11_TEXTURE_ADDRESS_WRAP;
    sampler.ComparisonFunc = D3D11_COMPARISON_NEVER, sampler.MaxLOD = D3D11_FLOAT32_MAX, sampler.MaxAnisotropy = 1;
    ComPtr<ID3D11Buffer> buffer;
    ComPtr<ID3D11Texture2D> texture;
    ComPtr<ID3D11ShaderResourceView> read;
    ComPtr<ID3D11RenderTargetView> write;
    ComPtr<ID3D11Query> query;
    ComPtr<ID3D11SamplerState> state;
    ComPtr<ID3D11DeviceContext> later;
    ComPtr<ID3D11CommandList> commands;
    TRY("CreateBuffer", device->CreateBuffer(&vertices, &init, &buffer));
    TRY("CreateTexture2D", device->CreateTexture2D(&picture, &init, &texture));
    TRY("CreateShaderResourceView", device->CreateShaderResourceView(texture.Get(), nullptr, &read));
    TRY("CreateRenderTargetView", device->CreateRenderTargetView(texture.Get(), nullptr, &write));
    TRY("CreateQuery", device->CreateQuery(&question, &query));
    TRY("CreateSamplerState", device->CreateSamplerState(&sampler, &state));
    TRY("CreateDeferredContext", device->CreateDeferredContext(0, &later));
    const float color[4] = {0, (i % 100) / 100.f, 0, 1};
    later->ClearRenderTargetView(write.Get(), color);
    TRY("FinishCommandList", later->FinishCommandList(FALSE, &commands));
    gpu.context->ExecuteCommandList(commands.Get(), FALSE);
    gpu.context->End(query.Get());
    gpu.Draw();
  };
  return Laps(cycle_count, [&](UINT) {
    for (UINT i = 0; i < cycle_count; i++)
      once(i);
  }, [&] { gpu.Draw(); });
}

int Cycles12() {
  Twelve gpu;
  auto device = gpu.device;
  auto once = [&](UINT i) {
    const D3D12_DESCRIPTOR_HEAP_DESC targets{D3D12_DESCRIPTOR_HEAP_TYPE_RTV, 4, D3D12_DESCRIPTOR_HEAP_FLAG_NONE, 0}, views{D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV, 64, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE, 0};
    const D3D12_QUERY_HEAP_DESC times{D3D12_QUERY_HEAP_TYPE_TIMESTAMP, 16, 0};
    ComPtr<ID3D12DescriptorHeap> target, view;
    ComPtr<ID3D12QueryHeap> time;
    ComPtr<ID3D12CommandAllocator> allocator;
    ComPtr<ID3D12GraphicsCommandList> list;
    ComPtr<ID3D12Fence> fence;
    auto texture = gpu.Create({D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, kSmall, kSmall, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET},
                              D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_RENDER_TARGET);
    auto buffer = gpu.Buffer(65536, D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COPY_DEST);
    TRY("CreateDescriptorHeap", device->CreateDescriptorHeap(&targets, IID_PPV_ARGS(&target)));
    TRY("CreateDescriptorHeap", device->CreateDescriptorHeap(&views, IID_PPV_ARGS(&view)));
    TRY("CreateQueryHeap", device->CreateQueryHeap(&times, IID_PPV_ARGS(&time)));
    TRY("CreateFence", device->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(&fence)));
    TRY("CreateCommandAllocator", device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&allocator)));
    TRY("CreateCommandList", device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, allocator.Get(), nullptr, IID_PPV_ARGS(&list)));
    const auto at = target->GetCPUDescriptorHandleForHeapStart();
    device->CreateRenderTargetView(texture.Get(), nullptr, at);
    device->CreateShaderResourceView(texture.Get(), nullptr, view->GetCPUDescriptorHandleForHeapStart());
    const float color[4] = {0, (i % 100) / 100.f, 0, 1};
    list->ClearRenderTargetView(at, color, 0, nullptr);
    list->EndQuery(time.Get(), D3D12_QUERY_TYPE_TIMESTAMP, 0);
    list->CopyBufferRegion(buffer.Get(), 0, gpu.tiny[0].Get(), 0, 65536);
    TRY("Close", list->Close());
    ID3D12CommandList *one[] = {list.Get()};
    gpu.queue->ExecuteCommandLists(1, one);
    TRY("Signal", gpu.queue->Signal(fence.Get(), 1));
    // Run espera a la gráfica: al salir de aquí ya nadie usa lo que se suelta
    gpu.Draw();
  };
  return Laps(cycle_count, [&](UINT) {
    for (UINT i = 0; i < cycle_count; i++)
      once(i);
  }, [&] { gpu.Draw(); });
}

// Unas 15 líneas de cuentas distintas en cada uno. La semilla los cambia de una vez a otra: si no, el disco ya los tendría.
std::string Shader(uint32_t n) {
  std::string text = "RWByteAddressBuffer seen : register(u0);\n[numthreads(1, 1, 1)] void main(uint3 id : SV_DispatchThreadID) {\n  float4 v = id.xyzx + 1.5;\n";
  for (uint32_t i = 0; i < 15; i++)
    text += "  v = sin(v * " + std::to_string(Value(i, n) % 100000) + ".25) + v.yzwx * " + std::to_string(i + 1) + ".5;\n";
  return text + "  seen.Store4(0, asuint(v));\n}\n";
}

// Se compilan todos antes de medir, para no contar la memoria del compilador, que es de Wine.
std::vector<ComPtr<ID3DBlob>> Shaders(UINT count) {
  std::vector<ComPtr<ID3DBlob>> out;
  for (UINT i = 0; i < 4 * count; i++)
    out.push_back(Compile(Shader(i)));
  return out;
}

int Shaders11() {
  Eleven gpu;
  const auto code = Shaders(shader11_count);
  const D3D11_BUFFER_DESC desc{64, D3D11_USAGE_DEFAULT, D3D11_BIND_UNORDERED_ACCESS, 0, D3D11_RESOURCE_MISC_BUFFER_ALLOW_RAW_VIEWS, 0};
  D3D11_UNORDERED_ACCESS_VIEW_DESC raw{DXGI_FORMAT_R32_TYPELESS, D3D11_UAV_DIMENSION_BUFFER, {}};
  raw.Buffer = {0, 16, D3D11_BUFFER_UAV_FLAG_RAW};
  ComPtr<ID3D11Buffer> buffer;
  ComPtr<ID3D11UnorderedAccessView> view;
  TRY("CreateBuffer", gpu.device->CreateBuffer(&desc, nullptr, &buffer));
  TRY("CreateUnorderedAccessView", gpu.device->CreateUnorderedAccessView(buffer.Get(), &raw, &view));
  gpu.context->CSSetUnorderedAccessViews(0, 1, view.GetAddressOf(), nullptr);
  return Laps(shader11_count, [&](UINT lap) {
    std::vector<ComPtr<ID3D11ComputeShader>> kept(shader11_count);
    for (UINT i = 0; i < shader11_count; i++) {
      auto &blob = code[lap * shader11_count + i];
      TRY("CreateComputeShader", gpu.device->CreateComputeShader(blob->GetBufferPointer(), blob->GetBufferSize(), nullptr, &kept[i]));
      gpu.context->CSSetShader(kept[i].Get(), nullptr, 0);
      gpu.context->Dispatch(1, 1, 1);
      gpu.Draw();
    }
    gpu.context->CSSetShader(nullptr, nullptr, 0);
  }, [&] { gpu.Draw(); });
}

int Shaders12() {
  Twelve gpu;
  const auto code = Shaders(shader12_count);
  D3D12_ROOT_PARAMETER part{};
  part.ParameterType = D3D12_ROOT_PARAMETER_TYPE_UAV;
  const D3D12_ROOT_SIGNATURE_DESC layout{1, &part, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_NONE};
  ComPtr<ID3DBlob> signature, errors;
  ComPtr<ID3D12RootSignature> root;
  TRY("D3D12SerializeRootSignature", D3D12SerializeRootSignature(&layout, D3D_ROOT_SIGNATURE_VERSION_1, &signature, &errors));
  TRY("CreateRootSignature", gpu.device->CreateRootSignature(0, signature->GetBufferPointer(), signature->GetBufferSize(), IID_PPV_ARGS(&root)));
  auto seen = gpu.Create({D3D12_RESOURCE_DIMENSION_BUFFER, 0, 65536, 1, 1, 1, DXGI_FORMAT_UNKNOWN, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS},
                         D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COMMON);
  return Laps(shader12_count, [&](UINT lap) {
    std::vector<ComPtr<ID3D12PipelineState>> kept(shader12_count);
    for (UINT i = 0; i < shader12_count; i++) {
      auto &blob = code[lap * shader12_count + i];
      D3D12_COMPUTE_PIPELINE_STATE_DESC desc{};
      desc.pRootSignature = root.Get(), desc.CS = {blob->GetBufferPointer(), blob->GetBufferSize()};
      TRY("CreateComputePipelineState", gpu.device->CreateComputePipelineState(&desc, IID_PPV_ARGS(&kept[i])));
      gpu.list->SetComputeRootSignature(root.Get());
      gpu.list->SetPipelineState(kept[i].Get());
      gpu.list->SetComputeRootUnorderedAccessView(0, seen->GetGPUVirtualAddress());
      gpu.list->Dispatch(1, 1, 1);
      gpu.Run();
    }
  }, [&] { gpu.Draw(); });
}

UINT pipeline12_count = 6144;

// Pipelines gráficos vivos sin y con input layout: atrapa el coste por PSO con layout (como en Monster Hunter Rise, PR #833) y fugas al soltarlos.
int Pipelines12() {
  Twelve gpu;
  auto draw = [&] { gpu.Draw(); };
  const auto vs = Compile(
      "cbuffer c : register(b0) { uint v; };\n"
      "float4 main(uint i : SV_VertexID) : SV_Position { return float4((i & 1) ? 1.0f : -1.0f, (i >> 1) ? 1.0f : -1.0f, 0.0f, 1.0f); }\n",
      "vs_5_0");
  const auto ps = Compile(
      "cbuffer c : register(b0) { uint v; };\n"
      "float4 main() : SV_Target { return float4(v * 0.001f, 0.5f, 0.9f, 1.0f); }\n",
      "ps_5_0");
  D3D12_ROOT_PARAMETER param{};
  param.ParameterType = D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS;
  param.Constants = {0, 0, 1};
  const D3D12_ROOT_SIGNATURE_DESC layout{1, &param, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_ALLOW_INPUT_ASSEMBLER_INPUT_LAYOUT};
  ComPtr<ID3DBlob> signature, errors;
  ComPtr<ID3D12RootSignature> root;
  TRY("D3D12SerializeRootSignature", D3D12SerializeRootSignature(&layout, D3D_ROOT_SIGNATURE_VERSION_1, &signature, &errors));
  TRY("CreateRootSignature", gpu.device->CreateRootSignature(0, signature->GetBufferPointer(), signature->GetBufferSize(), IID_PPV_ARGS(&root)));
  const D3D12_INPUT_ELEMENT_DESC elems[3] = {
      {"POSITION", 0, DXGI_FORMAT_R32G32B32_FLOAT, 0, 0, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
      {"NORMAL", 0, DXGI_FORMAT_R32G32B32_FLOAT, 0, 12, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
      {"TEXCOORD", 0, DXGI_FORMAT_R32G32_FLOAT, 0, 24, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
  };
  auto make = [&](INT bias, UINT inputs) {
    D3D12_GRAPHICS_PIPELINE_STATE_DESC desc{};
    desc.pRootSignature = root.Get();
    desc.VS = {vs->GetBufferPointer(), vs->GetBufferSize()};
    desc.PS = {ps->GetBufferPointer(), ps->GetBufferSize()};
    desc.BlendState.RenderTarget[0].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
    desc.SampleMask = ~0u, desc.SampleDesc.Count = 1;
    desc.RasterizerState.FillMode = D3D12_FILL_MODE_SOLID;
    desc.RasterizerState.CullMode = D3D12_CULL_MODE_NONE;
    desc.RasterizerState.DepthBias = bias;
    desc.InputLayout = {inputs ? elems : nullptr, inputs};
    desc.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
    desc.NumRenderTargets = 1, desc.RTVFormats[0] = DXGI_FORMAT_R8G8B8A8_UNORM;
    ComPtr<ID3D12PipelineState> pso;
    TRY("CreateGraphicsPipelineState", gpu.device->CreateGraphicsPipelineState(&desc, IID_PPV_ARGS(&pso)));
    return pso;
  };
  // Calentamiento antes de medir: crea los objetos compartidos que los demás reutilizan.
  auto warm_plain = make(-1, 0);
  auto warm_layout = make(-2, 3);
  draw();
  SendAndWait("empty", "", draw);
  std::vector<ComPtr<ID3D12PipelineState>> plain(pipeline12_count);
  for (UINT i = 0; i < pipeline12_count; i++)
    plain[i] = make(static_cast<INT>(i + 1), 0);
  draw();
  SendAndWait("plain", Field("count", pipeline12_count), draw);
  std::vector<ComPtr<ID3D12PipelineState>> with_layout(pipeline12_count);
  for (UINT i = 0; i < pipeline12_count; i++)
    with_layout[i] = make(static_cast<INT>(pipeline12_count + i + 1), 3);
  draw();
  SendAndWait("filled", "", draw);
  with_layout.clear();
  plain.clear();
  draw();
  SendAndWait("lap1", Field("count", 2 * pipeline12_count), draw);
  for (UINT lap = 2; lap <= 3; lap++) {
    {
      std::vector<ComPtr<ID3D12PipelineState>> lap_plain(pipeline12_count);
      std::vector<ComPtr<ID3D12PipelineState>> lap_layout(pipeline12_count);
      const INT base_bias = static_cast<INT>(lap * 2 * pipeline12_count);
      for (UINT i = 0; i < pipeline12_count; i++)
        lap_plain[i] = make(base_bias + static_cast<INT>(i + 1), 0);
      for (UINT i = 0; i < pipeline12_count; i++)
        lap_layout[i] = make(base_bias + static_cast<INT>(pipeline12_count + i + 1), 3);
      draw();
    }
    draw();
    SendAndWait("lap" + std::to_string(lap), Field("count", 2 * pipeline12_count), draw);
  }
  return 0;
}

// Lo que Microsoft deja poner a la vez en un heap de samplers; en un M1 o M2, Metal solo distingue 1024 y al pasarse no avisa.
UINT sampler_count = 2048;
constexpr UINT kGroup = 16, kTop = 1024, kMips = 9;

// Todos distintos de verdad: cada uno lee otra mezcla de niveles (de 1/32 en 1/32) o cae en otra columna o fila.
D3D12_SAMPLER_DESC SamplerAt(UINT i) {
  constexpr D3D12_TEXTURE_ADDRESS_MODE modes[] = {D3D12_TEXTURE_ADDRESS_MODE_WRAP, D3D12_TEXTURE_ADDRESS_MODE_MIRROR, D3D12_TEXTURE_ADDRESS_MODE_CLAMP};
  D3D12_SAMPLER_DESC desc{};
  desc.Filter = D3D12_FILTER_MIN_MAG_POINT_MIP_LINEAR;
  desc.AddressU = modes[i % 3], desc.AddressV = modes[i / 3 % 3], desc.AddressW = D3D12_TEXTURE_ADDRESS_MODE_CLAMP;
  desc.ComparisonFunc = D3D12_COMPARISON_FUNC_NEVER;
  desc.MinLOD = i / 9 / 32.f, desc.MaxLOD = D3D12_FLOAT32_MAX;
  return desc;
}

// La textura dice en cada punto su nivel, su columna y su fila (de 1 a 4). Leída en 1,375, cada modo cae en otra columna.
bool ReadRight(const float *got, UINT i) {
  constexpr float cell[] = {2, 3, 4};
  // el vecino más parecido está a 1/32; redondear a 1/64, como la gráfica, es legítimo
  return std::fabs(got[0] - i / 9 / 32.f) < 7 / 256.f && std::fabs(got[1] - cell[i % 3]) < .1f && std::fabs(got[2] - cell[i / 3 % 3]) < .1f;
}

constexpr char kReadAll[] = R"(
Texture2D<float4> map : register(t0);
RWStructuredBuffer<float4> seen : register(u0);
cbuffer Where : register(b0) { uint first; };
#define EACH(n) SamplerState s##n : register(s##n);
EACH(0) EACH(1) EACH(2) EACH(3) EACH(4) EACH(5) EACH(6) EACH(7) EACH(8) EACH(9) EACH(10) EACH(11) EACH(12) EACH(13) EACH(14) EACH(15)
#undef EACH
#define EACH(n) seen[first + n] = map.SampleLevel(s##n, float2(1.375, 1.375), 0);
[numthreads(1, 1, 1)] void main() {
  EACH(0) EACH(1) EACH(2) EACH(3) EACH(4) EACH(5) EACH(6) EACH(7) EACH(8) EACH(9) EACH(10) EACH(11) EACH(12) EACH(13) EACH(14) EACH(15)
}
)";

struct SamplerReader {
  Twelve &gpu;
  ComPtr<ID3D12RootSignature> root;
  ComPtr<ID3D12PipelineState> pipeline;
  ComPtr<ID3D12DescriptorHeap> view;
  ComPtr<ID3D12Resource> map, seen;
  std::vector<bool> right;  // uno por sampler, de la última vuelta

  explicit SamplerReader(Twelve &on) : gpu(on) {
    const ComPtr<ID3DBlob> code = Compile(kReadAll);
    ComPtr<ID3DBlob> errors, signature;
    const D3D12_DESCRIPTOR_RANGE views{D3D12_DESCRIPTOR_RANGE_TYPE_SRV, 1, 0, 0, 0}, samplers{D3D12_DESCRIPTOR_RANGE_TYPE_SAMPLER, kGroup, 0, 0, 0};
    D3D12_ROOT_PARAMETER parts[4]{};
    parts[0].ParameterType = parts[1].ParameterType = D3D12_ROOT_PARAMETER_TYPE_DESCRIPTOR_TABLE;
    parts[0].DescriptorTable = {1, &views}, parts[1].DescriptorTable = {1, &samplers};
    parts[2].ParameterType = D3D12_ROOT_PARAMETER_TYPE_UAV;
    parts[3].ParameterType = D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS, parts[3].Constants = {0, 0, 1};
    const D3D12_ROOT_SIGNATURE_DESC layout{4, parts, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_NONE};
    TRY("D3D12SerializeRootSignature", D3D12SerializeRootSignature(&layout, D3D_ROOT_SIGNATURE_VERSION_1, &signature, &errors));
    TRY("CreateRootSignature", gpu.device->CreateRootSignature(0, signature->GetBufferPointer(), signature->GetBufferSize(), IID_PPV_ARGS(&root)));
    D3D12_COMPUTE_PIPELINE_STATE_DESC desc{};
    desc.pRootSignature = root.Get(), desc.CS = {code->GetBufferPointer(), code->GetBufferSize()};
    TRY("CreateComputePipelineState", gpu.device->CreateComputePipelineState(&desc, IID_PPV_ARGS(&pipeline)));
    seen = gpu.Create({D3D12_RESOURCE_DIMENSION_BUFFER, 0, sampler_count * 16, 1, 1, 1, DXGI_FORMAT_UNKNOWN, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS},
                      D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COMMON);
    MakeMap();
  }

  void MakeMap() {
    const D3D12_RESOURCE_DESC desc{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, kTop, kTop, 1, kMips, DXGI_FORMAT_R16G16B16A16_FLOAT, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_NONE};
    map = gpu.Create(desc, D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COPY_DEST);
    D3D12_PLACED_SUBRESOURCE_FOOTPRINT at[kMips];
    UINT64 bytes = 0;
    gpu.device->GetCopyableFootprints(&desc, 0, kMips, 0, at, nullptr, nullptr, &bytes);
    auto upload = gpu.Buffer(bytes, D3D12_HEAP_TYPE_UPLOAD, D3D12_RESOURCE_STATE_GENERIC_READ);
    constexpr uint16_t half[] = {0, 0x3C00, 0x4000, 0x4200, 0x4400, 0x4500, 0x4600, 0x4700, 0x4800};  // 0 a 8 en 16 bits
    char *data = nullptr;
    const D3D12_RANGE none{0, 0};
    TRY("Map", upload->Map(0, &none, reinterpret_cast<void **>(&data)));
    for (UINT mip = 0; mip < kMips; mip++) {
      const UINT side = kTop >> mip;
      for (UINT y = 0; y < side; y++) {
        auto *row = reinterpret_cast<uint16_t *>(data + at[mip].Offset + y * static_cast<size_t>(at[mip].Footprint.RowPitch));
        for (UINT x = 0; x < side; x++)
          row[x * 4] = half[mip], row[x * 4 + 1] = half[1 + x * 4 / side], row[x * 4 + 2] = half[1 + y * 4 / side], row[x * 4 + 3] = half[1];
      }
    }
    upload->Unmap(0, nullptr);
    for (UINT mip = 0; mip < kMips; mip++) {
      D3D12_TEXTURE_COPY_LOCATION to{}, from{};
      to.pResource = map.Get(), to.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX, to.SubresourceIndex = mip;
      from.pResource = upload.Get(), from.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT, from.PlacedFootprint = at[mip];
      gpu.list->CopyTextureRegion(&to, 0, 0, 0, &from, nullptr);
    }
    gpu.Turn(map.Get(), D3D12_RESOURCE_STATE_COPY_DEST, D3D12_RESOURCE_STATE_NON_PIXEL_SHADER_RESOURCE);
    gpu.Run();
    const D3D12_DESCRIPTOR_HEAP_DESC one{D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV, 1, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE, 0};
    TRY("CreateDescriptorHeap", gpu.device->CreateDescriptorHeap(&one, IID_PPV_ARGS(&view)));
    gpu.device->CreateShaderResourceView(map.Get(), nullptr, view->GetCPUDescriptorHandleForHeapStart());
  }

  // Crea `count` samplers a la vez, saltando de `step` en `step`, y cuenta los que leen donde no es.
  HRESULT Wrong(UINT count, UINT step, UINT *wrong) {
    const D3D12_DESCRIPTOR_HEAP_DESC desc{D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER, count, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE, 0};
    ComPtr<ID3D12DescriptorHeap> samplers;
    if (const HRESULT hr = gpu.device->CreateDescriptorHeap(&desc, IID_PPV_ARGS(&samplers)); FAILED(hr))
      return hr;
    const UINT size = gpu.device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER);
    for (UINT i = 0; i < count; i++) {
      const D3D12_SAMPLER_DESC sampler = SamplerAt(i * step);
      gpu.device->CreateSampler(&sampler, {samplers->GetCPUDescriptorHandleForHeapStart().ptr + static_cast<SIZE_T>(i) * size});
    }
    ID3D12DescriptorHeap *heaps[] = {view.Get(), samplers.Get()};
    gpu.Turn(seen.Get(), D3D12_RESOURCE_STATE_COMMON, D3D12_RESOURCE_STATE_UNORDERED_ACCESS);
    gpu.list->SetDescriptorHeaps(2, heaps);
    gpu.list->SetComputeRootSignature(root.Get());
    gpu.list->SetPipelineState(pipeline.Get());
    gpu.list->SetComputeRootDescriptorTable(0, view->GetGPUDescriptorHandleForHeapStart());
    gpu.list->SetComputeRootUnorderedAccessView(2, seen->GetGPUVirtualAddress());
    // de 16 en 16: es lo que admite la gráfica más modesta por programa
    for (UINT first = 0; first < count; first += kGroup) {
      gpu.list->SetComputeRootDescriptorTable(1, {samplers->GetGPUDescriptorHandleForHeapStart().ptr + static_cast<UINT64>(first) * size});
      gpu.list->SetComputeRoot32BitConstant(3, first, 0);
      gpu.list->Dispatch(1, 1, 1);
    }
    gpu.Turn(seen.Get(), D3D12_RESOURCE_STATE_UNORDERED_ACCESS, D3D12_RESOURCE_STATE_COPY_SOURCE);
    gpu.list->CopyBufferRegion(gpu.transfer[1].Get(), 0, seen.Get(), 0, count * 16);
    gpu.Turn(seen.Get(), D3D12_RESOURCE_STATE_COPY_SOURCE, D3D12_RESOURCE_STATE_COMMON);
    gpu.Run();
    float *got = nullptr;
    const D3D12_RANGE all{0, count * 16}, none{0, 0};
    TRY("Map", gpu.transfer[1]->Map(0, &all, reinterpret_cast<void **>(&got)));
    *wrong = 0;
    right.assign(count, false);
    for (UINT i = 0; i < count; i++)
      *wrong += !(right[i] = ReadRight(got + static_cast<size_t>(i) * 4, i * step));
    gpu.transfer[1]->Unmap(0, &none);
    return S_OK;
  }
};

int Samplers12() {
  Twelve gpu;
  SamplerReader reader(gpu);
  UINT few = 0, wrong = 0;
  // primero unos pocos de los mismos: si ya leen mal, el fallo es otro
  UINT made = 0;
  HRESULT hr = reader.Wrong(sampler_count / 8, 8, &few);
  if (SUCCEEDED(hr))
    made = sampler_count / 8, hr = reader.Wrong(sampler_count, 1, &wrong);
  if (SUCCEEDED(hr))
    made = sampler_count;
  Send("samplers", Hr("hr", hr) + Hr("spare_hr", FAILED(hr) ? gpu.Spare() : S_OK) + Field("count", sampler_count) + Field("made", made) + Field("few_wrong", few) + Field("wrong", wrong));
  return 0;
}

// Unreal Engine 5 crea muchos de 8192 y se cierra si le dicen que no hay memoria.
UINT heap_count = 40;
constexpr UINT kTimes = 8192;

struct Heaps {
  HRESULT hr = S_OK, spare = S_OK;
  std::vector<bool> right;  // uno por cada heap que se dejó crear
};

Heaps TryHeaps(Twelve &gpu) {
  std::vector<ComPtr<ID3D12QueryHeap>> heaps;
  Heaps out;
  HRESULT &hr = out.hr;
  while (heaps.size() < heap_count) {
    const D3D12_QUERY_HEAP_DESC desc{D3D12_QUERY_HEAP_TYPE_TIMESTAMP, kTimes, 0};
    ComPtr<ID3D12QueryHeap> heap;
    if (hr = gpu.device->CreateQueryHeap(&desc, IID_PPV_ARGS(&heap)); FAILED(hr))
      break;
    heaps.push_back(heap);
  }
  if (FAILED(hr))
    out.spare = gpu.Spare();
  // El primer tiempo y el último de cada uno, con todos vivos.
  for (size_t i = 0; i < heaps.size(); i++)
    for (UINT end = 0; end < 2; end++) {
      const UINT at = end ? kTimes - 1 : 0;
      gpu.list->EndQuery(heaps[i].Get(), D3D12_QUERY_TYPE_TIMESTAMP, at);
      gpu.list->ResolveQueryData(heaps[i].Get(), D3D12_QUERY_TYPE_TIMESTAMP, at, 1, gpu.transfer[1].Get(), (i * 2 + end) * 8);
    }
  if (!heaps.empty()) {
    gpu.Run();
    uint64_t *got = nullptr;
    const D3D12_RANGE all{0, heaps.size() * 16}, none{0, 0};
    TRY("Map", gpu.transfer[1]->Map(0, &all, reinterpret_cast<void **>(&got)));
    for (size_t i = 0; i < heaps.size(); i++)
      out.right.push_back(got[i * 2] && got[i * 2 + 1]);
    gpu.transfer[1]->Unmap(0, &none);
  }
  return out;
}

int Timestamps12() {
  Twelve gpu;
  const Heaps heaps = TryHeaps(gpu);
  Send("heaps", Hr("hr", heaps.hr) + Field("count", heap_count) + Field("made", heaps.right.size()) + Hr("spare_hr", heaps.spare) +
                    Field("blank", std::count(heaps.right.begin(), heaps.right.end(), false)));
  return 0;
}

// Lo que graba una lista vive en su asignador. Al reiniciarlo puede no encoger, pero aquí se suelta entero:
// https://learn.microsoft.com/windows/win32/direct3d12/recording-command-lists-and-bundles
struct Recorded {
  ComPtr<ID3D12CommandAllocator> allocator;
  ComPtr<ID3D12GraphicsCommandList> list;
};

UINT record_calls = 50000, indirect_max = 8192;
constexpr UINT kRecordLists = 16, kIndirectLists = 32, kIndirectReal = 8;

ComPtr<ID3D12RootSignature> Root(Twelve &gpu, const D3D12_ROOT_SIGNATURE_DESC &layout) {
  ComPtr<ID3DBlob> signature, errors;
  ComPtr<ID3D12RootSignature> root;
  TRY("D3D12SerializeRootSignature", D3D12SerializeRootSignature(&layout, D3D_ROOT_SIGNATURE_VERSION_1, &signature, &errors));
  TRY("CreateRootSignature", gpu.device->CreateRootSignature(0, signature->GetBufferPointer(), signature->GetBufferSize(), IID_PPV_ARGS(&root)));
  return root;
}

// Cada ronda graba `lists` listas, las ejecuta y las suelta con sus asignadores; se mide la última, con lo que dejaron las anteriores.
int Lists(Twelve &gpu, UINT lists, const std::function<void(ID3D12GraphicsCommandList *)> &record) {
  auto draw = [&] { gpu.Draw(); };
  auto make = [&] {
    Recorded out;
    TRY("CreateCommandAllocator", gpu.device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&out.allocator)));
    TRY("CreateCommandList", gpu.device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, out.allocator.Get(), nullptr, IID_PPV_ARGS(&out.list)));
    return out;
  };
  SendAndWait("empty", "", draw);
  for (int round = 1; round <= kRounds; round++) {
    std::vector<Recorded> kept;
    for (UINT i = 0; i < lists; i++) {
      kept.push_back(make());
      record(kept[i].list.Get());
      TRY("Close", kept[i].list->Close());
      ID3D12CommandList *one[] = {kept[i].list.Get()};
      gpu.queue->ExecuteCommandLists(1, one);
      // espera a la gráfica: ninguna lista está en uso cuando se mide ni cuando se suelta
      draw();
    }
    if (round == kRounds)
      SendAndWait("filled", "", draw);
    kept.clear();
    for (int i = 0; i < 40; i++)
      draw();
  }
  SendAndWait("released", Hr("hr", S_OK), draw);
  return 0;
}

int Record12() {
  Twelve gpu;
  const auto code = Compile("cbuffer c : register(b0) { uint4 v[4]; };\nRWByteAddressBuffer seen : register(u0);\n"
                            "[numthreads(1, 1, 1)] void main() { seen.Store(0, v[0].x + v[3].w); }\n");
  D3D12_ROOT_PARAMETER part[2]{};
  part[0].ParameterType = D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS, part[0].Constants = {0, 0, 16};
  part[1].ParameterType = D3D12_ROOT_PARAMETER_TYPE_UAV;
  const auto root = Root(gpu, {2, part, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_NONE});
  D3D12_COMPUTE_PIPELINE_STATE_DESC desc{};
  desc.pRootSignature = root.Get(), desc.CS = {code->GetBufferPointer(), code->GetBufferSize()};
  ComPtr<ID3D12PipelineState> pipeline;
  TRY("CreateComputePipelineState", gpu.device->CreateComputePipelineState(&desc, IID_PPV_ARGS(&pipeline)));
  auto seen = gpu.Create({D3D12_RESOURCE_DIMENSION_BUFFER, 0, 65536, 1, 1, 1, DXGI_FORMAT_UNKNOWN, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS},
                         D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COMMON);
  auto record = [&](ID3D12GraphicsCommandList *list, UINT calls) {
    list->SetComputeRootSignature(root.Get());
    list->SetPipelineState(pipeline.Get());
    list->SetComputeRootUnorderedAccessView(1, seen->GetGPUVirtualAddress());
    for (UINT i = 0; i < calls; i++) {
      // constantes distintas cada vez: así la capa no puede guardar una sola copia
      uint32_t v[16];
      Fill(v, sizeof v, i);
      list->SetComputeRoot32BitConstants(0, 16, v, 0);
      list->Dispatch(1, 1, 1);
    }
  };
  // el primer uso de un shader reserva cosas suyas: que no cuenten como de las listas
  record(gpu.list.Get(), 1);
  gpu.Run();
  return Lists(gpu, kRecordLists, [&](ID3D12GraphicsCommandList *list) { record(list, record_calls); });
}

// Como un juego que deja a la gráfica contar lo que se ve: permite miles de dibujos y al final salen unos pocos.
int Indirect12() {
  Twelve gpu;
  const auto code = Compile("float4 main(uint i : SV_VertexID) : SV_Position { return float4(i & 1, i >> 1, 0, 1); }\n", "vs_5_0");
  const auto root = Root(gpu, {0, nullptr, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_NONE});
  D3D12_GRAPHICS_PIPELINE_STATE_DESC desc{};
  desc.pRootSignature = root.Get(), desc.VS = {code->GetBufferPointer(), code->GetBufferSize()};
  desc.SampleMask = ~0u, desc.SampleDesc.Count = 1;
  desc.RasterizerState.FillMode = D3D12_FILL_MODE_SOLID, desc.RasterizerState.CullMode = D3D12_CULL_MODE_NONE, desc.RasterizerState.DepthClipEnable = TRUE;
  desc.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
  desc.NumRenderTargets = 1, desc.RTVFormats[0] = DXGI_FORMAT_R8G8B8A8_UNORM;
  ComPtr<ID3D12PipelineState> pipeline;
  TRY("CreateGraphicsPipelineState", gpu.device->CreateGraphicsPipelineState(&desc, IID_PPV_ARGS(&pipeline)));
  D3D12_INDIRECT_ARGUMENT_DESC what{};
  what.Type = D3D12_INDIRECT_ARGUMENT_TYPE_DRAW_INDEXED;
  const D3D12_COMMAND_SIGNATURE_DESC shape{sizeof(D3D12_DRAW_INDEXED_ARGUMENTS), 1, &what, 0};
  ComPtr<ID3D12CommandSignature> signature;
  TRY("CreateCommandSignature", gpu.device->CreateCommandSignature(&shape, nullptr, IID_PPV_ARGS(&signature)));

  auto target = gpu.Create({D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 64, 64, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET},
                           D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_RENDER_TARGET);
  const D3D12_DESCRIPTOR_HEAP_DESC one{D3D12_DESCRIPTOR_HEAP_TYPE_RTV, 1, D3D12_DESCRIPTOR_HEAP_FLAG_NONE, 0};
  ComPtr<ID3D12DescriptorHeap> targets;
  TRY("CreateDescriptorHeap", gpu.device->CreateDescriptorHeap(&one, IID_PPV_ARGS(&targets)));
  const auto at = targets->GetCPUDescriptorHandleForHeapStart();
  gpu.device->CreateRenderTargetView(target.Get(), nullptr, at);

  // un búfer de subida se puede leer como argumentos: GENERIC_READ incluye INDIRECT_ARGUMENT
  constexpr UINT count_at = 256, draws_at = 512;
  const UINT64 bytes = draws_at + static_cast<UINT64>(indirect_max) * sizeof(D3D12_DRAW_INDEXED_ARGUMENTS);
  auto input = gpu.Buffer(bytes, D3D12_HEAP_TYPE_UPLOAD, D3D12_RESOURCE_STATE_GENERIC_READ);
  char *data = nullptr;
  const D3D12_RANGE none{0, 0};
  TRY("Map", input->Map(0, &none, reinterpret_cast<void **>(&data)));
  const uint16_t corners[] = {0, 1, 2};
  memcpy(data, corners, sizeof corners);
  memcpy(data + count_at, &kIndirectReal, sizeof kIndirectReal);
  for (UINT i = 0; i < indirect_max; i++) {
    const D3D12_DRAW_INDEXED_ARGUMENTS draw{3, 1, 0, 0, 0};
    memcpy(data + draws_at + i * sizeof draw, &draw, sizeof draw);
  }
  input->Unmap(0, nullptr);

  auto record = [&](ID3D12GraphicsCommandList *list, UINT most) {
    const D3D12_VIEWPORT view{0, 0, 64, 64, 0, 1};
    const D3D12_RECT all{0, 0, 64, 64};
    const D3D12_INDEX_BUFFER_VIEW indices{input->GetGPUVirtualAddress(), sizeof corners, DXGI_FORMAT_R16_UINT};
    list->SetGraphicsRootSignature(root.Get());
    list->SetPipelineState(pipeline.Get());
    list->OMSetRenderTargets(1, &at, FALSE, nullptr);
    list->RSSetViewports(1, &view);
    list->RSSetScissorRects(1, &all);
    list->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    list->IASetIndexBuffer(&indices);
    list->ExecuteIndirect(signature.Get(), most, input.Get(), draws_at, input.Get(), count_at);
  };
  record(gpu.list.Get(), 1);
  gpu.Run();
  return Lists(gpu, kIndirectLists, [&](ID3D12GraphicsCommandList *list) { record(list, indirect_max); });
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
  // si avisa nada más apuntarse y con qué clave: Microsoft no promete ninguna de las dos cosas, solo se anota
  const bool told = SUCCEEDED(notice) && WaitForSingleObject(event, 1000) == WAIT_OBJECT_0;
  DXGI_QUERY_VIDEO_MEMORY_INFO other{};
  const HRESULT other_hr = three->QueryVideoMemoryInfo(0, DXGI_MEMORY_SEGMENT_GROUP_NON_LOCAL, &other);
  if (FAILED(other_hr))
    other.Budget = 0;
  Send("budget", Hr("hr", hr) + Field("budget_mb", info.Budget >> 20) + Field("other_mb", other.Budget >> 20) + Field("cookie", cookie) + Field("told_at_once", told) + Hr("notice_hr", notice) + Hr("other_hr", other_hr));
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
  else if (probe == "cycles11")
    code = Cycles11();
  else if (probe == "cycles12")
    code = Cycles12();
  else if (probe == "shaders11")
    code = Shaders11();
  else if (probe == "shaders12")
    code = Shaders12();
  else if (probe == "pipelines12")
    code = Pipelines12();
  else if (probe == "samplers12")
    code = Samplers12();
  else if (probe == "timestamps12")
    code = Timestamps12();
  else if (probe == "record12")
    code = Record12();
  else if (probe == "indirect12")
    code = Indirect12();
  else if (probe == "budget")
    code = Budget();
  if (!code)
    Send("done", ",\"wine\":\"" + WineVersion() + "\"");
  // Sin destruir nada más: los fallos al cerrar no son parte de la prueba.
  fflush(stdout);
  ExitProcess(code);
}
