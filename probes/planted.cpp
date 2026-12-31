// El mismo examen, con un fallo sembrado entre él y la capa: demuestra que exam.exe lo nota, y que no acusa a una capa rara pero sana.
// El fallo viene en MEMGOV_PLANT. No sirve para juzgar capas; lo usa probes/check_exam.py.
#include <windows.h>

namespace planted {
LPVOID Alloc(LPVOID at, SIZE_T bytes, DWORD kind, DWORD protect);
}
#define VirtualAlloc planted::Alloc
#define main exam_main
#include "exam.cpp"
#undef main
#undef VirtualAlloc

namespace planted {
std::string plant;
bool Is(const char *name) { return plant == name; }

// En este ABI un puntero a método virtual guarda su sitio en la tabla: así no hay números escritos a mano.
template <class Method> size_t Slot(Method method) {
  uintptr_t raw;
  memcpy(&raw, &method, sizeof raw);
  return (raw - 1) / sizeof(void *);
}

template <class Method, class Real> void Replace(void *object, Method method, void *ours, Real &real) {
  void **at = *static_cast<void ***>(object) + Slot(method);
  DWORD old;
  if (!VirtualProtect(at, sizeof *at, PAGE_READWRITE, &old))
    Fail("VirtualProtect", HRESULT_FROM_WIN32(GetLastError()));
  real = reinterpret_cast<Real>(*at);
  *at = ours;
  VirtualProtect(at, sizeof *at, old, &old);
}

LPVOID Alloc(LPVOID at, SIZE_T bytes, DWORD kind, DWORD protect) {
  static bool dropped;
  if (kind == MEM_RESET && Is("reset_frees") && bytes >= kPart) {
    dropped = true;
    VirtualFree(at, bytes, MEM_DECOMMIT);
    return VirtualAlloc(at, bytes, MEM_COMMIT, protect);
  }
  // Devuelve la memoria, pero lo que se escriba después va a un archivo compartido, que macOS no le cuenta al programa.
  if (kind == MEM_RESET && Is("reset_uncounted") && bytes >= kPart) {
    dropped = true;
    const HANDLE file = CreateFileA((folder + "\\hidden").c_str(), GENERIC_READ | GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS, FILE_FLAG_DELETE_ON_CLOSE, nullptr);
    const HANDLE map = CreateFileMappingA(file, nullptr, PAGE_READWRITE, 0, static_cast<DWORD>(bytes), nullptr);
    VirtualFree(at, 0, MEM_RELEASE);
    return MapViewOfFileEx(map, FILE_MAP_ALL_ACCESS, 0, 0, bytes, at);
  }
  if (kind == MEM_RESET && Is("reset_unlocks") && bytes == 16 * kPage) {
    DWORD old;
    VirtualProtect(at, bytes, PAGE_READWRITE, &old);
  }
  if (kind == MEM_RESET && Is("reset_neighbours") && bytes == kPage)
    memset(reinterpret_cast<void *>(reinterpret_cast<uintptr_t>(at) & ~uintptr_t{4 * kPage - 1}), 0, 4 * kPage);
  if (kind == MEM_RESET && Is("undo_lies") && bytes >= kPart)
    static_cast<char *>(at)[bytes / 2] ^= 1;
  if (kind == MEM_RESET_UNDO && Is("undo_lies"))
    return at;
  if (kind == MEM_RESET_UNDO && dropped) {
    SetLastError(ERROR_INVALID_ADDRESS);
    return nullptr;
  }
  return VirtualAlloc(at, bytes, kind, protect);
}

HRESULT (*real_offer)(IDXGIDevice2 *, UINT, IDXGIResource *const *, DXGI_OFFER_RESOURCE_PRIORITY);
HRESULT Offer(IDXGIDevice2 *self, UINT n, IDXGIResource *const *list, DXGI_OFFER_RESOURCE_PRIORITY priority) {
  return Is("offer_refuses") ? E_INVALIDARG : Is("offer_absent") ? E_NOTIMPL : Is("offer_gpu_lost") ? DXGI_ERROR_DEVICE_REMOVED
       : real_offer(self, n, list, priority);
}

// Un solo píxel (o 4 bytes) de un solo recurso: el cambio más pequeño que un jugador podría ver.
void Spoil(IDXGIResource *which) {
  ComPtr<ID3D11Resource> resource;
  ComPtr<ID3D11Device> device;
  ComPtr<ID3D11DeviceContext> context;
  TRY("ID3D11Resource", which->QueryInterface(IID_PPV_ARGS(&resource)));
  resource->GetDevice(&device);
  device->GetImmediateContext(&context);
  D3D11_RESOURCE_DIMENSION kind;
  resource->GetType(&kind);
  const D3D11_BOX box{0, 0, 0, kind == D3D11_RESOURCE_DIMENSION_BUFFER ? 4u : 1u, 1, 1};
  const uint32_t other = ~Value(0, 3);
  context->UpdateSubresource(resource.Get(), 0, &box, &other, kPitch, 0);
}

HRESULT (*real_reclaim)(IDXGIDevice2 *, UINT, IDXGIResource *const *, BOOL *);
HRESULT Reclaim(IDXGIDevice2 *self, UINT n, IDXGIResource *const *list, BOOL *lost) {
  std::vector<BOOL> theirs(n);
  const HRESULT hr = real_reclaim(self, n, list, theirs.data());
  const bool admits = Is("reclaim_admits") || Is("reclaim_true_is_2");
  if (Is("reclaim_lies") || admits)
    Spoil(list[n - 1]);
  if (!Is("reclaim_silent"))
    for (UINT i = 0; i < n; i++)  // si la capa de verdad perdió algo, se respeta; en Windows cualquier valor distinto de cero es «sí»
      lost[i] = theirs[i] || (admits && i == n - 1) ? (Is("reclaim_true_is_2") ? 2 : TRUE) : FALSE;
  return hr;
}

// Lo que la capa «olvida» soltar, con la hora: «late» lo suelta 20 s después, que es lento pero sano.
struct Held { ULONGLONG at; ComPtr<IUnknown> what; };
std::vector<Held> held;

HRESULT (*real_texture)(ID3D11Device *, const D3D11_TEXTURE2D_DESC *, const D3D11_SUBRESOURCE_DATA *, ID3D11Texture2D **);
HRESULT Texture(ID3D11Device *self, const D3D11_TEXTURE2D_DESC *desc, const D3D11_SUBRESOURCE_DATA *data, ID3D11Texture2D **out) {
  const HRESULT hr = real_texture(self, desc, data, out);
  if (SUCCEEDED(hr) && desc->Width == kSide)
    held.push_back({GetTickCount64(), *out});
  return hr;
}

void (*real_clear)(ID3D11DeviceContext *, ID3D11RenderTargetView *, const FLOAT *);
void Clear(ID3D11DeviceContext *self, ID3D11RenderTargetView *view, const FLOAT *color) {
  if (Is("late"))
    std::erase_if(held, [](const Held &h) { return GetTickCount64() - h.at > 20000; });
  real_clear(self, view, color);
}

HRESULT (*real_committed)(ID3D12Device *, const D3D12_HEAP_PROPERTIES *, D3D12_HEAP_FLAGS, const D3D12_RESOURCE_DESC *, D3D12_RESOURCE_STATES, const D3D12_CLEAR_VALUE *, REFIID, void **);
HRESULT Committed(ID3D12Device *self, const D3D12_HEAP_PROPERTIES *heap, D3D12_HEAP_FLAGS flags, const D3D12_RESOURCE_DESC *desc, D3D12_RESOURCE_STATES state,
                  const D3D12_CLEAR_VALUE *clear, REFIID id, void **out) {
  const HRESULT hr = real_committed(self, heap, flags, desc, state, clear, id, out);
  if (SUCCEEDED(hr) && desc->Dimension == D3D12_RESOURCE_DIMENSION_TEXTURE2D)
    held.push_back({0, static_cast<IUnknown *>(*out)});
  return hr;
}

HRESULT (*real_evict)(ID3D12Device *, UINT, ID3D12Pageable *const *);
HRESULT Evict(ID3D12Device *, UINT, ID3D12Pageable *const *) { return E_NOTIMPL; }

bool resident;
HRESULT (*real_resident)(ID3D12Device *, UINT, ID3D12Pageable *const *);
HRESULT Resident(ID3D12Device *self, UINT n, ID3D12Pageable *const *list) {
  resident = true;
  return real_resident(self, n, list);
}

// Al volver, la segunda textura enseña el contenido de la primera.
void (*real_copy)(ID3D12GraphicsCommandList *, const D3D12_TEXTURE_COPY_LOCATION *, UINT, UINT, UINT, const D3D12_TEXTURE_COPY_LOCATION *, const D3D12_BOX *);
void Copy(ID3D12GraphicsCommandList *self, const D3D12_TEXTURE_COPY_LOCATION *to, UINT x, UINT y, UINT z, const D3D12_TEXTURE_COPY_LOCATION *from, const D3D12_BOX *box) {
  static int reads;
  static D3D12_TEXTURE_COPY_LOCATION first;
  if (resident && from->Type == D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX) {
    if (++reads == 1)
      first = *from;
    else if (reads == 2)
      from = &first;
  }
  real_copy(self, to, x, y, z, from, box);
}

// Memoria que la capa «olvida» en cada creación; con «hoards» es una reserva que se llena en el calentamiento y ahí para.
void Hoard() {
  static UINT made;
  constexpr UINT bytes = 65536;
  if (Is("grows") || (Is("hoards") && made < 100))
    Fill(VirtualAlloc(nullptr, bytes, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE), bytes, 9000 + made);
  made++;
}

HRESULT (*real_query)(ID3D11Device *, const D3D11_QUERY_DESC *, ID3D11Query **);
HRESULT Query(ID3D11Device *self, const D3D11_QUERY_DESC *desc, ID3D11Query **out) {
  Hoard();
  return real_query(self, desc, out);
}

HRESULT (*real_shader)(ID3D11Device *, const void *, SIZE_T, ID3D11ClassLinkage *, ID3D11ComputeShader **);
HRESULT Compute(ID3D11Device *self, const void *code, SIZE_T size, ID3D11ClassLinkage *link, ID3D11ComputeShader **out) {
  Hoard();
  return real_shader(self, code, size, link, out);
}

HRESULT (*real_pipeline)(ID3D12Device *, const D3D12_COMPUTE_PIPELINE_STATE_DESC *, REFIID, void **);
HRESULT Pipeline(ID3D12Device *self, const D3D12_COMPUTE_PIPELINE_STATE_DESC *desc, REFIID id, void **out) {
  Hoard();
  return real_pipeline(self, desc, id, out);
}

HRESULT (*real_gfx_pipeline)(ID3D12Device *, const D3D12_GRAPHICS_PIPELINE_STATE_DESC *, REFIID, void **);
HRESULT GfxPipeline(ID3D12Device *self, const D3D12_GRAPHICS_PIPELINE_STATE_DESC *desc, REFIID id, void **out) {
  static UINT made;
  if (desc->RasterizerState.DepthBias < 0) {
    if (Is("hoards") && made == 0) {
      constexpr UINT warm = 2 << 20;
      Fill(VirtualAlloc(nullptr, warm, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE), warm, 9000);
    }
    made++;
  } else if (Is("pipelines_bloat") && desc->InputLayout.NumElements > 0 &&
             desc->RasterizerState.DepthBias <= 2 * static_cast<INT>(pipeline12_count)) {
    constexpr UINT bytes = 16384;
    Fill(VirtualAlloc(nullptr, bytes, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE), bytes, 9100 + made++);
  } else if (Is("grows")) {
    constexpr UINT bytes = 8192;
    Fill(VirtualAlloc(nullptr, bytes, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE), bytes, 9200 + made++);
  }
  return real_gfx_pipeline(self, desc, id, out);
}

HRESULT (*real_fence)(ID3D12Device *, UINT64, D3D12_FENCE_FLAGS, REFIID, void **);
HRESULT NewFence(ID3D12Device *self, UINT64 value, D3D12_FENCE_FLAGS flags, REFIID id, void **out) {
  Hoard();
  return real_fence(self, value, flags, id, out);
}

// Pasado el tope, los nuevos salen iguales al primero y nadie avisa: es lo que hace Metal en un M1 o M2.
void (*real_sampler)(ID3D12Device *, const D3D12_SAMPLER_DESC *, D3D12_CPU_DESCRIPTOR_HANDLE);
void Sampler(ID3D12Device *self, const D3D12_SAMPLER_DESC *desc, D3D12_CPU_DESCRIPTOR_HANDLE at) {
  static UINT made;
  D3D12_SAMPLER_DESC ours = *desc;
  const UINT few = sampler_count / 8;
  if (Is("samplers_all_wrong") || (Is("samplers_run_out") && made >= few + sampler_count / 2) || (Is("samplers_one_wrong") && made == few + sampler_count - 1))
    ours = SamplerAt(Is("samplers_one_wrong") ? sampler_count - 10 : 0);
  // la gráfica guarda el nivel en pasos de 1/64: perder uno es redondear, no equivocarse
  if (Is("samplers_rounded") && ours.MinLOD > 0)
    ours.MinLOD -= 1 / 64.f;
  made++;
  real_sampler(self, &ours, at);
}

// Memoria que la capa gasta por cada asignador: «lists_kept» no la suelta nunca; las demás, al soltarlo el juego.
std::vector<std::pair<void *, LPVOID>> recordings;

HRESULT (*real_allocator)(ID3D12Device *, D3D12_COMMAND_LIST_TYPE, REFIID, void **);
HRESULT Allocator(ID3D12Device *self, D3D12_COMMAND_LIST_TYPE type, REFIID id, void **out) {
  static UINT made;
  constexpr UINT bytes = 8 << 20;
  const HRESULT hr = real_allocator(self, type, id, out);
  if (SUCCEEDED(hr) && !Is("lists_light")) {
    const LPVOID memory = VirtualAlloc(nullptr, bytes, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!memory)
      Fail("VirtualAlloc", HRESULT_FROM_WIN32(GetLastError()));
    Fill(memory, bytes, 9000 + made++);
    recordings.push_back({*out, memory});
  }
  return hr;
}

ULONG (*real_release)(ID3D12CommandAllocator *);
ULONG Release(ID3D12CommandAllocator *self) {
  const ULONG left = real_release(self);
  if (!left)
    std::erase_if(recordings, [&](const auto &r) { return r.first == self && (Is("lists_kept") || VirtualFree(r.second, 0, MEM_RELEASE)); });
  return left;
}

bool no_memory;
HRESULT (*real_descriptors)(ID3D12Device *, const D3D12_DESCRIPTOR_HEAP_DESC *, REFIID, void **);
HRESULT Descriptors(ID3D12Device *self, const D3D12_DESCRIPTOR_HEAP_DESC *desc, REFIID id, void **out) {
  if ((Is("samplers_refused") || Is("samplers_no_memory")) && desc->Type == D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER && desc->NumDescriptors == sampler_count) {
    no_memory = Is("samplers_no_memory");
    return E_OUTOFMEMORY;
  }
  return real_descriptors(self, desc, id, out);
}

UINT heaps_made;
HRESULT (*real_heap)(ID3D12Device *, const D3D12_QUERY_HEAP_DESC *, REFIID, void **);
HRESULT QueryHeap(ID3D12Device *self, const D3D12_QUERY_HEAP_DESC *desc, REFIID id, void **out) {
  if (Is("heaps_absent"))
    return E_NOTIMPL;
  if ((Is("heaps_run_out") || Is("heaps_no_memory")) && heaps_made == heap_count / 2) {
    no_memory = Is("heaps_no_memory");
    return E_OUTOFMEMORY;
  }
  heaps_made++;
  return real_heap(self, desc, id, out);
}

HRESULT (*real_spare)(ID3D12Device *, const D3D12_HEAP_PROPERTIES *, D3D12_HEAP_FLAGS, const D3D12_RESOURCE_DESC *, D3D12_RESOURCE_STATES, const D3D12_CLEAR_VALUE *, REFIID, void **);
HRESULT Spare(ID3D12Device *self, const D3D12_HEAP_PROPERTIES *heap, D3D12_HEAP_FLAGS flags, const D3D12_RESOURCE_DESC *desc, D3D12_RESOURCE_STATES state,
              const D3D12_CLEAR_VALUE *clear, REFIID id, void **out) {
  return no_memory ? E_OUTOFMEMORY : real_spare(self, heap, flags, desc, state, clear, id, out);
}

void (*real_resolve)(ID3D12GraphicsCommandList *, ID3D12QueryHeap *, D3D12_QUERY_TYPE, UINT, UINT, ID3D12Resource *, UINT64);
void Resolve(ID3D12GraphicsCommandList *self, ID3D12QueryHeap *heap, D3D12_QUERY_TYPE type, UINT first, UINT n, ID3D12Resource *to, UINT64 at) {
  static ID3D12QueryHeap *one;
  if (!one)
    one = heap;
  // el último de todos se queda sin escribir; o todos enseñan la hora del primero, que es raro pero no es un cero
  if (Is("heaps_blank") && at == (heap_count * 2 - 1) * 8)
    return;
  if (Is("heaps_same_time"))
    heap = one, first = 0;
  real_resolve(self, heap, type, first, n, to, at);
}

// Más de la mitad de la RAM en cada grupo: por separado caben y juntos no.
uint64_t twice_mb;
HRESULT (*real_info)(IDXGIAdapter3 *, UINT, DXGI_MEMORY_SEGMENT_GROUP, DXGI_QUERY_VIDEO_MEMORY_INFO *);
HRESULT Info(IDXGIAdapter3 *self, UINT node, DXGI_MEMORY_SEGMENT_GROUP group, DXGI_QUERY_VIDEO_MEMORY_INFO *info) {
  const HRESULT hr = real_info(self, node, group, info);
  info->Budget = Is("budget_zero") ? 0 : Is("budget_too_much") ? 1ull << 40 : Is("budget_twice") ? twice_mb << 20 : info->Budget;
  return hr;
}

void Install(const std::string &name) {
  static Eleven *eleven;
  static Twelve *twelve;
  const bool leaks = Is("leaks") || Is("late");
  if (name == "cycles11" || name == "shaders11") {
    eleven = new Eleven;
    Replace(eleven->device.Get(), &ID3D11Device::CreateQuery, reinterpret_cast<void *>(Query), real_query);
    if (name == "shaders11")
      Replace(eleven->device.Get(), &ID3D11Device::CreateComputeShader, reinterpret_cast<void *>(Compute), real_shader);
  } else if (name.starts_with("offer")) {
    eleven = new Eleven;
    ComPtr<IDXGIDevice2> dxgi;
    TRY("IDXGIDevice2", eleven->device.As(&dxgi));
    Replace(dxgi.Get(), &IDXGIDevice2::OfferResources, reinterpret_cast<void *>(Offer), real_offer);
    Replace(dxgi.Get(), &IDXGIDevice2::ReclaimResources, reinterpret_cast<void *>(Reclaim), real_reclaim);
  } else if (leaks && name.ends_with("11")) {
    eleven = new Eleven;
    Replace(eleven->device.Get(), &ID3D11Device::CreateTexture2D, reinterpret_cast<void *>(Texture), real_texture);
    Replace(eleven->context.Get(), &ID3D11DeviceContext::ClearRenderTargetView, reinterpret_cast<void *>(Clear), real_clear);
  } else if (name.ends_with("12")) {
    twelve = new Twelve;
    // menos que el tope de cualquier Mac: así el caso sano sale sano aunque la capa de debajo se quede corta
    sampler_count = 512, heap_count = 12, record_calls = 100, indirect_max = 16, pipeline12_count = 1024;
    if (name == "record12" || name == "indirect12") {
      Replace(twelve->device.Get(), &ID3D12Device::CreateCommandAllocator, reinterpret_cast<void *>(Allocator), real_allocator);
      Replace(twelve->allocator.Get(), &ID3D12CommandAllocator::Release, reinterpret_cast<void *>(Release), real_release);
    }
    if (Is("samplers_no_memory") || Is("heaps_no_memory"))
      Replace(twelve->device.Get(), &ID3D12Device::CreateCommittedResource, reinterpret_cast<void *>(Spare), real_spare);
    if (name == "cycles12")
      Replace(twelve->device.Get(), &ID3D12Device::CreateFence, reinterpret_cast<void *>(NewFence), real_fence);
    if (name == "shaders12")
      Replace(twelve->device.Get(), &ID3D12Device::CreateComputePipelineState, reinterpret_cast<void *>(Pipeline), real_pipeline);
    if (name == "pipelines12")
      Replace(twelve->device.Get(), &ID3D12Device::CreateGraphicsPipelineState, reinterpret_cast<void *>(GfxPipeline), real_gfx_pipeline);
    if (name == "samplers12") {
      Replace(twelve->device.Get(), &ID3D12Device::CreateDescriptorHeap, reinterpret_cast<void *>(Descriptors), real_descriptors);
      Replace(twelve->device.Get(), &ID3D12Device::CreateSampler, reinterpret_cast<void *>(Sampler), real_sampler);
    }
    if (name == "timestamps12") {
      Replace(twelve->device.Get(), &ID3D12Device::CreateQueryHeap, reinterpret_cast<void *>(QueryHeap), real_heap);
      Replace(twelve->list.Get(), &ID3D12GraphicsCommandList::ResolveQueryData, reinterpret_cast<void *>(Resolve), real_resolve);
    }
    if (leaks)
      Replace(twelve->device.Get(), &ID3D12Device::CreateCommittedResource, reinterpret_cast<void *>(Committed), real_committed);
    if (Is("evict_absent"))
      Replace(twelve->device.Get(), &ID3D12Device::Evict, reinterpret_cast<void *>(Evict), real_evict);
    if (Is("evict_mixes")) {
      Replace(twelve->device.Get(), &ID3D12Device::MakeResident, reinterpret_cast<void *>(Resident), real_resident);
      Replace(twelve->list.Get(), &ID3D12GraphicsCommandList::CopyTextureRegion, reinterpret_cast<void *>(Copy), real_copy);
    }
  } else if (name == "budget") {
    MEMORYSTATUSEX all{};
    all.dwLength = sizeof all;
    GlobalMemoryStatusEx(&all);
    twice_mb = (all.ullTotalPhys >> 20) * 3 / 4;
    static ComPtr<IDXGIFactory1> factory;
    static ComPtr<IDXGIAdapter1> adapter;
    static ComPtr<IDXGIAdapter3> three;
    TRY("CreateDXGIFactory1", CreateDXGIFactory1(IID_PPV_ARGS(&factory)));
    TRY("EnumAdapters1", factory->EnumAdapters1(0, &adapter));
    TRY("IDXGIAdapter3", adapter.As(&three));
    Replace(three.Get(), &IDXGIAdapter3::QueryVideoMemoryInfo, reinterpret_cast<void *>(Info), real_info);
  }
}
}  // namespace planted

int main(int argc, char **argv) {
  const char *plant = getenv("MEMGOV_PLANT");
  if (argc != 5 || !plant) {
    puts("ERR usage: MEMGOV_PLANT=FAULT planted PROBE FOLDER MB SEED");
    return 2;
  }
  planted::plant = plant, probe = argv[1], folder = argv[2];
  planted::Install(probe);
  return exam_main(argc, argv);
}
