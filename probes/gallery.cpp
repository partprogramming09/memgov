// Los límites que mide el examen, en una ventana: una baldosa por cada cosa pedida a la vez.
// Clara y entera: bien. Naranja y pequeña: contesta mal sin avisar. Gris: la capa no la dejó crear o usar.
// Marco naranja: no contestó; con el centro claro, el contenido seguía ahí. Marco claro: avisó de que se perdió, y es legal.
// Argumentos: ejemplo, segundos (0: hasta cerrar la ventana) y, si se quiere, un .bmp donde guardar lo dibujado.
// Con `watch`, además un archivo de lecturas que va escribiendo gallery.py: la memoria solo se ve desde fuera del proceso.
// Es para mirar, no para juzgar: el veredicto lo da `memgov exam`.
#define main exam_main
#include "exam.cpp"
#undef main

namespace {
constexpr UINT kWidth = 1280, kHeight = 720, kFrames = 2;
constexpr DXGI_FORMAT kFormat = DXGI_FORMAT_R8G8B8A8_UNORM;
enum Tile { kGood, kWrong, kRefused, kSilent, kSilentChanged, kLost };

struct Picture {
  std::vector<Tile> tiles;
  UINT columns;
  std::string title;
};

// Lo que escribe gallery.py. Una línea por lectura, «barra MB esperado»; si repite la barra, vale la última. Al acabar, «end título».
struct Bars {
  std::vector<std::pair<double, double>> values;
  double top = 1;
  std::string title;  // vacío mientras se mide
};

Bars ReadBars(const char *path) {
  Bars out;
  FILE *f = fopen(path, "rb");
  if (!f) {
    printf("ERR cannot read %s\n", path);
    ExitProcess(4);
  }
  char line[256];
  // sin salto de línea, se está escribiendo: se lee entera la próxima vez
  while (fgets(line, sizeof line, f) && strchr(line, '\n')) {
    unsigned bar = 0;
    double mb = 0, wanted = 0;
    int used = 0;
    if (!strncmp(line, "end ", 4)) {
      out.title.assign(line + 4, strcspn(line + 4, "\r\n"));
    } else if (sscanf(line, "top %lf %n", &mb, &used) == 1 && !line[used] && mb > 0) {
      out.top = mb;
    } else if (sscanf(line, "%u %lf %lf %n", &bar, &mb, &wanted, &used) == 3 && !line[used] && bar < kWidth && bar <= out.values.size()) {
      if (bar == out.values.size())
        out.values.emplace_back();
      out.values[bar] = {mb, wanted};
    } else {
      printf("ERR invalid reading: %s", line);
      ExitProcess(4);
    }
  }
  fclose(f);
  return out;
}

UINT Count(const std::vector<Tile> &tiles, Tile kind) { return static_cast<UINT>(std::count(tiles.begin(), tiles.end(), kind)); }

std::vector<Tile> Tiles(const std::vector<bool> &right, UINT asked) {
  std::vector<Tile> out(asked, kRefused);
  for (size_t i = 0; i < right.size(); i++)
    out[i] = right[i] ? kGood : kWrong;
  return out;
}

Picture Samplers(Twelve &gpu) {
  SamplerReader reader(gpu);
  UINT wrong = 0;
  reader.Wrong(sampler_count, 1, &wrong);
  auto tiles = Tiles(reader.right, sampler_count);
  return {tiles, 64, "01 samplers: " + std::to_string(Count(tiles, kWrong)) + " of " + std::to_string(sampler_count) + " read the wrong place, " + std::to_string(Count(tiles, kRefused)) + " refused"};
}

Picture Times(Twelve &gpu) {
  auto tiles = Tiles(TryHeaps(gpu).right, heap_count);
  return {tiles, 10, "02 GPU times: " + std::to_string(Count(tiles, kRefused)) + " of " + std::to_string(heap_count) + " query heaps refused, " + std::to_string(Count(tiles, kWrong)) + " blank"};
}

Picture Lent(Twelve &) {
  constexpr UINT parts = 16;
  Lender lender(true);
  lender.Make(parts);
  std::vector<Tile> tiles(parts, kRefused);
  bool back = SUCCEEDED(lender.Lend());
  // un rato sin ellas, dibujando: es cuando una capa podría aprovechar esa memoria
  for (int i = 0; back && i < 60; i++) {
    lender.gpu.Draw();
    Sleep(8);
  }
  back = back && SUCCEEDED(lender.AskBack());
  for (UINT i = 0; back && i < parts; i++) {
    const bool silent = lender.lost[i] == Lender::kUntouched;
    if (!silent && lender.lost[i])
      tiles[i] = kLost;
    else if (lender.Intact(i))
      tiles[i] = silent ? kSilent : kGood;
    else
      tiles[i] = silent ? kSilentChanged : kWrong;
  }
  const UINT quiet = Count(tiles, kSilent) + Count(tiles, kSilentChanged), changed = Count(tiles, kWrong) + Count(tiles, kSilentChanged);
  return {tiles, 8, "06 lent textures: " + std::to_string(quiet) + " of " + std::to_string(parts) + " came back without an answer, " + std::to_string(changed) + " changed, " +
                        std::to_string(Count(tiles, kLost)) + " lost and told, " + std::to_string(Count(tiles, kRefused)) + " refused"};
}

constexpr struct {
  const char *name;
  Picture (*make)(Twelve &);
} kExamples[] = {{"samplers", Samplers}, {"times", Times}, {"lent", Lent}};

LRESULT CALLBACK OnMessage(HWND window, UINT message, WPARAM w, LPARAM l) {
  if (message == WM_DESTROY)
    PostQuitMessage(0);
  return DefWindowProcA(window, message, w, l);
}

struct Screen {
  Twelve &gpu;
  ComPtr<IDXGISwapChain3> chain;
  ComPtr<ID3D12DescriptorHeap> views;
  ComPtr<ID3D12Resource> frames[kFrames];

