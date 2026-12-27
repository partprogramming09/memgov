// Va junto al juego como dxgi.dll: anota cuándo se presenta cada fotograma y reenvía todo a la capa.
// También cuenta la memoria gráfica que el juego crea y destruye, desde que abre su ventana.
// Con MEMGOV_LIMIT_MB, además, el juego cree que hay menos memoria de vídeo; nunca más de la real.
// Cambia entradas de las tablas de funciones de la capa en vez de envolver sus objetos, porque la capa
// espera recibir de vuelta sus propios objetos (por ejemplo, el adaptador al crear el dispositivo).
#include <windows.h>
#include <d3d11.h>
#include <d3d12.h>
#include <dxgi1_6.h>
#include <algorithm>
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>

namespace {

constexpr uint32_t kRing = 1 << 14;
constexpr DWORD kTickMs = 100;

HMODULE real, self_module;
HANDLE out = INVALID_HANDLE_VALUE;
LONGLONG ring[kRing];
// los tres solo se tocan con `trace` tomado; Present es una llamada por fotograma, así que no compite
uint32_t head, tail;
unsigned dropped;
std::mutex trace, hooks;
// fuera de Real: dentro habría una por cada firma, y crear dos tipos de fábrica reiniciaría la traza
std::once_flag started;
std::atomic<unsigned> budget_queries;
// sin esto, una capa que no deja enganchar la consulta parecería un juego que nunca la hace
std::atomic<bool> budget_hooked;
uint64_t limit; // bytes; 0: no se simula nada
std::atomic<unsigned> lowered;
// la capa puede llamar a Present1 desde Present: sin esto un fotograma contaría dos veces
thread_local int depth;

struct Memory {
  std::atomic<uint64_t> made, made_bytes, gone, gone_bytes, unsized, untagged, offered, reclaimed, evicted, resident;
} memory;
// sin esto, una capa que no se deja enganchar parecería un juego que no suelta nada
std::atomic<bool> memory_hooked, memory_failed;
// una función de crear puede llamar a otra por dentro: solo cuenta la que llamó el juego
thread_local int making;

struct Slot { void **table; int index; void *original; };
Slot slots[64];
std::atomic<int> slot_count;

void Fail(const char *what) {
  fprintf(stderr, "memgov wrapper: %s (error %lu)\n", what, GetLastError());
  fflush(stderr);
}

template <typename F> F Original(void *object, int index) {
  void **table = *static_cast<void ***>(object);
  for (int i = 0, n = slot_count.load(std::memory_order_acquire); i < n; i++)
    if (slots[i].table == table && slots[i].index == index)
      return reinterpret_cast<F>(slots[i].original);
  Fail("a hooked table has no original");
  abort();
}

bool Hook(void *object, int index, void *replacement) {
  std::lock_guard lock(hooks);
  void **table = *static_cast<void ***>(object);
  int n = slot_count.load();
  if (table[index] == replacement)
    return true;
  DWORD old;
  if (n == 64 || !VirtualProtect(table + index, sizeof(void *), PAGE_READWRITE, &old)) {
    fprintf(stderr, "memgov wrapper: could not hook function %d (error %lu)\n", index, GetLastError());
    return false;
  }
  slots[n] = {table, index, table[index]};
  slot_count.store(n + 1, std::memory_order_release);
  table[index] = replacement;
  VirtualProtect(table + index, sizeof(void *), old, &old);
  return true;
}

void Write(const char *text, size_t size) {
  DWORD done;
  if (!WriteFile(out, text, static_cast<DWORD>(size), &done, nullptr) || done != size)
    Fail("could not write the trace");
}

void Flush() {
  static char text[kRing * 21 + 768];
  size_t n = snprintf(text, sizeof text, "{\"v\":1,\"t\":\"tick\",\"frames\":[");
  unsigned lost;
  {
    std::lock_guard lock(trace);
    for (bool first = true; tail != head; tail++, first = false)
      n += snprintf(text + n, sizeof text - n, first ? "%lld" : ",%lld", ring[tail % kRing]);
    lost = dropped;
  }
  char queries[12] = "null";
  if (budget_hooked)
    snprintf(queries, sizeof queries, "%u", budget_queries.load());
  char answers[12] = "null";
  if (limit && budget_hooked)
    snprintf(answers, sizeof answers, "%u", lowered.load());
  char made[400] = "null";
  if (memory_hooked && !memory_failed) {
    // lo destruido se lee antes: así nunca parece que se destruyó más de lo creado
    const unsigned long long gone = memory.gone, gone_bytes = memory.gone_bytes;
    snprintf(made, sizeof made,
             "{\"gone\":%llu,\"gone_bytes\":%llu,\"made\":%llu,\"made_bytes\":%llu,\"unsized\":%llu,\"untagged\":%llu,"
             "\"offered\":%llu,\"reclaimed\":%llu,\"evicted\":%llu,\"resident\":%llu}",
             gone, gone_bytes, static_cast<unsigned long long>(memory.made), static_cast<unsigned long long>(memory.made_bytes),
             static_cast<unsigned long long>(memory.unsized), static_cast<unsigned long long>(memory.untagged),
             static_cast<unsigned long long>(memory.offered), static_cast<unsigned long long>(memory.reclaimed),
             static_cast<unsigned long long>(memory.evicted), static_cast<unsigned long long>(memory.resident));
  }
  n += snprintf(text + n, sizeof text - n, "],\"budget_queries\":%s,\"lowered\":%s,\"dropped\":%u,\"memory\":%s}\n", queries, answers, lost, made);
  Write(text, n);
}

DWORD WINAPI Writer(void *) {
  for (;;) {
    Sleep(kTickMs);
    Flush();
  }
}

// Un juego que abre Steam u otro lanzador no hereda nuestras variables: entonces manda el memgov.ini de al lado.
DWORD Setting(const wchar_t *variable, const wchar_t *key, wchar_t *text, DWORD size) {
  if (DWORD n = GetEnvironmentVariableW(variable, text, size))
    return n;
  wchar_t path[MAX_PATH + 16];
  DWORD n = GetModuleFileNameW(self_module, path, MAX_PATH);
  wchar_t *name = n && n < MAX_PATH ? wcsrchr(path, L'\\') : nullptr;
  if (!name)
    return 0;
  wcscpy(name + 1, L"memgov.ini");
  return GetPrivateProfileStringW(L"memgov", key, L"", text, size, path);
}

void ReadLimit() {
  wchar_t text[16];
  DWORD n = Setting(L"MEMGOV_LIMIT_MB", L"limit_mb", text, 16);
  if (!n)
    return;
  wchar_t *end = text;
  const unsigned long mb = n < 15 ? wcstoul(text, &end, 10) : 0;
  if (!mb || *end)
    return Fail("MEMGOV_LIMIT_MB is not a number of MB");
  limit = static_cast<uint64_t>(mb) << 20;
}

void StartTrace() {
  wchar_t path[MAX_PATH];
  DWORD n = Setting(L"MEMGOV_TRACE", L"trace", path, MAX_PATH);
  if (!n)
    return;
  if (n >= MAX_PATH - 1)
    return Fail("the trace path is too long");
  // CREATE_NEW: un segundo proceso del mismo juego (lanzador, informe de fallos) no pisa la traza del primero
  out = CreateFileW(path, GENERIC_WRITE, FILE_SHARE_READ, nullptr, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr);
  if (out == INVALID_HANDLE_VALUE)
    return Fail("could not create the trace");
  LARGE_INTEGER now, freq;
  FILETIME wall;
  QueryPerformanceFrequency(&freq);
  QueryPerformanceCounter(&now);
  GetSystemTimePreciseAsFileTime(&wall);
  const ULONGLONG ticks = (static_cast<ULONGLONG>(wall.dwHighDateTime) << 32) | wall.dwLowDateTime;
  char text[200];
  int size = snprintf(text, sizeof text, "{\"v\":1,\"t\":\"start\",\"qpc\":%lld,\"freq\":%lld,\"unix_ms\":%.3f}\n",
                      now.QuadPart, freq.QuadPart, (ticks - 116444736000000000ULL) / 1e4);
  Write(text, size);
  if (HANDLE thread = CreateThread(nullptr, 0, Writer, nullptr, 0, nullptr))
    CloseHandle(thread);
  else
    Fail("could not start the writer");
}

void Frame() {
  if (out == INVALID_HANDLE_VALUE)
    return;
  LARGE_INTEGER now;
  std::lock_guard lock(trace);
  QueryPerformanceCounter(&now);
  if (head - tail == kRing)
    dropped++;
  else
    ring[head++ % kRing] = now.QuadPart;
}

template <typename Call> HRESULT Presented(UINT flags, Call call) {
  depth++;
  HRESULT hr = call();
  if (--depth == 0 && SUCCEEDED(hr) && !(flags & DXGI_PRESENT_TEST))
    Frame();
  return hr;
}

HRESULT STDMETHODCALLTYPE Present(IDXGISwapChain *self, UINT sync, UINT flags) {
  return Presented(flags, [&] { return Original<decltype(&Present)>(self, 8)(self, sync, flags); });
}

HRESULT STDMETHODCALLTYPE Present1(IDXGISwapChain1 *self, UINT sync, UINT flags, const DXGI_PRESENT_PARAMETERS *p) {
  return Presented(flags, [&] { return Original<decltype(&Present1)>(self, 22)(self, sync, flags, p); });
}

template <typename Size> void Lower(Size &bytes) {
  if (limit && bytes > limit) {
    bytes = static_cast<Size>(limit);
    lowered++;
  }
}

HRESULT STDMETHODCALLTYPE QueryVideoMemoryInfo(IDXGIAdapter3 *self, UINT node, DXGI_MEMORY_SEGMENT_GROUP group,
                                               DXGI_QUERY_VIDEO_MEMORY_INFO *info) {
  budget_queries++;
  HRESULT hr = Original<decltype(&QueryVideoMemoryInfo)>(self, 14)(self, node, group, info);
  if (SUCCEEDED(hr) && group == DXGI_MEMORY_SEGMENT_GROUP_LOCAL) {
    Lower(info->Budget);
    if (limit && info->AvailableForReservation > info->Budget)
      info->AvailableForReservation = info->Budget;
  }
  return hr;
}

// muchos juegos no preguntan el límite y se guían por la memoria que dice tener la tarjeta
template <int Index, typename Adapter, typename Desc> HRESULT STDMETHODCALLTYPE GetDesc(Adapter *self, Desc *desc) {
  HRESULT hr = Original<decltype(&GetDesc<Index, Adapter, Desc>)>(self, Index)(self, desc);
  if (SUCCEEDED(hr))
    Lower(desc->DedicatedVideoMemory);
  return hr;
}

template <int Index, typename Adapter, typename Desc> void HookDesc(IDXGIAdapter *adapter) {
  Adapter *typed;
  if (SUCCEEDED(adapter->QueryInterface(IID_PPV_ARGS(&typed)))) {
    Hook(typed, Index, reinterpret_cast<void *>(GetDesc<Index, Adapter, Desc>));
    typed->Release();
  }
}

constexpr GUID kTag = {0x6d656d67, 0x6f76, 0x4c1f, {0x9a, 0x31, 0x5e, 0x27, 0x0c, 0x8b, 0x44, 0xd2}};

// Se cuelga del recurso; cuando la capa lo destruye, suelta también esta etiqueta y así nos enteramos.
class Tag final : public IUnknown {
  std::atomic<ULONG> refs{1};
  const uint64_t bytes;

public:
  bool counted = false;
  explicit Tag(uint64_t size) : bytes(size) {}
  HRESULT STDMETHODCALLTYPE QueryInterface(REFIID iid, void **object) override {
    if (!object)
      return E_POINTER;
    *object = iid == __uuidof(IUnknown) ? this : nullptr;
    if (!*object)
      return E_NOINTERFACE;
    AddRef();
    return S_OK;
  }
  ULONG STDMETHODCALLTYPE AddRef() override { return ++refs; }
  ULONG STDMETHODCALLTYPE Release() override {
    const ULONG left = --refs;
    if (!left) {
      if (counted) {
        memory.gone_bytes += bytes;
        memory.gone++;
      }
      delete this;
    }
    return left;
  }
};

template <typename Object> void Count(Object *object, uint64_t bytes) {
  if (!bytes)
    memory.unsized++;
  auto *tag = new Tag(bytes);
  if (SUCCEEDED(object->SetPrivateDataInterface(kTag, tag))) {
    memory.made_bytes += bytes;
    memory.made++;
    tag->counted = true;
  } else {
    memory.untagged++;
  }
  tag->Release();
}

template <typename Call, typename Size> HRESULT Made(Call call, Size count) {
  making++;
  const HRESULT hr = call();
  making--;
  // S_FALSE: el juego solo preguntaba si se podría crear
  if (hr == S_OK && !making) {
    making++;
    count();
    making--;
  }
  return hr;
}

// Bits por píxel; 0: formato de vídeo o desconocido
unsigned Bits(DXGI_FORMAT format, bool &blocks) {
  const int f = format;
  blocks = (f >= 70 && f <= 84) || (f >= 94 && f <= 99);
  if (f >= 1 && f <= 4) return 128;
  if (f >= 5 && f <= 8) return 96;
  if (f >= 9 && f <= 22) return 64;
  if (f >= 23 && f <= 47) return 32;
  if (f >= 48 && f <= 59) return 16;
  if (f >= 60 && f <= 65) return 8;
  if (f == 67 || (f >= 87 && f <= 93)) return 32;
  if (f == 68 || f == 69 || f == 85 || f == 86 || f == 115) return 16;
  if ((f >= 70 && f <= 72) || (f >= 79 && f <= 81)) return 4;
  if (blocks) return 8;
  return 0;
}

uint64_t TextureBytes(DXGI_FORMAT format, UINT64 w, UINT64 h, UINT64 d, UINT mips, UINT copies) {
  bool blocks;
  const uint64_t bits = Bits(format, blocks);
  uint64_t total = 0;
  for (UINT level = 0; level < (mips ? mips : 32); level++) {
    const UINT64 x = blocks ? (w + 3) / 4 * 4 : w, y = blocks ? (h + 3) / 4 * 4 : h;
    total += x * y * d * bits / 8;
    if (w == 1 && h == 1 && d == 1)
      break;
    w = std::max<UINT64>(w / 2, 1), h = std::max<UINT64>(h / 2, 1), d = std::max<UINT64>(d / 2, 1);
  }
  return total * copies;
}

HRESULT STDMETHODCALLTYPE CreateBuffer(ID3D11Device *self, const D3D11_BUFFER_DESC *desc, const D3D11_SUBRESOURCE_DATA *data, ID3D11Buffer **out) {
  return Made([&] { return Original<decltype(&CreateBuffer)>(self, 3)(self, desc, data, out); },
              [&] { if (out && *out) Count(*out, desc->ByteWidth); });
}

HRESULT STDMETHODCALLTYPE CreateTexture1D(ID3D11Device *self, const D3D11_TEXTURE1D_DESC *desc, const D3D11_SUBRESOURCE_DATA *data, ID3D11Texture1D **out) {
  return Made([&] { return Original<decltype(&CreateTexture1D)>(self, 4)(self, desc, data, out); },
              [&] { if (out && *out) Count(*out, TextureBytes(desc->Format, desc->Width, 1, 1, desc->MipLevels, desc->ArraySize)); });
}

HRESULT STDMETHODCALLTYPE CreateTexture2D(ID3D11Device *self, const D3D11_TEXTURE2D_DESC *desc, const D3D11_SUBRESOURCE_DATA *data, ID3D11Texture2D **out) {
  return Made([&] { return Original<decltype(&CreateTexture2D)>(self, 5)(self, desc, data, out); },
              [&] { if (out && *out) Count(*out, TextureBytes(desc->Format, desc->Width, desc->Height, 1, desc->MipLevels, desc->ArraySize * desc->SampleDesc.Count)); });
}

HRESULT STDMETHODCALLTYPE CreateTexture3D(ID3D11Device *self, const D3D11_TEXTURE3D_DESC *desc, const D3D11_SUBRESOURCE_DATA *data, ID3D11Texture3D **out) {
  return Made([&] { return Original<decltype(&CreateTexture3D)>(self, 6)(self, desc, data, out); },
              [&] { if (out && *out) Count(*out, TextureBytes(desc->Format, desc->Width, desc->Height, desc->Depth, desc->MipLevels, 1)); });
}

HRESULT STDMETHODCALLTYPE OfferResources(IDXGIDevice2 *self, UINT n, IDXGIResource *const *list, DXGI_OFFER_RESOURCE_PRIORITY priority) {
  memory.offered += n;
  return Original<decltype(&OfferResources)>(self, 14)(self, n, list, priority);
}

HRESULT STDMETHODCALLTYPE ReclaimResources(IDXGIDevice2 *self, UINT n, IDXGIResource *const *list, BOOL *discarded) {
  memory.reclaimed += n;
  return Original<decltype(&ReclaimResources)>(self, 15)(self, n, list, discarded);
}

uint64_t ResourceBytes(ID3D12Device *device, const D3D12_RESOURCE_DESC *desc) {
  const D3D12_RESOURCE_ALLOCATION_INFO info = device->GetResourceAllocationInfo(0, 1, desc);
  return info.SizeInBytes == UINT64_MAX ? 0 : info.SizeInBytes;
}

template <typename Object> void CountRaw(void **out, uint64_t bytes) {
  Object *typed;
  if (out && *out && SUCCEEDED(static_cast<IUnknown *>(*out)->QueryInterface(IID_PPV_ARGS(&typed)))) {
    Count(typed, bytes);
    typed->Release();
  }
}

HRESULT STDMETHODCALLTYPE CreateCommittedResource(ID3D12Device *self, const D3D12_HEAP_PROPERTIES *heap, D3D12_HEAP_FLAGS flags, const D3D12_RESOURCE_DESC *desc,
                                                  D3D12_RESOURCE_STATES state, const D3D12_CLEAR_VALUE *clear, REFIID iid, void **out) {
  return Made([&] { return Original<decltype(&CreateCommittedResource)>(self, 27)(self, heap, flags, desc, state, clear, iid, out); },
              [&] { CountRaw<ID3D12Resource>(out, ResourceBytes(self, desc)); });
}

// lo que el juego coloca dentro de un bloque no se suma aparte: ya está contado en el bloque
HRESULT STDMETHODCALLTYPE CreateHeap(ID3D12Device *self, const D3D12_HEAP_DESC *desc, REFIID iid, void **out) {
  return Made([&] { return Original<decltype(&CreateHeap)>(self, 28)(self, desc, iid, out); },
              [&] { CountRaw<ID3D12Heap>(out, desc->SizeInBytes); });
}

HRESULT STDMETHODCALLTYPE CreateCommittedResource1(ID3D12Device4 *self, const D3D12_HEAP_PROPERTIES *heap, D3D12_HEAP_FLAGS flags, const D3D12_RESOURCE_DESC *desc,
                                                   D3D12_RESOURCE_STATES state, const D3D12_CLEAR_VALUE *clear, ID3D12ProtectedResourceSession *session,
                                                   REFIID iid, void **out) {
  return Made([&] { return Original<decltype(&CreateCommittedResource1)>(self, 53)(self, heap, flags, desc, state, clear, session, iid, out); },
              [&] { CountRaw<ID3D12Resource>(out, ResourceBytes(self, desc)); });
}

HRESULT STDMETHODCALLTYPE CreateHeap1(ID3D12Device4 *self, const D3D12_HEAP_DESC *desc, ID3D12ProtectedResourceSession *session, REFIID iid, void **out) {
  return Made([&] { return Original<decltype(&CreateHeap1)>(self, 54)(self, desc, session, iid, out); },
              [&] { CountRaw<ID3D12Heap>(out, desc->SizeInBytes); });
}

uint64_t ResourceBytes(ID3D12Device8 *device, const D3D12_RESOURCE_DESC1 *desc) {
  D3D12_RESOURCE_ALLOCATION_INFO1 each;
  const D3D12_RESOURCE_ALLOCATION_INFO info = device->GetResourceAllocationInfo2(0, 1, desc, &each);
  return info.SizeInBytes == UINT64_MAX ? 0 : info.SizeInBytes;
}

HRESULT STDMETHODCALLTYPE CreateCommittedResource2(ID3D12Device8 *self, const D3D12_HEAP_PROPERTIES *heap, D3D12_HEAP_FLAGS flags, const D3D12_RESOURCE_DESC1 *desc,
                                                   D3D12_RESOURCE_STATES state, const D3D12_CLEAR_VALUE *clear, ID3D12ProtectedResourceSession *session,
                                                   REFIID iid, void **out) {
  return Made([&] { return Original<decltype(&CreateCommittedResource2)>(self, 69)(self, heap, flags, desc, state, clear, session, iid, out); },
              [&] { CountRaw<ID3D12Resource>(out, ResourceBytes(self, desc)); });
}

HRESULT STDMETHODCALLTYPE CreateCommittedResource3(ID3D12Device10 *self, const D3D12_HEAP_PROPERTIES *heap, D3D12_HEAP_FLAGS flags, const D3D12_RESOURCE_DESC1 *desc,
                                                   D3D12_BARRIER_LAYOUT layout, const D3D12_CLEAR_VALUE *clear, ID3D12ProtectedResourceSession *session,
                                                   UINT32 count, const DXGI_FORMAT *formats, REFIID iid, void **out) {
  return Made([&] { return Original<decltype(&CreateCommittedResource3)>(self, 76)(self, heap, flags, desc, layout, clear, session, count, formats, iid, out); },
              [&] { CountRaw<ID3D12Resource>(out, ResourceBytes(self, desc)); });
}

HRESULT STDMETHODCALLTYPE EnqueueMakeResident(ID3D12Device3 *self, D3D12_RESIDENCY_FLAGS flags, UINT n, ID3D12Pageable *const *list, ID3D12Fence *fence, UINT64 value) {
  memory.resident += n;
  return Original<decltype(&EnqueueMakeResident)>(self, 50)(self, flags, n, list, fence, value);
}

HRESULT STDMETHODCALLTYPE MakeResident(ID3D12Device *self, UINT n, ID3D12Pageable *const *list) {
  memory.resident += n;
  return Original<decltype(&MakeResident)>(self, 34)(self, n, list);
}

HRESULT STDMETHODCALLTYPE Evict(ID3D12Device *self, UINT n, ID3D12Pageable *const *list) {
  memory.evicted += n;
  return Original<decltype(&Evict)>(self, 35)(self, n, list);
}

// Todo o nada: con una sola función sin enganchar, los totales saldrían cortos sin avisar.
void Track(bool ok) {
  if (ok)
    memory_hooked = true;
  else
    memory_failed = true;
}

// una capa que no ofrece esa versión de la interfaz no tiene nada que enganchar: no es un fallo
template <typename Newer> bool HookNewer(IUnknown *device, int index, void *replacement) {
  Newer *typed;
  if (FAILED(device->QueryInterface(IID_PPV_ARGS(&typed))))
    return true;
  const bool ok = Hook(typed, index, replacement);
  typed->Release();
  return ok;
}

// `device` es lo que el juego entrega con su ventana: el dispositivo en DX11, la cola en DX12.
void HookDevice(IUnknown *device) {
  if (!device || out == INVALID_HANDLE_VALUE)
    return;
  ID3D11Device *eleven;
  if (SUCCEEDED(device->QueryInterface(IID_PPV_ARGS(&eleven)))) {
    bool ok = Hook(eleven, 3, reinterpret_cast<void *>(CreateBuffer)) && Hook(eleven, 4, reinterpret_cast<void *>(CreateTexture1D))
              && Hook(eleven, 5, reinterpret_cast<void *>(CreateTexture2D)) && Hook(eleven, 6, reinterpret_cast<void *>(CreateTexture3D));
    IDXGIDevice2 *two;
    if (SUCCEEDED(device->QueryInterface(IID_PPV_ARGS(&two)))) {
      ok = ok && Hook(two, 14, reinterpret_cast<void *>(OfferResources)) && Hook(two, 15, reinterpret_cast<void *>(ReclaimResources));
      two->Release();
    }
    Track(ok);
    eleven->Release();
  }
  ID3D12CommandQueue *queue;
  if (SUCCEEDED(device->QueryInterface(IID_PPV_ARGS(&queue)))) {
    ID3D12Device *twelve;
    if (SUCCEEDED(queue->GetDevice(IID_PPV_ARGS(&twelve)))) {
      const bool ok = Hook(twelve, 27, reinterpret_cast<void *>(CreateCommittedResource)) && Hook(twelve, 28, reinterpret_cast<void *>(CreateHeap))
                && Hook(twelve, 34, reinterpret_cast<void *>(MakeResident)) && Hook(twelve, 35, reinterpret_cast<void *>(Evict))
                && HookNewer<ID3D12Device3>(twelve, 50, reinterpret_cast<void *>(EnqueueMakeResident))
                && HookNewer<ID3D12Device4>(twelve, 53, reinterpret_cast<void *>(CreateCommittedResource1))
                && HookNewer<ID3D12Device4>(twelve, 54, reinterpret_cast<void *>(CreateHeap1))
                && HookNewer<ID3D12Device8>(twelve, 69, reinterpret_cast<void *>(CreateCommittedResource2))
                && HookNewer<ID3D12Device10>(twelve, 76, reinterpret_cast<void *>(CreateCommittedResource3));
      Track(ok);
      twelve->Release();
    } else {
      Track(false);
    }
    queue->Release();
  }
}

template <typename Chain> HRESULT Created(HRESULT hr, IUnknown *device, Chain **chain) {
  if (FAILED(hr) || !chain || !*chain)
    return hr;
  HookDevice(device);
  Hook(*chain, 8, reinterpret_cast<void *>(Present));
  IDXGISwapChain1 *one;
  if (SUCCEEDED((*chain)->QueryInterface(IID_PPV_ARGS(&one)))) {
    Hook(one, 8, reinterpret_cast<void *>(Present));
    Hook(one, 22, reinterpret_cast<void *>(Present1));
    one->Release();
  }
  return hr;
}

HRESULT STDMETHODCALLTYPE CreateSwapChain(IDXGIFactory *self, IUnknown *device, DXGI_SWAP_CHAIN_DESC *desc,
                                          IDXGISwapChain **chain) {
  return Created(Original<decltype(&CreateSwapChain)>(self, 10)(self, device, desc, chain), device, chain);
}

HRESULT STDMETHODCALLTYPE CreateForHwnd(IDXGIFactory2 *self, IUnknown *device, HWND window,
                                        const DXGI_SWAP_CHAIN_DESC1 *desc, const DXGI_SWAP_CHAIN_FULLSCREEN_DESC *full,
                                        IDXGIOutput *output, IDXGISwapChain1 **chain) {
  return Created(Original<decltype(&CreateForHwnd)>(self, 15)(self, device, window, desc, full, output, chain), device, chain);
}

void HookFactory(IUnknown *object) {
  IDXGIFactory *factory;
  if (SUCCEEDED(object->QueryInterface(IID_PPV_ARGS(&factory)))) {
    Hook(factory, 10, reinterpret_cast<void *>(CreateSwapChain));
    IDXGIAdapter *adapter;
    if (SUCCEEDED(factory->EnumAdapters(0, &adapter))) {
      IDXGIAdapter3 *three;
      if (SUCCEEDED(adapter->QueryInterface(IID_PPV_ARGS(&three)))) {
        if (Hook(three, 14, reinterpret_cast<void *>(QueryVideoMemoryInfo)))
          budget_hooked = true;
        three->Release();
      }
      if (limit) {
        HookDesc<8, IDXGIAdapter, DXGI_ADAPTER_DESC>(adapter);
        HookDesc<10, IDXGIAdapter1, DXGI_ADAPTER_DESC1>(adapter);
        HookDesc<11, IDXGIAdapter2, DXGI_ADAPTER_DESC2>(adapter);
        HookDesc<18, IDXGIAdapter4, DXGI_ADAPTER_DESC3>(adapter);
      }
      adapter->Release();
    }
    factory->Release();
  }
  IDXGIFactory2 *two;
  if (SUCCEEDED(object->QueryInterface(IID_PPV_ARGS(&two)))) {
    Hook(two, 10, reinterpret_cast<void *>(CreateSwapChain));
    Hook(two, 15, reinterpret_cast<void *>(CreateForHwnd));
    two->Release();
  }
}

template <typename F> F Real(const char *name) {
  std::call_once(started, [] {
    // un juego puede cargar dxgi.dll, preguntar y soltarla: las tablas de la capa y nuestro hilo seguirían apuntando aquí
    HMODULE pinned;
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_PIN | GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS, reinterpret_cast<LPCWSTR>(&started), &pinned))
      Fail("could not stay loaded");
    wchar_t path[MAX_PATH + 16];
    UINT n = GetSystemDirectoryW(path, MAX_PATH);
    if (n && n < MAX_PATH)
      real = LoadLibraryW(wcscat(path, L"\\dxgi.dll"));
    if (real) {
      ReadLimit();
      StartTrace();
    } else {
      Fail("could not load the layer's dxgi.dll");
    }
  });
  F f = real ? reinterpret_cast<F>(GetProcAddress(real, name)) : nullptr;
  if (real && !f)
    fprintf(stderr, "memgov wrapper: the layer does not export %s\n", name);
  return f;
}