  Screen(Twelve &on, HWND window) : gpu(on) {
    ComPtr<IDXGIFactory2> factory;
    TRY("CreateDXGIFactory1", CreateDXGIFactory1(IID_PPV_ARGS(&factory)));
    DXGI_SWAP_CHAIN_DESC1 desc{};
    desc.Width = kWidth, desc.Height = kHeight, desc.Format = kFormat, desc.SampleDesc.Count = 1;
    desc.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT, desc.BufferCount = kFrames, desc.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;
    ComPtr<IDXGISwapChain1> first;
    TRY("CreateSwapChainForHwnd", factory->CreateSwapChainForHwnd(gpu.queue.Get(), window, &desc, nullptr, nullptr, &first));
    TRY("IDXGISwapChain3", first.As(&chain));
    const D3D12_DESCRIPTOR_HEAP_DESC heap{D3D12_DESCRIPTOR_HEAP_TYPE_RTV, kFrames, D3D12_DESCRIPTOR_HEAP_FLAG_NONE, 0};
    TRY("CreateDescriptorHeap", gpu.device->CreateDescriptorHeap(&heap, IID_PPV_ARGS(&views)));
    for (UINT i = 0; i < kFrames; i++) {
      TRY("GetBuffer", chain->GetBuffer(i, IID_PPV_ARGS(&frames[i])));
      gpu.device->CreateRenderTargetView(frames[i].Get(), nullptr, View(i));
    }
  }

  D3D12_CPU_DESCRIPTOR_HANDLE View(UINT i) const {
    return {views->GetCPUDescriptorHandleForHeapStart().ptr + static_cast<SIZE_T>(i) * gpu.device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_RTV)};
  }

  // Una barra por lectura, desde abajo: clara hasta lo esperado y naranja lo que sobra. La raya gris es lo esperado.
  void Add(const Bars &bars, std::vector<D3D12_RECT> *rects) const {
    if (bars.values.empty())
      return;
    const size_t count = bars.values.size();
    const double top = bars.top;
    auto level = [&](double mb) { return static_cast<LONG>(kHeight - std::clamp(mb / top, 0.0, 1.0) * kHeight); };
    for (size_t i = 0; i < count; i++) {
      const LONG x = static_cast<LONG>(i * kWidth / count), end = static_cast<LONG>((i + 1) * kWidth / count), gap = count <= 16 ? 24 : 0;
      const auto [mb, wanted] = bars.values[i];
      const LONG line = level(wanted), high = level(mb);
      if (std::min(mb, wanted) > 0)
        rects[0].push_back({x + gap, std::max(line, high), end - gap, kHeight});
      if (mb > wanted)
        rects[1].push_back({x + gap, high, end - gap, line});
      rects[2].push_back({x, line - 1, end, line + 1});
    }
  }

  void Draw(const Picture &picture, const char *file, const Bars &bars = {}) {
    constexpr float back[] = {.05f, .06f, .08f, 1}, light[] = {.35f, .75f, .8f, 1}, orange[] = {1, .5f, .1f, 1}, grey[] = {.25f, .27f, .3f, 1};
    // en este orden: lo de dentro se pinta encima de su marco
    const float *const colors[] = {light, orange, grey, back, light};
    const UINT now = chain->GetCurrentBackBufferIndex(), rows = (static_cast<UINT>(picture.tiles.size()) + picture.columns - 1) / picture.columns;
    gpu.Turn(frames[now].Get(), D3D12_RESOURCE_STATE_PRESENT, D3D12_RESOURCE_STATE_RENDER_TARGET);
    gpu.list->ClearRenderTargetView(View(now), back, 0, nullptr);
    std::vector<D3D12_RECT> rects[5];
    Add(bars, rects);
    const LONG wide = kWidth / picture.columns, tall = kHeight / std::max(rows, 1u);
    for (UINT i = 0; i < picture.tiles.size(); i++) {
      const Tile tile = picture.tiles[i];
      // el tamaño también lo dice: así se distingue sin depender del color
      const LONG gap = tile == kWrong ? wide / 4 : wide / 12 + 1, x = i % picture.columns * wide, y = i / picture.columns * tall;
      auto add = [&](UINT layer, LONG in) { rects[layer].push_back({x + in, y + in, x + wide - in, y + tall - in}); };
      if (tile <= kRefused) {
        add(tile, gap);
        continue;
      }
      add(tile == kLost ? 0 : 1, gap);
      add(3, gap + wide / 12);
      if (tile == kSilent)
        add(4, gap + wide / 5);
    }
    for (UINT kind = 0; kind < 5; kind++)
      if (!rects[kind].empty())
        gpu.list->ClearRenderTargetView(View(now), colors[kind], static_cast<UINT>(rects[kind].size()), rects[kind].data());
    if (file) {
      gpu.Turn(frames[now].Get(), D3D12_RESOURCE_STATE_RENDER_TARGET, D3D12_RESOURCE_STATE_COPY_SOURCE);
      D3D12_TEXTURE_COPY_LOCATION to{}, from{};
      to.pResource = gpu.transfer[1].Get(), to.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT, to.PlacedFootprint = {0, {kFormat, kWidth, kHeight, 1, kWidth * 4}};
      from.pResource = frames[now].Get(), from.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
      gpu.list->CopyTextureRegion(&to, 0, 0, 0, &from, nullptr);
      gpu.Turn(frames[now].Get(), D3D12_RESOURCE_STATE_COPY_SOURCE, D3D12_RESOURCE_STATE_PRESENT);
      gpu.Run();
      Save(file);
    } else {
      gpu.Turn(frames[now].Get(), D3D12_RESOURCE_STATE_RENDER_TARGET, D3D12_RESOURCE_STATE_PRESENT);
      gpu.Run();
    }
    TRY("Present", chain->Present(1, 0));
  }