HRESULT Factory(HRESULT hr, void **object) {
  if (SUCCEEDED(hr) && object && *object)
    HookFactory(static_cast<IUnknown *>(*object));
  return hr;
}

} // namespace

extern "C" {

HRESULT WINAPI MgCreateFactory(REFIID iid, void **object) {
  auto f = Real<decltype(&MgCreateFactory)>("CreateDXGIFactory");
  return f ? Factory(f(iid, object), object) : E_NOTIMPL;
}

HRESULT WINAPI MgCreateFactory1(REFIID iid, void **object) {
  auto f = Real<decltype(&MgCreateFactory1)>("CreateDXGIFactory1");
  return f ? Factory(f(iid, object), object) : E_NOTIMPL;
}

HRESULT WINAPI MgCreateFactory2(UINT flags, REFIID iid, void **object) {
  auto f = Real<decltype(&MgCreateFactory2)>("CreateDXGIFactory2");
  return f ? Factory(f(flags, iid, object), object) : E_NOTIMPL;
}

HRESULT WINAPI MgDeclareAdapterRemoval() {
  auto f = Real<decltype(&MgDeclareAdapterRemoval)>("DXGIDeclareAdapterRemovalSupport");
  return f ? f() : E_NOTIMPL;
}

HRESULT WINAPI MgGetDebugInterface1(UINT flags, REFIID iid, void **object) {
  auto f = Real<decltype(&MgGetDebugInterface1)>("DXGIGetDebugInterface1");
  return f ? f(flags, iid, object) : E_NOTIMPL;
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, void *) {
  if (reason == DLL_PROCESS_ATTACH) {
    self_module = module;
    DisableThreadLibraryCalls(module);
  }
  // al cerrar, Windows ya detuvo los demás hilos; si uno murió con el cerrojo tomado, se pierde el último
  // tramo y falta la línea «end», que el lector señala
  if (reason == DLL_PROCESS_DETACH && out != INVALID_HANDLE_VALUE && trace.try_lock()) {
    trace.unlock();
    Flush();
    Write("{\"v\":1,\"t\":\"end\"}\n", 18);
  }
  return TRUE;
}

}