  // Lo que dibujó la gráfica, leído de vuelta: no depende de permisos para capturar la pantalla.
  void Save(const char *file) {
    uint8_t *got = nullptr;
    constexpr UINT bytes = kWidth * kHeight * 4;
    const D3D12_RANGE all{0, bytes}, none{0, 0};
    TRY("Map", gpu.transfer[1]->Map(0, &all, reinterpret_cast<void **>(&got)));
    std::vector<uint8_t> pixels(got, got + bytes);
    gpu.transfer[1]->Unmap(0, &none);
    for (size_t i = 0; i < pixels.size(); i += 4)
      std::swap(pixels[i], pixels[i + 2]);
    BITMAPFILEHEADER head{};
    head.bfType = 0x4D42, head.bfOffBits = sizeof(head) + sizeof(BITMAPINFOHEADER), head.bfSize = head.bfOffBits + bytes;
    BITMAPINFOHEADER info{};
    info.biSize = sizeof info, info.biWidth = kWidth, info.biHeight = -static_cast<LONG>(kHeight), info.biPlanes = 1, info.biBitCount = 32;
    FILE *f = fopen(file, "wb");
    const bool saved = f && fwrite(&head, sizeof head, 1, f) == 1 && fwrite(&info, sizeof info, 1, f) == 1 && fwrite(pixels.data(), bytes, 1, f) == 1;
    if (!f || fclose(f) || !saved) {
      printf("ERR cannot write %s\n", file);
      ExitProcess(4);
    }
  }
};
}  // namespace

int main(int argc, char **argv) {
  char *end = nullptr;
  const unsigned long seconds = argc >= 3 ? strtoul(argv[2], &end, 10) : 0;
  const bool watch = argc == 5 && !strcmp(argv[1], "watch");
  Picture (*make)(Twelve &) = nullptr;
  for (const auto &example : kExamples)
    if (argc >= 2 && argc <= 4 && !strcmp(argv[1], example.name))
      make = example.make;
  if ((!make && !watch) || (end && (*end || end == argv[2] || seconds > 3600))) {
    puts("ERR usage: gallery samplers|times|lent [SECONDS] [PICTURE.bmp]\n           gallery watch SECONDS PICTURE.bmp READINGS (gallery.py starts it)");
    return 2;
  }
  Twelve gpu;
  WNDCLASSA kind{};
  kind.lpfnWndProc = OnMessage, kind.hInstance = GetModuleHandleA(nullptr), kind.lpszClassName = "memgov-gallery", kind.hCursor = LoadCursor(nullptr, IDC_ARROW);
  RegisterClassA(&kind);
  RECT size{0, 0, kWidth, kHeight};
  constexpr DWORD style = WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX;
  AdjustWindowRect(&size, style, FALSE);
  const HWND window = CreateWindowA(kind.lpszClassName, "memgov", style | WS_VISIBLE, CW_USEDEFAULT, CW_USEDEFAULT, size.right - size.left, size.bottom - size.top,
                                    nullptr, nullptr, kind.hInstance, nullptr);
  if (!window)
    TRY("CreateWindow", HRESULT_FROM_WIN32(GetLastError()));
  Screen screen(gpu, window);
  // con la ventana ya abierta, como un juego: hay capas que no pueden abrirla si antes se gastó todo
  screen.Draw({{}, 1, ""}, nullptr);
  Picture picture{{}, 1, ""};
  Bars bars;
  bool ready = false;
  const char *file = argc >= 4 ? argv[3] : nullptr;
  auto finish = [&](const std::string &title) {
    ready = true;
    printf("%s\n", title.c_str());
    fflush(stdout);
    SetWindowTextA(window, ("memgov - " + title).c_str());
  };
  if (make) {
    picture = make(gpu);
    finish(picture.title);
  }
  ULONGLONG begun = GetTickCount64();
  while (true) {
    for (MSG message; PeekMessageA(&message, nullptr, 0, 0, PM_REMOVE); DispatchMessageA(&message))
      if (message.message == WM_QUIT)
        ExitProcess(0);
    if (!ready) {
      bars = ReadBars(argv[4]);
      if (!bars.title.empty()) {
        finish(bars.title);
        begun = GetTickCount64();
      }
    }
    screen.Draw(picture, ready ? file : nullptr, bars);
    if (ready)
      file = nullptr;
    if (ready && seconds && GetTickCount64() - begun > seconds * 1000)
      ExitProcess(0);
  }
}
