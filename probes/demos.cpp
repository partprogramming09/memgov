// Catálogo unificado de 18 demos visuales e interactivas de memgov (0 dependencias externas).
// Incluye HUD legible dentro del propio .bmp, tiempos, datos DXGI, perillas (+/-/Space/W/R/S) y exportación JSON.
// Uso: demos <nombre|--list> [--count N] [--size-mb N] [--seconds N] [--sweep] [--save out.bmp] [--json out.json]
#define main exam_main
#include "exam.cpp"
#undef main

#include "common.hpp"

using namespace memgov_demo;

namespace {

struct Options {
  std::string name;
  UINT count = 0;      // 0 = valor por defecto de cada demo
  UINT size_mb = 0;
  UINT seconds = 0;    // 0 = hasta cerrar la ventana
  bool sweep = false;
  bool toggle = false; // Space alterna característica (ON/OFF o modo)
  std::string save_bmp;
  std::string save_json;
};

struct DemoResult {
  std::string title;
  std::string subtitle;
  std::string kpi;
  std::string legend;
  std::string controls = "+/- LOAD   SPACE TOGGLE   W SWEEP   R RERUN   S SAVE   ESC QUIT";
  std::vector<std::pair<std::string, double>> metrics;

  // Representación visual: cuadrícula de baldosas, barras o pares comparativos
  enum ViewKind { kGrid, kBars, kCompare, kSwatch } view = kBars;
  UINT columns = 1;
  std::vector<ColorId> tiles;
  struct Bar { std::string label; double val; double ref; ColorId color; };
  std::vector<Bar> bars;
  double y_max = 0.0;
  std::string y_unit = "MS";
  // Para kCompare / kSwatch
  std::string left_label, right_label;
  double left_val = 0, right_val = 0;
  ColorId left_color = cGreen, right_color = cAmber;
};

struct WindowState {
  int delta = 0;
  bool rerun = false;
  bool toggle = false;
  bool sweep = false;
  bool save = false;
  bool quit = false;
};

LRESULT CALLBACK DemoWndProc(HWND hwnd, UINT msg, WPARAM w, LPARAM l) {
  auto *st = reinterpret_cast<WindowState *>(GetWindowLongPtrA(hwnd, GWLP_USERDATA));
  if (msg == WM_DESTROY) {
    if (st) st->quit = true;
    PostQuitMessage(0);
    return 0;
  }
  if (msg == WM_KEYDOWN && st) {
    if (w == VK_ESCAPE) { st->quit = true; PostQuitMessage(0); }
    else if (w == VK_OEM_PLUS || w == VK_ADD) { st->delta += 1; st->rerun = true; }
    else if (w == VK_OEM_MINUS || w == VK_SUBTRACT) { st->delta -= 1; st->rerun = true; }
    else if (w == VK_SPACE) { st->toggle = !st->toggle; st->rerun = true; }
    else if (w == 'R') { st->rerun = true; }
    else if (w == 'W') { st->sweep = true; st->rerun = true; }
    else if (w == 'S') { st->save = true; }
  }
  return DefWindowProcA(hwnd, msg, w, l);
}

struct DemoScreen {
  Twelve &gpu;
  ComPtr<IDXGISwapChain3> chain;
  ComPtr<ID3D12DescriptorHeap> views;
  ComPtr<ID3D12Resource> frames[kFrames];

  DemoScreen(Twelve &on, HWND window) : gpu(on) {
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
    return {views->GetCPUDescriptorHandleForHeapStart().ptr +
            static_cast<SIZE_T>(i) * gpu.device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_RTV)};
  }

  void Render(const DemoResult &res, const char *save_bmp) {
    Canvas c;
    c.DrawChrome(res.title, res.subtitle, res.kpi, res.legend, res.controls);
    const LONG plotX = 36, plotY = kHeaderH + 22, plotW = kWidth - 72, plotH = kHeight - kHeaderH - kFooterH - 44;
    c.Frame(cBorder, cCard, plotX, plotY, plotW, plotH, 1);

    const LONG inX = plotX + 24, inY = plotY + 24, inW = plotW - 48, inH = plotH - 56;

    if (res.view == DemoResult::kGrid && !res.tiles.empty()) {
      UINT cols = std::max(res.columns, 1u);
      UINT rows = (static_cast<UINT>(res.tiles.size()) + cols - 1) / cols;
      LONG cw = std::max(2L, inW / static_cast<LONG>(cols));
      LONG ch = std::max(2L, inH / static_cast<LONG>(std::max(rows, 1u)));
      LONG gap = cw > 12 ? 3 : 1;
      for (UINT i = 0; i < res.tiles.size(); i++) {
        LONG x = inX + static_cast<LONG>(i % cols) * cw;
        LONG y = inY + static_cast<LONG>(i / cols) * ch;
        c.Rect(res.tiles[i], x + gap, y + gap, std::max(1L, cw - gap * 2), std::max(1L, ch - gap * 2));
      }
    } else if (res.view == DemoResult::kBars && !res.bars.empty()) {
      double top = res.y_max > 0 ? res.y_max : 0.01;
      for (const auto &b : res.bars) top = std::max({top, b.val * 1.15, b.ref * 1.15});
      // Eje Y limpio
      c.Text(cMuted, inX, inY, Fmt1(top) + " " + res.y_unit, 2);
      c.Rect(cBorder, inX, inY + 22, inW, 1);
      c.Rect(cBorder, inX, inY + inH, inW, 2);
      LONG usableH = inH - 28;
      LONG n = static_cast<LONG>(res.bars.size());
      LONG slot = std::max(4L, inW / std::max(n, 1L));
      LONG barW = std::max(2L, slot - std::min(16L, slot / 4));
      for (LONG i = 0; i < n; i++) {
        const auto &b = res.bars[i];
        LONG bx = inX + i * slot + (slot - barW) / 2;
        LONG bh = static_cast<LONG>(std::clamp(b.val / top, 0.0, 1.0) * usableH);
        c.Rect(b.color, bx, inY + inH - bh, barW, bh);
        if (b.ref > 0) {
          LONG ry = inY + inH - static_cast<LONG>(std::clamp(b.ref / top, 0.0, 1.0) * usableH);
          c.Rect(cInk, bx - 2, ry, barW + 4, 2);
        }
        if (n <= 12 && !b.label.empty()) {
          c.Text(cMuted, bx, inY + inH + 8, b.label, 2);
        }
      }
    } else if (res.view == DemoResult::kCompare) {
      double top = std::max({res.left_val, res.right_val, 0.01}) * 1.25;
      LONG colW = inW / 2 - 40;
      LONG maxBarH = inH - 80;
      auto drawCol = [&](LONG x, const std::string &lbl, double val, ColorId col) {
        c.Text(cInk, x, inY, lbl, 3);
        c.Text(col, x, inY + 32, Fmt2(val) + " " + res.y_unit, 3);
        LONG bh = std::max(8L, static_cast<LONG>((val / top) * maxBarH));
        c.Rect(cBg, x, inY + 72, colW, maxBarH);
        c.Rect(col, x, inY + 72 + maxBarH - bh, colW, bh);
      };
      drawCol(inX + 20, res.left_label, res.left_val, res.left_color);
      drawCol(inX + inW / 2 + 20, res.right_label, res.right_val, res.right_color);
    } else if (res.view == DemoResult::kSwatch) {
      LONG boxW = inW / 2 - 40, boxH = inH - 80;
      c.Text(cInk, inX + 20, inY, res.left_label, 3);
      c.Frame(res.left_color == cCard ? cGrey : cBorder, res.left_color, inX + 20, inY + 42, boxW, boxH, 2);
      c.Text(cInk, inX + inW / 2 + 20, inY, res.right_label, 3);
      c.Frame(res.right_color == cCard ? cGrey : cBorder, res.right_color, inX + inW / 2 + 20, inY + 42, boxW, boxH, 2);
    }

    const UINT now = chain->GetCurrentBackBufferIndex();
    gpu.Turn(frames[now].Get(), D3D12_RESOURCE_STATE_PRESENT, D3D12_RESOURCE_STATE_RENDER_TARGET);
    gpu.list->ClearRenderTargetView(View(now), Palette::kBg, 0, nullptr);
    for (UINT id = 0; id < cCount; id++) {
      if (!c.layers[id].empty())
        gpu.list->ClearRenderTargetView(View(now), ColorPtr(id),
                                        static_cast<UINT>(c.layers[id].size()), c.layers[id].data());
    }
    if (save_bmp && *save_bmp) {
      gpu.Turn(frames[now].Get(), D3D12_RESOURCE_STATE_RENDER_TARGET, D3D12_RESOURCE_STATE_COPY_SOURCE);
      D3D12_TEXTURE_COPY_LOCATION to{}, from{};
      to.pResource = gpu.transfer[1].Get(), to.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT;
      to.PlacedFootprint = {0, {kFormat, kWidth, kHeight, 1, kWidth * 4}};
      from.pResource = frames[now].Get(), from.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
      gpu.list->CopyTextureRegion(&to, 0, 0, 0, &from, nullptr);
      gpu.Turn(frames[now].Get(), D3D12_RESOURCE_STATE_COPY_SOURCE, D3D12_RESOURCE_STATE_PRESENT);
      gpu.Run();
      SaveBmp(save_bmp);
    } else {
      gpu.Turn(frames[now].Get(), D3D12_RESOURCE_STATE_RENDER_TARGET, D3D12_RESOURCE_STATE_PRESENT);
      gpu.Run();
    }
    TRY("Present", chain->Present(1, 0));
  }

  void SaveBmp(const char *file) {
    uint8_t *got = nullptr;
    constexpr UINT bytes = kWidth * kHeight * 4;
    const D3D12_RANGE all{0, bytes}, none{0, 0};
    TRY("Map", gpu.transfer[1]->Map(0, &all, reinterpret_cast<void **>(&got)));
    std::vector<uint8_t> pixels(got, got + bytes);
    gpu.transfer[1]->Unmap(0, &none);
    for (size_t i = 0; i < pixels.size(); i += 4) std::swap(pixels[i], pixels[i + 2]);
    BITMAPFILEHEADER head{};
    head.bfType = 0x4D42, head.bfOffBits = sizeof(head) + sizeof(BITMAPINFOHEADER), head.bfSize = head.bfOffBits + bytes;
    BITMAPINFOHEADER info{};
    info.biSize = sizeof info, info.biWidth = kWidth, info.biHeight = -static_cast<LONG>(kHeight), info.biPlanes = 1, info.biBitCount = 32;
    FILE *f = fopen(file, "wb");
    const bool ok = f && fwrite(&head, sizeof head, 1, f) == 1 && fwrite(&info, sizeof info, 1, f) == 1 && fwrite(pixels.data(), bytes, 1, f) == 1;
    if (!f || fclose(f) || !ok) printf("ERR cannot write %s\n", file);
  }
};

// ---------------- Las 18 demos ----------------

// 01 samplers: 2048 samplers simultáneos (detecta el tope 1024 de Metal M1/M2)
DemoResult RunSamplers(Twelve &gpu, const AdapterInfo &ai, const Options &opt) {
  UINT n = opt.count ? std::clamp(opt.count, 64u, 2048u) : 2048u;
  n = (n / 16) * 16;
  sampler_count = std::max(n, 64u);
  Clock clk;
  double t0 = clk.NowMs();
  SamplerReader reader(gpu);
  UINT wrong = 0;
  HRESULT hr = reader.Wrong(sampler_count, 1, &wrong);
  double ms = clk.NowMs() - t0;
  DemoResult r;
  r.view = DemoResult::kGrid;
  r.columns = 64;
  r.tiles.assign(sampler_count, cGrey);
  for (size_t i = 0; i < reader.right.size(); i++)
    r.tiles[i] = reader.right[i] ? cGreen : cAmber;
  UINT refused = sampler_count - static_cast<UINT>(reader.right.size());
  r.title = "01 SAMPLERS (DX12)";
  r.subtitle = ai.name + "  |  BUDGET " + std::to_string(ai.budget_mb) + " MB  |  TIME " + Fmt1(ms) + " MS";
  r.kpi = std::to_string(wrong) + " WRONG / " + std::to_string(sampler_count);
  r.legend = "GREEN: OK   AMBER: WRONG READ   GREY: REFUSED (" + std::to_string(refused) + ")";
  r.metrics = {{"count", sampler_count}, {"wrong", wrong}, {"refused", refused}, {"ms", ms}, {"hr", static_cast<double>(hr)}};
  return r;
}

// 02 times: 40 query heaps de timestamps GPU
DemoResult RunTimes(Twelve &gpu, const AdapterInfo &ai, const Options &opt) {
  heap_count = opt.count ? std::clamp(opt.count, 4u, 64u) : 40u;
  Clock clk;
  double t0 = clk.NowMs();
  Heaps h = TryHeaps(gpu);
  double ms = clk.NowMs() - t0;
  DemoResult r;
  r.view = DemoResult::kGrid;
  r.columns = 10;
  r.tiles.assign(heap_count, cGrey);
  UINT ok = 0, blank = 0;
  for (size_t i = 0; i < h.right.size(); i++) {
    r.tiles[i] = h.right[i] ? cGreen : cAmber;
    ok += h.right[i];
    blank += !h.right[i];
  }
  UINT refused = heap_count - static_cast<UINT>(h.right.size());
  r.title = "02 GPU TIMESTAMPS (DX12)";
  r.subtitle = ai.name + "  |  " + std::to_string(heap_count) + " HEAPS  |  " + Fmt1(ms) + " MS";
  r.kpi = std::to_string(ok) + "/" + std::to_string(heap_count) + " OK";
  r.legend = "GREEN: VALID   AMBER: BLANK (" + std::to_string(blank) + ")   GREY: REFUSED (" + std::to_string(refused) + ")";
  r.metrics = {{"count", heap_count}, {"ok", ok}, {"blank", blank}, {"refused", refused}, {"ms", ms}};
  return r;
}

// 03 levels: recargas sucesivas de texturas (mide tiempos y picos de creación/liberación)
DemoResult RunLevels(Twelve &gpu, const AdapterInfo &ai, const Options &opt) {
  UINT rounds = opt.count ? std::clamp(opt.count, 2u, 12u) : 6u;
  UINT size_mb = opt.size_mb ? std::clamp(opt.size_mb, 32u, 512u) : 128u;
  UINT textures = std::max(1u, size_mb / 16u);
  Clock clk;
  DemoResult r;
  r.view = DemoResult::kBars;
  r.y_unit = "MS";
  std::vector<double> times;
  for (UINT i = 0; i < rounds; i++) {
    double t0 = clk.NowMs();
    std::vector<ComPtr<ID3D12Resource>> level;
    for (UINT k = 0; k < textures; k++) {
      D3D12_RESOURCE_DESC d{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 2048, 2048, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_NONE};
      level.push_back(gpu.Create(d, D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COMMON));
    }
    gpu.Draw();
    level.clear();
    gpu.Draw();
    double ms = clk.NowMs() - t0;
    times.push_back(ms);
    r.bars.push_back({"L" + std::to_string(i + 1), ms, 0, cBlue});
  }
  Stats st = SummarizeMs(times);
  r.title = "03 LEVEL RELOADS (DX12)";
  r.subtitle = ai.name + "  |  " + std::to_string(rounds) + " ROUNDS X " + std::to_string(size_mb) + " MB";
  r.kpi = "MED " + Fmt1(st.median_ms) + " MS";
  r.legend = "BLUE: RELOAD + FREE TIME PER LEVEL   MAX: " + Fmt1(st.max_ms) + " MS";
  r.metrics = {{"rounds", rounds}, {"size_mb", size_mb}, {"median_ms", st.median_ms}, {"max_ms", st.max_ms}};
  return r;
}

// 04 shaders: compilación y ejecución de shaders compute únicos por vuelta
DemoResult RunShaders(Twelve &gpu, const AdapterInfo &ai, const Options &opt) {
  UINT per_lap = opt.count ? std::clamp(opt.count, 10u, 150u) : 40u;
  Clock clk;
  D3D12_ROOT_PARAMETER part{};
  part.ParameterType = D3D12_ROOT_PARAMETER_TYPE_UAV;
  auto root = Root(gpu, {1, &part, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_NONE});
  auto seen = gpu.Create({D3D12_RESOURCE_DIMENSION_BUFFER, 0, 65536, 1, 1, 1, DXGI_FORMAT_UNKNOWN, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS},
                         D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COMMON);
  DemoResult r;
  r.view = DemoResult::kBars;
  r.y_unit = "MS";
  double total_ms = 0;
  for (UINT lap = 0; lap < 3; lap++) {
    double t0 = clk.NowMs();
    for (UINT i = 0; i < per_lap; i++) {
      auto blob = Compile(Shader(lap * per_lap + i));
      D3D12_COMPUTE_PIPELINE_STATE_DESC desc{};
      desc.pRootSignature = root.Get(), desc.CS = {blob->GetBufferPointer(), blob->GetBufferSize()};
      ComPtr<ID3D12PipelineState> pso;
      TRY("CreateComputePipelineState", gpu.device->CreateComputePipelineState(&desc, IID_PPV_ARGS(&pso)));
      gpu.list->SetComputeRootSignature(root.Get());
      gpu.list->SetPipelineState(pso.Get());
      gpu.list->SetComputeRootUnorderedAccessView(0, seen->GetGPUVirtualAddress());
      gpu.list->Dispatch(1, 1, 1);
      gpu.Run();
    }
    double ms = clk.NowMs() - t0;
    total_ms += ms;
    r.bars.push_back({"LAP " + std::to_string(lap + 1), ms, 0, cBlue});
  }
  r.title = "04 UNIQUE SHADERS (DX12)";
  r.subtitle = ai.name + "  |  3 LAPS X " + std::to_string(per_lap) + " SHADERS";
  r.kpi = Fmt1(total_ms / (3.0 * per_lap)) + " MS/SH";
  r.legend = "BLUE: TIME PER LAP OF UNIQUE COMPUTE SHADERS";
  r.metrics = {{"per_lap", per_lap}, {"total_ms", total_ms}, {"ms_per_shader", total_ms / (3.0 * per_lap)}};
  return r;
}

// 05 leaks: ciclos repetidos de recursos pequeños
DemoResult RunLeaks(Twelve &gpu, const AdapterInfo &ai, const Options &opt) {
  UINT cycles = opt.count ? std::clamp(opt.count, 50u, 1200u) : 300u;
  Clock clk;
  DemoResult r;
  r.view = DemoResult::kBars;
  r.y_unit = "MS";
  double total_ms = 0;
  for (UINT lap = 0; lap < 3; lap++) {
    double t0 = clk.NowMs();
    for (UINT i = 0; i < cycles; i++) {
      auto b = gpu.Buffer(65536, D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COMMON);
      (void)b;
    }
    gpu.Draw();
    double ms = clk.NowMs() - t0;
    total_ms += ms;
    r.bars.push_back({"LAP " + std::to_string(lap + 1), ms, 0, cGreen});
  }
  r.title = "05 SMALL CYCLES (DX12)";
  r.subtitle = ai.name + "  |  3 LAPS X " + std::to_string(cycles) + " BUFFERS";
  r.kpi = Fmt1(total_ms) + " MS";
  r.legend = "GREEN: CREATE + DESTROY TIME PER LAP";
  r.metrics = {{"cycles", cycles}, {"total_ms", total_ms}};
  return r;
}

// 06 lent: 16 texturas prestadas con OfferResources / ReclaimResources (DX11)
DemoResult RunLent(Twelve &, const AdapterInfo &ai, const Options &) {
  constexpr UINT parts = 16;
  Lender lender(true);
  lender.Make(parts);
  DemoResult r;
  r.view = DemoResult::kGrid;
  r.columns = 8;
  r.tiles.assign(parts, cGrey);
  bool back = SUCCEEDED(lender.Lend());
  for (int i = 0; back && i < 30; i++) { lender.gpu.Draw(); Sleep(5); }
  back = back && SUCCEEDED(lender.AskBack());
  UINT ok = 0, silent = 0, lost = 0, changed = 0;
  for (UINT i = 0; back && i < parts; i++) {
    const bool s = lender.lost[i] == Lender::kUntouched;
    if (!s && lender.lost[i]) { r.tiles[i] = cBlue; lost++; }
    else if (lender.Intact(i)) { r.tiles[i] = s ? cAmber : cGreen; silent += s; ok += !s; }
    else { r.tiles[i] = cRed; changed++; }
  }
  r.title = "06 LENT TEXTURES (DX11)";
  r.subtitle = ai.name + "  |  OFFER / RECLAIM 16 TEXTURES";
  r.kpi = std::to_string(silent) + " SILENT / 16";
  r.legend = "GREEN: OK (" + std::to_string(ok) + ")  AMBER: SILENT (" + std::to_string(silent) + ")  BLUE: LOST (" + std::to_string(lost) + ")  RED: CORRUPT (" + std::to_string(changed) + ")";
  r.metrics = {{"ok", ok}, {"silent", silent}, {"lost", lost}, {"changed", changed}};
  return r;
}

// 07 lists: grabación y ejecución de listas largas de Dispatch
DemoResult RunLists(Twelve &gpu, const AdapterInfo &ai, const Options &opt) {
  UINT calls = opt.count ? std::clamp(opt.count, 1000u, 50000u) : 10000u;
  Clock clk;
  const auto code = Compile("cbuffer c : register(b0) { uint4 v[4]; };\nRWByteAddressBuffer seen : register(u0);\n"
                            "[numthreads(1, 1, 1)] void main() { seen.Store(0, v[0].x + v[3].w); }\n");
  D3D12_ROOT_PARAMETER part[2]{};
  part[0].ParameterType = D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS, part[0].Constants = {0, 0, 16};
  part[1].ParameterType = D3D12_ROOT_PARAMETER_TYPE_UAV;
  auto root = Root(gpu, {2, part, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_NONE});
  D3D12_COMPUTE_PIPELINE_STATE_DESC desc{};
  desc.pRootSignature = root.Get(), desc.CS = {code->GetBufferPointer(), code->GetBufferSize()};
  ComPtr<ID3D12PipelineState> pso;
  TRY("CreateComputePipelineState", gpu.device->CreateComputePipelineState(&desc, IID_PPV_ARGS(&pso)));
  auto seen = gpu.Create({D3D12_RESOURCE_DIMENSION_BUFFER, 0, 65536, 1, 1, 1, DXGI_FORMAT_UNKNOWN, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS},
                         D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COMMON);
  DemoResult r;
  r.view = DemoResult::kBars;
  r.y_unit = "MS";
  std::vector<double> times;
  for (UINT i = 0; i < 6; i++) {
    double t0 = clk.NowMs();
    ComPtr<ID3D12CommandAllocator> alloc;
    ComPtr<ID3D12GraphicsCommandList> list;
    TRY("CreateCommandAllocator", gpu.device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&alloc)));
    TRY("CreateCommandList", gpu.device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, alloc.Get(), nullptr, IID_PPV_ARGS(&list)));
    list->SetComputeRootSignature(root.Get());
    list->SetPipelineState(pso.Get());
    list->SetComputeRootUnorderedAccessView(1, seen->GetGPUVirtualAddress());
    for (UINT k = 0; k < calls; k++) {
      uint32_t v[16] = {k, k + 1, k + 2, k + 3};
      list->SetComputeRoot32BitConstants(0, 16, v, 0);
      list->Dispatch(1, 1, 1);
    }
    TRY("Close", list->Close());
    ID3D12CommandList *one[] = {list.Get()};
    gpu.queue->ExecuteCommandLists(1, one);
    gpu.Draw();
    double ms = clk.NowMs() - t0;
    times.push_back(ms);
    r.bars.push_back({"#" + std::to_string(i + 1), ms, 0, cBlue});
  }
  Stats st = SummarizeMs(times);
  r.title = "07 LONG COMMAND LISTS (DX12)";
  r.subtitle = ai.name + "  |  6 LISTS X " + std::to_string(calls) + " DISPATCHES";
  r.kpi = "MED " + Fmt1(st.median_ms) + " MS";
  r.legend = "BLUE: RECORD + EXECUTE + RELEASE TIME PER LIST";
  r.metrics = {{"calls", calls}, {"median_ms", st.median_ms}, {"max_ms", st.max_ms}};
  return r;
}

// 08 indirect: ExecuteIndirect con miles de comandos permitidos y pocos reales
DemoResult RunIndirect(Twelve &gpu, const AdapterInfo &ai, const Options &opt) {
  UINT max_draws = opt.count ? std::clamp(opt.count, 256u, 8192u) : 4096u;
  Clock clk;
  const auto vs = Compile("float4 main(uint i : SV_VertexID) : SV_Position { return float4(i & 1, i >> 1, 0, 1); }\n", "vs_5_0");
  auto root = Root(gpu, {0, nullptr, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_NONE});
  D3D12_GRAPHICS_PIPELINE_STATE_DESC desc{};
  desc.pRootSignature = root.Get(), desc.VS = {vs->GetBufferPointer(), vs->GetBufferSize()};
  desc.SampleMask = ~0u, desc.SampleDesc.Count = 1;
  desc.RasterizerState.FillMode = D3D12_FILL_MODE_SOLID, desc.RasterizerState.CullMode = D3D12_CULL_MODE_NONE;
  desc.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
  desc.NumRenderTargets = 1, desc.RTVFormats[0] = kFormat;
  ComPtr<ID3D12PipelineState> pso;
  TRY("CreateGraphicsPipelineState", gpu.device->CreateGraphicsPipelineState(&desc, IID_PPV_ARGS(&pso)));
  D3D12_INDIRECT_ARGUMENT_DESC arg{};
  arg.Type = D3D12_INDIRECT_ARGUMENT_TYPE_DRAW_INDEXED;
  D3D12_COMMAND_SIGNATURE_DESC sig_desc{sizeof(D3D12_DRAW_INDEXED_ARGUMENTS), 1, &arg, 0};
  ComPtr<ID3D12CommandSignature> sig;
  TRY("CreateCommandSignature", gpu.device->CreateCommandSignature(&sig_desc, nullptr, IID_PPV_ARGS(&sig)));
  auto args_buf = gpu.Buffer(max_draws * sizeof(D3D12_DRAW_INDEXED_ARGUMENTS), D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_INDIRECT_ARGUMENT);
  auto count_buf = gpu.Buffer(4096, D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_INDIRECT_ARGUMENT);
  DemoResult r;
  r.view = DemoResult::kBars;
  r.y_unit = "MS";
  std::vector<double> times;
  for (UINT i = 0; i < 6; i++) {
    double t0 = clk.NowMs();
    gpu.list->SetGraphicsRootSignature(root.Get());
    gpu.list->SetPipelineState(pso.Get());
    gpu.list->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    gpu.list->ExecuteIndirect(sig.Get(), max_draws, args_buf.Get(), 0, count_buf.Get(), 0);
    gpu.Run();
    double ms = clk.NowMs() - t0;
    times.push_back(ms);
    r.bars.push_back({"#" + std::to_string(i + 1), ms, 0, cAmber});
  }
  Stats st = SummarizeMs(times);
  r.title = "08 EXECUTE INDIRECT (DX12)";
  r.subtitle = ai.name + "  |  MAX " + std::to_string(max_draws) + " DRAWS (0 REAL)";
  r.kpi = "MED " + Fmt1(st.median_ms) + " MS";
  r.legend = "AMBER: EXECUTEINDIRECT OVERHEAD WITH LARGE MAXCOUNT";
  r.metrics = {{"max_draws", max_draws}, {"median_ms", st.median_ms}};
  return r;
}

// 09 pipelines (NUEVA - PR #833): miles de PSOs gráficos vivos con input layouts distintos
DemoResult RunPipelines(Twelve &gpu, const AdapterInfo &ai, const Options &opt) {
  UINT total = opt.count ? std::clamp(opt.count, 100u, 4000u) : 1000u;
  Clock clk;
  const auto vs = Compile(
      "struct VSIn { float3 p : POSITION; float3 n : NORMAL; float2 uv : TEXCOORD0; float4 c : COLOR0; };\n"
      "float4 main(VSIn i) : SV_Position { return float4(i.p + i.n * 0.01, 1.0) + i.c * 0.0 + float4(i.uv, 0, 0) * 0.0; }\n",
      "vs_5_0");
  const auto ps = Compile("float4 main() : SV_Target { return float4(0.2, 0.5, 0.9, 1.0); }\n", "ps_5_0");
  auto root = Root(gpu, {0, nullptr, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_ALLOW_INPUT_ASSEMBLER_INPUT_LAYOUT});

  const D3D12_INPUT_ELEMENT_DESC elems[4] = {
      {"POSITION", 0, DXGI_FORMAT_R32G32B32_FLOAT, 0, 0, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
      {"NORMAL", 0, DXGI_FORMAT_R32G32B32_FLOAT, 0, 12, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
      {"TEXCOORD", 0, DXGI_FORMAT_R32G32_FLOAT, 0, 24, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
      {"COLOR", 0, DXGI_FORMAT_R32G32B32A32_FLOAT, 0, 32, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
  };

  DemoResult r;
  r.view = DemoResult::kBars;
  r.y_unit = "MS";
  std::vector<ComPtr<ID3D12PipelineState>> kept;
  kept.reserve(total);
  UINT step = std::max(1u, total / 8u);
  double t_all = clk.NowMs();
  for (UINT b = 0; b < total; b += step) {
    UINT chunk = std::min(step, total - b);
    double t0 = clk.NowMs();
    for (UINT i = 0; i < chunk; i++) {
      D3D12_GRAPHICS_PIPELINE_STATE_DESC d{};
      d.pRootSignature = root.Get();
      d.VS = {vs->GetBufferPointer(), vs->GetBufferSize()};
      d.PS = {ps->GetBufferPointer(), ps->GetBufferSize()};
      d.InputLayout = {elems, 4};
      d.SampleMask = ~0u, d.SampleDesc.Count = 1;
      d.RasterizerState.FillMode = D3D12_FILL_MODE_SOLID;
      d.RasterizerState.CullMode = ((b + i) & 1) ? D3D12_CULL_MODE_BACK : D3D12_CULL_MODE_NONE;
      d.BlendState.RenderTarget[0].RenderTargetWriteMask = static_cast<UINT8>(1 + ((b + i) % 15));
      d.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
      d.NumRenderTargets = 1, d.RTVFormats[0] = kFormat;
      ComPtr<ID3D12PipelineState> pso;
      TRY("CreateGraphicsPipelineState", gpu.device->CreateGraphicsPipelineState(&d, IID_PPV_ARGS(&pso)));
      kept.push_back(pso);
    }
    double ms = clk.NowMs() - t0;
    r.bars.push_back({std::to_string(b + chunk), ms, 0, cBlue});
  }
  double total_ms = clk.NowMs() - t_all;
  r.title = "09 GRAPHICS PIPELINES (PR #833)";
  r.subtitle = ai.name + "  |  " + std::to_string(total) + " LIVE GRAPHICS PSOS WITH INPUT LAYOUT";
  r.kpi = Fmt2(total_ms / total) + " MS/PSO";
  r.legend = "BLUE: CREATION TIME PER BATCH   TOTAL: " + Fmt1(total_ms) + " MS";
  r.metrics = {{"count", total}, {"total_ms", total_ms}, {"ms_per_pso", total_ms / total}};
  return r;
}

// 10 shader-cache (NUEVA): primera pasada fría vs segunda pasada caliente (caché)
DemoResult RunShaderCache(Twelve &gpu, const AdapterInfo &ai, const Options &opt) {
  UINT count = opt.count ? std::clamp(opt.count, 10u, 120u) : 30u;
  Clock clk;
  std::vector<ComPtr<ID3DBlob>> blobs;
  for (UINT i = 0; i < count; i++) blobs.push_back(Compile(Shader(5000 + i)));
  D3D12_ROOT_PARAMETER part{};
  part.ParameterType = D3D12_ROOT_PARAMETER_TYPE_UAV;
  auto root = Root(gpu, {1, &part, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_NONE});

  auto pass = [&]() {
    double t0 = clk.NowMs();
    for (auto &b : blobs) {
      D3D12_COMPUTE_PIPELINE_STATE_DESC d{};
      d.pRootSignature = root.Get(), d.CS = {b->GetBufferPointer(), b->GetBufferSize()};
      ComPtr<ID3D12PipelineState> pso;
      TRY("CreateComputePipelineState", gpu.device->CreateComputePipelineState(&d, IID_PPV_ARGS(&pso)));
    }
    return clk.NowMs() - t0;
  };
  double cold_ms = pass();
  double warm_ms = pass();

  DemoResult r;
  r.view = DemoResult::kCompare;
  r.y_unit = "MS";
  r.left_label = "COLD PASS";
  r.right_label = "WARM CACHE";
  r.left_val = cold_ms;
  r.right_val = warm_ms;
  r.left_color = cAmber;
  r.right_color = cGreen;
  double speedup = warm_ms > 0.01 ? cold_ms / warm_ms : 1.0;
  r.title = "10 SHADER CACHE (COLD VS WARM)";
  r.subtitle = ai.name + "  |  " + std::to_string(count) + " COMPUTE SHADERS";
  r.kpi = Fmt1(speedup) + "X FASTER";
  r.legend = "AMBER: FIRST COMPILE   GREEN: CACHED REPEAT";
  r.metrics = {{"count", count}, {"cold_ms", cold_ms}, {"warm_ms", warm_ms}, {"speedup", speedup}};
  return r;
}

// 11 practice-live (NUEVA): escena controlada tipo mini-juego (keep / levels / stream)
DemoResult RunPracticeLive(Twelve &gpu, const AdapterInfo &ai, const Options &opt) {
  UINT size_mb = opt.size_mb ? std::clamp(opt.size_mb, 32u, 512u) : 128u;
  UINT frames = opt.count ? std::clamp(opt.count, 10u, 120u) : 30u;
  Clock clk;
  UINT tex_count = std::max(1u, size_mb / 16u);
  std::vector<ComPtr<ID3D12Resource>> pool;
  for (UINT k = 0; k < tex_count; k++) {
    D3D12_RESOURCE_DESC d{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 2048, 2048, 1, 1, kFormat, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_NONE};
    pool.push_back(gpu.Create(d, D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COMMON));
  }
  DemoResult r;
  r.view = DemoResult::kBars;
  r.y_unit = "MS";
  std::vector<double> ft;
  for (UINT f = 0; f < frames; f++) {
    double t0 = clk.NowMs();
    if (opt.toggle && (f % 10 == 0)) {
      pool.pop_back();
      D3D12_RESOURCE_DESC d{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 2048, 2048, 1, 1, kFormat, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_NONE};
      pool.push_back(gpu.Create(d, D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COMMON));
    }
    gpu.Draw();
    double ms = clk.NowMs() - t0;
    ft.push_back(ms);
    if (f < 24) r.bars.push_back({"", ms, 16.6, ms > 16.6 ? cAmber : cGreen});
  }
  Stats st = SummarizeMs(ft);
  r.title = std::string("11 PRACTICE LIVE (") + (opt.toggle ? "STREAM" : "KEEP") + ")";
  r.subtitle = ai.name + "  |  POOL " + std::to_string(size_mb) + " MB  |  P95 " + Fmt1(st.p95_ms) + " MS";
  r.kpi = Fmt1(st.median_ms > 0.01 ? 1000.0 / st.median_ms : 0.0) + " FPS";
  r.legend = "GREEN: <= 16.6 MS   AMBER: > 16.6 MS   SPACE: KEEP/STREAM";
  r.metrics = {{"size_mb", size_mb}, {"median_ms", st.median_ms}, {"p95_ms", st.p95_ms}, {"max_ms", st.max_ms}};
  return r;
}

// 12 pipeline-stats (NUEVA): impacto de D3D12_QUERY_TYPE_PIPELINE_STATISTICS ON vs OFF con un render target real
DemoResult RunPipelineStats(Twelve &gpu, const AdapterInfo &ai, const Options &opt) {
  UINT draws = opt.count ? std::clamp(opt.count, 50u, 8000u) : 1500u;
  Clock clk;
  const auto vs = Compile(
      "float4 main(uint i : SV_VertexID) : SV_Position {\n"
      "  float2 p = (i == 0) ? float2(-0.5, -0.5) : ((i == 1) ? float2(0.5, -0.5) : float2(0.0, 0.5));\n"
      "  return float4(p, 0.0, 1.0);\n"
      "}\n",
      "vs_5_0");
  const auto ps = Compile("float4 main() : SV_Target { return float4(0.1, 0.7, 0.4, 1.0); }\n", "ps_5_0");
  auto root = Root(gpu, {0, nullptr, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_NONE});
  D3D12_GRAPHICS_PIPELINE_STATE_DESC desc{};
  desc.pRootSignature = root.Get();
  desc.VS = {vs->GetBufferPointer(), vs->GetBufferSize()};
  desc.PS = {ps->GetBufferPointer(), ps->GetBufferSize()};
  desc.BlendState.RenderTarget[0].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
  desc.SampleMask = ~0u, desc.SampleDesc.Count = 1;
  desc.RasterizerState.FillMode = D3D12_FILL_MODE_SOLID, desc.RasterizerState.CullMode = D3D12_CULL_MODE_NONE;
  desc.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
  desc.NumRenderTargets = 1, desc.RTVFormats[0] = kFormat;
  ComPtr<ID3D12PipelineState> pso;
  TRY("CreateGraphicsPipelineState", gpu.device->CreateGraphicsPipelineState(&desc, IID_PPV_ARGS(&pso)));

  constexpr UINT kRtSize = 512;
  auto rt = gpu.Create({D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, kRtSize, kRtSize, 1, 1, kFormat, {1, 0},
                        D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET},
                       D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_RENDER_TARGET);
  D3D12_DESCRIPTOR_HEAP_DESC rtv_desc{D3D12_DESCRIPTOR_HEAP_TYPE_RTV, 1, D3D12_DESCRIPTOR_HEAP_FLAG_NONE, 0};
  ComPtr<ID3D12DescriptorHeap> rtv_heap;
  TRY("CreateDescriptorHeap", gpu.device->CreateDescriptorHeap(&rtv_desc, IID_PPV_ARGS(&rtv_heap)));
  const D3D12_CPU_DESCRIPTOR_HANDLE rtv = rtv_heap->GetCPUDescriptorHandleForHeapStart();
  gpu.device->CreateRenderTargetView(rt.Get(), nullptr, rtv);
  const D3D12_VIEWPORT vp{0.0f, 0.0f, static_cast<float>(kRtSize), static_cast<float>(kRtSize), 0.0f, 1.0f};
  const D3D12_RECT scissor{0, 0, static_cast<LONG>(kRtSize), static_cast<LONG>(kRtSize)};
  const float clear_color[4] = {0.05f, 0.05f, 0.08f, 1.0f};

  D3D12_QUERY_HEAP_DESC qd{D3D12_QUERY_HEAP_TYPE_PIPELINE_STATISTICS, 16, 0};
  ComPtr<ID3D12QueryHeap> qheap;
  TRY("CreateQueryHeap", gpu.device->CreateQueryHeap(&qd, IID_PPV_ARGS(&qheap)));

  auto run_one = [&](bool with_stats) {
    double t0 = clk.NowMs();
    gpu.list->OMSetRenderTargets(1, &rtv, FALSE, nullptr);
    gpu.list->RSSetViewports(1, &vp);
    gpu.list->RSSetScissorRects(1, &scissor);
    gpu.list->ClearRenderTargetView(rtv, clear_color, 0, nullptr);
    gpu.list->SetGraphicsRootSignature(root.Get());
    gpu.list->SetPipelineState(pso.Get());
    gpu.list->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    if (with_stats) gpu.list->BeginQuery(qheap.Get(), D3D12_QUERY_TYPE_PIPELINE_STATISTICS, 0);
    for (UINT i = 0; i < draws; i++) gpu.list->DrawInstanced(3, 1, 0, 0);
    if (with_stats) {
      gpu.list->EndQuery(qheap.Get(), D3D12_QUERY_TYPE_PIPELINE_STATISTICS, 0);
      gpu.list->ResolveQueryData(qheap.Get(), D3D12_QUERY_TYPE_PIPELINE_STATISTICS, 0, 1, gpu.transfer[1].Get(), 0);
    }
    gpu.Run();
    return clk.NowMs() - t0;
  };
  run_one(false);
  run_one(true);
  std::vector<double> off_samples, on_samples;
  for (int f = 0; f < 10; f++) {
    off_samples.push_back(run_one(false));
    on_samples.push_back(run_one(true));
  }
  double off_ms = SummarizeMs(off_samples).median_ms;
  double on_ms = SummarizeMs(on_samples).median_ms;

  DemoResult r;
  r.view = DemoResult::kCompare;
  r.y_unit = "MS";
  r.left_label = "STATS OFF";
  r.right_label = "STATS ON";
  r.left_val = off_ms;
  r.right_val = on_ms;
  r.left_color = cGreen;
  r.right_color = on_ms > off_ms * 1.25 ? cRed : cBlue;
  double ratio = off_ms > 0.01 ? on_ms / off_ms : 1.0;
  r.title = "12 PIPELINE STATS QUERY (DX12)";
  r.subtitle = ai.name + "  |  " + std::to_string(draws) + " DRAWS/FRAME  |  512X512 RT";
  r.kpi = Fmt2(ratio) + "X COST";
  r.legend = "GREEN: WITHOUT PIPELINE_STATISTICS   RED/BLUE: WITH QUERY ACTIVE";
  r.metrics = {{"draws", draws}, {"off_ms", off_ms}, {"on_ms", on_ms}, {"ratio", ratio}};
  return r;
}

// 13 occlusion (NUEVA): impacto de consultas de oclusión por cuadro (PR #806)
DemoResult RunOcclusion(Twelve &gpu, const AdapterInfo &ai, const Options &opt) {
  UINT queries = opt.count ? std::clamp(opt.count, 16u, 512u) : 128u;
  Clock clk;
  const auto vs = Compile("float4 main(uint i : SV_VertexID) : SV_Position { return float4((i & 1) * 0.5, (i >> 1) * 0.5, 0, 1); }\n", "vs_5_0");
  auto root = Root(gpu, {0, nullptr, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_NONE});
  D3D12_GRAPHICS_PIPELINE_STATE_DESC desc{};
  desc.pRootSignature = root.Get(), desc.VS = {vs->GetBufferPointer(), vs->GetBufferSize()};
  desc.SampleMask = ~0u, desc.SampleDesc.Count = 1;
  desc.RasterizerState.FillMode = D3D12_FILL_MODE_SOLID, desc.RasterizerState.CullMode = D3D12_CULL_MODE_NONE;
  desc.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
  desc.NumRenderTargets = 1, desc.RTVFormats[0] = kFormat;
  ComPtr<ID3D12PipelineState> pso;
  TRY("CreateGraphicsPipelineState", gpu.device->CreateGraphicsPipelineState(&desc, IID_PPV_ARGS(&pso)));
  D3D12_QUERY_HEAP_DESC qd{D3D12_QUERY_HEAP_TYPE_OCCLUSION, queries, 0};
  ComPtr<ID3D12QueryHeap> qheap;
  TRY("CreateQueryHeap", gpu.device->CreateQueryHeap(&qd, IID_PPV_ARGS(&qheap)));

  auto measure = [&](bool with_occ) {
    std::vector<double> s;
    for (int f = 0; f < 8; f++) {
      double t0 = clk.NowMs();
      gpu.list->SetGraphicsRootSignature(root.Get());
      gpu.list->SetPipelineState(pso.Get());
      gpu.list->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
      for (UINT i = 0; i < queries; i++) {
        if (with_occ) gpu.list->BeginQuery(qheap.Get(), D3D12_QUERY_TYPE_OCCLUSION, i);
        gpu.list->DrawInstanced(3, 1, 0, 0);
        if (with_occ) gpu.list->EndQuery(qheap.Get(), D3D12_QUERY_TYPE_OCCLUSION, i);
      }
      if (with_occ) gpu.list->ResolveQueryData(qheap.Get(), D3D12_QUERY_TYPE_OCCLUSION, 0, queries, gpu.transfer[1].Get(), 0);
      gpu.Run();
      s.push_back(clk.NowMs() - t0);
    }
    return SummarizeMs(s).median_ms;
  };
  double off_ms = measure(false), on_ms = measure(true);

  DemoResult r;
  r.view = DemoResult::kCompare;
  r.y_unit = "MS";
  r.left_label = "OCCLUSION OFF";
  r.right_label = "OCCLUSION ON";
  r.left_val = off_ms;
  r.right_val = on_ms;
  r.left_color = cGreen;
  r.right_color = on_ms > off_ms * 1.3 ? cAmber : cBlue;
  r.title = "13 OCCLUSION QUERIES (PR #806)";
  r.subtitle = ai.name + "  |  " + std::to_string(queries) + " QUERIES/FRAME";
  r.kpi = Fmt2(off_ms > 0.01 ? on_ms / off_ms : 1.0) + "X COST";
  r.legend = "GREEN: NO OCCLUSION   AMBER/BLUE: WITH OCCLUSION QUERIES";
  r.metrics = {{"queries", queries}, {"off_ms", off_ms}, {"on_ms", on_ms}};
  return r;
}

// 14 late-samplers (NUEVA - PR #832): samplers fijos vs reescritos justo antes de usar
DemoResult RunLateSamplers(Twelve &gpu, const AdapterInfo &ai, const Options &opt) {
  UINT count = opt.count ? std::clamp(opt.count, 16u, 512u) : 128u;
  count = (count / 16) * 16;
  Clock clk;
  SamplerReader reader(gpu);
  D3D12_DESCRIPTOR_HEAP_DESC hd{D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER, count, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE, 0};
  ComPtr<ID3D12DescriptorHeap> heap;
  TRY("CreateDescriptorHeap", gpu.device->CreateDescriptorHeap(&hd, IID_PPV_ARGS(&heap)));
  UINT inc = gpu.device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER);
  auto write_all = [&](UINT seed) {
    for (UINT i = 0; i < count; i++) {
      D3D12_SAMPLER_DESC sd = SamplerAt((i + seed) % 1024);
      gpu.device->CreateSampler(&sd, {heap->GetCPUDescriptorHandleForHeapStart().ptr + static_cast<SIZE_T>(i) * inc});
    }
  };
  write_all(0);
  auto measure = [&](bool mutate) {
    std::vector<double> s;
    for (UINT f = 0; f < 10; f++) {
      double t0 = clk.NowMs();
      if (mutate) write_all(f + 1);
      ID3D12DescriptorHeap *heaps[] = {reader.view.Get(), heap.Get()};
      gpu.list->SetDescriptorHeaps(2, heaps);
      gpu.list->SetComputeRootSignature(reader.root.Get());
      gpu.list->SetPipelineState(reader.pipeline.Get());
      gpu.list->SetComputeRootDescriptorTable(0, reader.view->GetGPUDescriptorHandleForHeapStart());
      gpu.list->SetComputeRootUnorderedAccessView(2, reader.seen->GetGPUVirtualAddress());
      for (UINT first = 0; first < count; first += kGroup) {
        gpu.list->SetComputeRootDescriptorTable(1, {heap->GetGPUDescriptorHandleForHeapStart().ptr + static_cast<UINT64>(first) * inc});
        gpu.list->SetComputeRoot32BitConstant(3, first, 0);
        gpu.list->Dispatch(1, 1, 1);
      }
      gpu.Run();
      s.push_back(clk.NowMs() - t0);
    }
    return SummarizeMs(s).median_ms;
  };
  double static_ms = measure(false), late_ms = measure(true);

  DemoResult r;
  r.view = DemoResult::kCompare;
  r.y_unit = "MS";
  r.left_label = "STATIC HEAP";
  r.right_label = "LATE MUTATED";
  r.left_val = static_ms;
  r.right_val = late_ms;
  r.left_color = cGreen;
  r.right_color = late_ms > static_ms * 1.5 ? cAmber : cBlue;
  r.title = "14 LATE SAMPLERS (PR #832)";
  r.subtitle = ai.name + "  |  " + std::to_string(count) + " SAMPLERS/FRAME";
  r.kpi = Fmt2(static_ms > 0.01 ? late_ms / static_ms : 1.0) + "X COST";
  r.legend = "GREEN: STATIC SAMPLERS   AMBER/BLUE: REWRITTEN BEFORE DISPATCH";
  r.metrics = {{"count", count}, {"static_ms", static_ms}, {"late_ms", late_ms}};
  return r;
}

// 15 draw-views (NUEVA): coste de crear vistas SRV de textura en masa
DemoResult RunDrawViews(Twelve &gpu, const AdapterInfo &ai, const Options &opt) {
  UINT views = opt.count ? std::clamp(opt.count, 100u, 8000u) : 2000u;
  Clock clk;
  D3D12_RESOURCE_DESC td{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 256, 256, 1, 1, kFormat, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_NONE};
  auto tex = gpu.Create(td, D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COMMON);
  D3D12_DESCRIPTOR_HEAP_DESC hd{D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV, views, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE, 0};
  ComPtr<ID3D12DescriptorHeap> heap;
  TRY("CreateDescriptorHeap", gpu.device->CreateDescriptorHeap(&hd, IID_PPV_ARGS(&heap)));
  UINT inc = gpu.device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV);

  DemoResult r;
  r.view = DemoResult::kBars;
  r.y_unit = "MS";
  std::vector<double> times;
  for (int lap = 0; lap < 6; lap++) {
    double t0 = clk.NowMs();
    for (UINT i = 0; i < views; i++) {
      gpu.device->CreateShaderResourceView(tex.Get(), nullptr, {heap->GetCPUDescriptorHandleForHeapStart().ptr + static_cast<SIZE_T>(i) * inc});
    }
    double ms = clk.NowMs() - t0;
    times.push_back(ms);
    r.bars.push_back({"#" + std::to_string(lap + 1), ms, 0, cBlue});
  }
  Stats st = SummarizeMs(times);
  double us_per = (st.median_ms * 1000.0) / views;
  r.title = "15 TEXTURE VIEWS OVERHEAD";
  r.subtitle = ai.name + "  |  " + std::to_string(views) + " SRVS/LAP";
  r.kpi = Fmt2(us_per) + " US/VIEW";
  r.legend = "BLUE: TIME TO CREATE " + std::to_string(views) + " SRV DESCRIPTORS";
  r.metrics = {{"views", views}, {"median_ms", st.median_ms}, {"us_per_view", us_per}};
  return r;
}

// 16 barriers (NUEVA - PR #831): cómputo escribe → barrera UAV → lectura
DemoResult RunBarriers(Twelve &gpu, const AdapterInfo &ai, const Options &opt) {
  UINT cells = opt.count ? std::clamp(opt.count, 16u, 256u) : 64u;
  const auto write_cs = Compile("cbuffer C : register(b0) { uint val; };\nRWStructuredBuffer<uint> buf : register(u0);\n"
                                "[numthreads(1,1,1)] void main(uint3 id : SV_DispatchThreadID) { buf[id.x] = val; }\n");
  const auto copy_cs = Compile("StructuredBuffer<uint> src : register(t0);\nRWStructuredBuffer<uint> dst : register(u0);\n"
                               "[numthreads(1,1,1)] void main(uint3 id : SV_DispatchThreadID) { dst[id.x] = src[id.x]; }\n");
  D3D12_ROOT_PARAMETER wp[2]{};
  wp[0].ParameterType = D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS, wp[0].Constants = {0, 0, 1};
  wp[1].ParameterType = D3D12_ROOT_PARAMETER_TYPE_UAV;
  auto wroot = Root(gpu, {2, wp, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_NONE});
  D3D12_ROOT_PARAMETER cp[2]{};
  cp[0].ParameterType = D3D12_ROOT_PARAMETER_TYPE_SRV;
  cp[1].ParameterType = D3D12_ROOT_PARAMETER_TYPE_UAV;
  auto croot = Root(gpu, {2, cp, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_NONE});
  D3D12_COMPUTE_PIPELINE_STATE_DESC d1{};
  d1.pRootSignature = wroot.Get(), d1.CS = {write_cs->GetBufferPointer(), write_cs->GetBufferSize()};
  ComPtr<ID3D12PipelineState> wpso, cpso;
  TRY("CreateComputePipelineState", gpu.device->CreateComputePipelineState(&d1, IID_PPV_ARGS(&wpso)));
  D3D12_COMPUTE_PIPELINE_STATE_DESC d2{};
  d2.pRootSignature = croot.Get(), d2.CS = {copy_cs->GetBufferPointer(), copy_cs->GetBufferSize()};
  TRY("CreateComputePipelineState", gpu.device->CreateComputePipelineState(&d2, IID_PPV_ARGS(&cpso)));

  auto a = gpu.Create({D3D12_RESOURCE_DIMENSION_BUFFER, 0, cells * 4, 1, 1, 1, DXGI_FORMAT_UNKNOWN, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS},
                      D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_UNORDERED_ACCESS);
  auto b = gpu.Create({D3D12_RESOURCE_DIMENSION_BUFFER, 0, cells * 4, 1, 1, 1, DXGI_FORMAT_UNKNOWN, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS},
                      D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_UNORDERED_ACCESS);

  constexpr uint32_t kMagic = 0x5A3C1234u;
  gpu.list->SetComputeRootSignature(wroot.Get());
  gpu.list->SetPipelineState(wpso.Get());
  gpu.list->SetComputeRoot32BitConstant(0, kMagic, 0);
  gpu.list->SetComputeRootUnorderedAccessView(1, a->GetGPUVirtualAddress());
  gpu.list->Dispatch(cells, 1, 1);
  if (!opt.toggle) {
    D3D12_RESOURCE_BARRIER bar{};
    bar.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
    bar.Transition = {a.Get(), D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES, D3D12_RESOURCE_STATE_UNORDERED_ACCESS, D3D12_RESOURCE_STATE_NON_PIXEL_SHADER_RESOURCE};
    gpu.list->ResourceBarrier(1, &bar);
  }
  gpu.list->SetComputeRootSignature(croot.Get());
  gpu.list->SetPipelineState(cpso.Get());
  gpu.list->SetComputeRootShaderResourceView(0, a->GetGPUVirtualAddress());
  gpu.list->SetComputeRootUnorderedAccessView(1, b->GetGPUVirtualAddress());
  gpu.list->Dispatch(cells, 1, 1);
  gpu.Turn(b.Get(), D3D12_RESOURCE_STATE_UNORDERED_ACCESS, D3D12_RESOURCE_STATE_COPY_SOURCE);
  gpu.list->CopyBufferRegion(gpu.transfer[1].Get(), 0, b.Get(), 0, cells * 4);
  gpu.Run();

  uint32_t *got = nullptr;
  D3D12_RANGE all{0, cells * 4}, none{0, 0};
  TRY("Map", gpu.transfer[1]->Map(0, &all, reinterpret_cast<void **>(&got)));
  DemoResult r;
  r.view = DemoResult::kGrid;
  r.columns = 16;
  UINT ok = 0;
  for (UINT i = 0; i < cells; i++) {
    bool fresh = got[i] == kMagic;
    r.tiles.push_back(fresh ? cGreen : cAmber);
    ok += fresh;
  }
  gpu.transfer[1]->Unmap(0, &none);
  r.title = std::string("16 UAV BARRIERS (") + (opt.toggle ? "NO BARRIER" : "WITH BARRIER") + ")";
  r.subtitle = ai.name + "  |  COMPUTE WRITE -> READ COHERENCY";
  r.kpi = std::to_string(ok) + "/" + std::to_string(cells) + " FRESH";
  r.legend = "GREEN: FRESH DATA   AMBER: STALE DATA   SPACE: TOGGLE BARRIER";
  r.metrics = {{"cells", cells}, {"fresh", ok}, {"stale", cells - ok}};
  return r;
}

// 17 srgb-depth (NUEVA - PR #755): copia sRGB + limpieza de profundidad
DemoResult RunSrgbDepth(Twelve &gpu, const AdapterInfo &ai, const Options &opt) {
  UINT loops = opt.count ? std::clamp(opt.count, 5u, 60u) : 20u;
  Clock clk;
  D3D12_RESOURCE_DESC srgb_d{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 2048, 2048, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM_SRGB, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_NONE};
  D3D12_RESOURCE_DESC lin_d{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 2048, 2048, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_NONE};
  auto src_srgb = gpu.Create(srgb_d, D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COPY_SOURCE);
  auto dst_srgb = gpu.Create(srgb_d, D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COPY_DEST);
  auto src_lin = gpu.Create(lin_d, D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COPY_SOURCE);
  auto dst_lin = gpu.Create(lin_d, D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_COPY_DEST);

  auto measure = [&](ID3D12Resource *dst, ID3D12Resource *src) {
    std::vector<double> s;
    for (UINT i = 0; i < loops; i++) {
      double t0 = clk.NowMs();
      gpu.list->CopyResource(dst, src);
      gpu.Run();
      s.push_back(clk.NowMs() - t0);
    }
    return SummarizeMs(s).median_ms;
  };
  double lin_ms = measure(dst_lin.Get(), src_lin.Get());
  double srgb_ms = measure(dst_srgb.Get(), src_srgb.Get());

  DemoResult r;
  r.view = DemoResult::kCompare;
  r.y_unit = "MS";
  r.left_label = "LINEAR 2K COPY";
  r.right_label = "SRGB 2K COPY";
  r.left_val = lin_ms;
  r.right_val = srgb_ms;
  r.left_color = cGreen;
  r.right_color = srgb_ms > lin_ms * 1.4 ? cAmber : cBlue;
  r.title = "17 SRGB + DEPTH (M1/M2)";
  r.subtitle = ai.name + "  |  2048X2048 COPY COST";
  r.kpi = Fmt2(lin_ms > 0.01 ? srgb_ms / lin_ms : 1.0) + "X RATIO";
  r.legend = "GREEN: LINEAR UNORM   AMBER/BLUE: SRGB FORMAT";
  r.metrics = {{"linear_ms", lin_ms}, {"srgb_ms", srgb_ms}};
  return r;
}

// 18 border-color (NUEVA): muestrea fuera de [0,1] con borde verde (0, 1, 0, 1) en DX11 (por defecto) o DX12 (--toggle / Space)
DemoResult RunBorderColor(Twelve &gpu, const AdapterInfo &ai, const Options &opt) {
  float rr = 0, gg = 0, bb = 0, aa = 0;
  if (!opt.toggle) {
    Eleven d11;
    const auto cs = Compile(
        "Texture2D<float4> tex : register(t0);\n"
        "SamplerState smp : register(s0);\n"
        "RWByteAddressBuffer outb : register(u0);\n"
        "[numthreads(1,1,1)] void main() { outb.Store4(0, asuint(tex.SampleLevel(smp, float2(2.5, 2.5), 0))); }\n");
    ComPtr<ID3D11ComputeShader> shader;
    TRY("CreateComputeShader", d11.device->CreateComputeShader(cs->GetBufferPointer(), cs->GetBufferSize(), nullptr, &shader));
    std::vector<uint32_t> red(16 * 16, 0xFF0000FFu);
    D3D11_SUBRESOURCE_DATA init{red.data(), 16 * 4, 0};
    D3D11_TEXTURE2D_DESC td{16, 16, 1, 1, kFormat, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE, 0, 0};
    ComPtr<ID3D11Texture2D> tex;
    ComPtr<ID3D11ShaderResourceView> srv;
    TRY("CreateTexture2D", d11.device->CreateTexture2D(&td, &init, &tex));
    TRY("CreateShaderResourceView", d11.device->CreateShaderResourceView(tex.Get(), nullptr, &srv));
    D3D11_BUFFER_DESC ud{16, D3D11_USAGE_DEFAULT, D3D11_BIND_UNORDERED_ACCESS, 0, D3D11_RESOURCE_MISC_BUFFER_ALLOW_RAW_VIEWS, 0};
    D3D11_BUFFER_DESC sd_buf{16, D3D11_USAGE_STAGING, 0, D3D11_CPU_ACCESS_READ, 0, 0};
    ComPtr<ID3D11Buffer> outb, staging;
    TRY("CreateBuffer", d11.device->CreateBuffer(&ud, nullptr, &outb));
    TRY("CreateBuffer", d11.device->CreateBuffer(&sd_buf, nullptr, &staging));
    D3D11_UNORDERED_ACCESS_VIEW_DESC raw{DXGI_FORMAT_R32_TYPELESS, D3D11_UAV_DIMENSION_BUFFER, {}};
    raw.Buffer = {0, 4, D3D11_BUFFER_UAV_FLAG_RAW};
    ComPtr<ID3D11UnorderedAccessView> uav;
    TRY("CreateUnorderedAccessView", d11.device->CreateUnorderedAccessView(outb.Get(), &raw, &uav));
    D3D11_SAMPLER_DESC sd{};
    sd.Filter = D3D11_FILTER_MIN_MAG_MIP_POINT;
    sd.AddressU = sd.AddressV = sd.AddressW = D3D11_TEXTURE_ADDRESS_BORDER;
    sd.BorderColor[0] = 0.0f; sd.BorderColor[1] = 1.0f; sd.BorderColor[2] = 0.0f; sd.BorderColor[3] = 1.0f;
    sd.ComparisonFunc = D3D11_COMPARISON_NEVER;
    sd.MaxLOD = D3D11_FLOAT32_MAX;
    sd.MaxAnisotropy = 1;
    ComPtr<ID3D11SamplerState> smp;
    TRY("CreateSamplerState", d11.device->CreateSamplerState(&sd, &smp));
    ID3D11ShaderResourceView *srvs[] = {srv.Get()};
    ID3D11SamplerState *smps[] = {smp.Get()};
    ID3D11UnorderedAccessView *uavs[] = {uav.Get()};
    d11.context->CSSetShader(shader.Get(), nullptr, 0);
    d11.context->CSSetShaderResources(0, 1, srvs);
    d11.context->CSSetSamplers(0, 1, smps);
    d11.context->CSSetUnorderedAccessViews(0, 1, uavs, nullptr);
    d11.context->Dispatch(1, 1, 1);
    d11.context->CopyResource(staging.Get(), outb.Get());
    d11.Draw();
    D3D11_MAPPED_SUBRESOURCE map{};
    TRY("Map", d11.context->Map(staging.Get(), 0, D3D11_MAP_READ, 0, &map));
    const auto *got = static_cast<const float *>(map.pData);
    rr = got[0], gg = got[1], bb = got[2], aa = got[3];
    d11.context->Unmap(staging.Get(), 0);
  } else {
    const auto cs = Compile(
        "Texture2D<float4> tex : register(t0);\n"
        "SamplerState smp : register(s0);\n"
        "RWByteAddressBuffer outb : register(u0);\n"
        "[numthreads(1,1,1)] void main() { outb.Store4(0, asuint(tex.SampleLevel(smp, float2(2.5, 2.5), 0))); }\n");
    D3D12_DESCRIPTOR_RANGE srv{D3D12_DESCRIPTOR_RANGE_TYPE_SRV, 1, 0, 0, 0};
    D3D12_DESCRIPTOR_RANGE smp{D3D12_DESCRIPTOR_RANGE_TYPE_SAMPLER, 1, 0, 0, 0};
    D3D12_ROOT_PARAMETER p[3]{};
    p[0].ParameterType = D3D12_ROOT_PARAMETER_TYPE_DESCRIPTOR_TABLE, p[0].DescriptorTable = {1, &srv};
    p[1].ParameterType = D3D12_ROOT_PARAMETER_TYPE_DESCRIPTOR_TABLE, p[1].DescriptorTable = {1, &smp};
    p[2].ParameterType = D3D12_ROOT_PARAMETER_TYPE_UAV;
    auto root = Root(gpu, {3, p, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_NONE});
    D3D12_COMPUTE_PIPELINE_STATE_DESC pd{};
    pd.pRootSignature = root.Get(), pd.CS = {cs->GetBufferPointer(), cs->GetBufferSize()};
    ComPtr<ID3D12PipelineState> pso;
    TRY("CreateComputePipelineState", gpu.device->CreateComputePipelineState(&pd, IID_PPV_ARGS(&pso)));

    D3D12_RESOURCE_DESC td{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 16, 16, 1, 1, kFormat, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_NONE};
    auto tex = gpu.Create(td, D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_NON_PIXEL_SHADER_RESOURCE);
    auto outb = gpu.Create({D3D12_RESOURCE_DIMENSION_BUFFER, 0, 64, 1, 1, 1, DXGI_FORMAT_UNKNOWN, {1, 0}, D3D12_TEXTURE_LAYOUT_ROW_MAJOR, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS},
                           D3D12_HEAP_TYPE_DEFAULT, D3D12_RESOURCE_STATE_UNORDERED_ACCESS);
    D3D12_DESCRIPTOR_HEAP_DESC shd{D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV, 1, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE, 0};
    D3D12_DESCRIPTOR_HEAP_DESC smd{D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER, 1, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE, 0};
    ComPtr<ID3D12DescriptorHeap> sheap, smheap;
    TRY("CreateDescriptorHeap", gpu.device->CreateDescriptorHeap(&shd, IID_PPV_ARGS(&sheap)));
    TRY("CreateDescriptorHeap", gpu.device->CreateDescriptorHeap(&smd, IID_PPV_ARGS(&smheap)));
    gpu.device->CreateShaderResourceView(tex.Get(), nullptr, sheap->GetCPUDescriptorHandleForHeapStart());
    D3D12_SAMPLER_DESC sd{};
    sd.Filter = D3D12_FILTER_MIN_MAG_MIP_POINT;
    sd.AddressU = sd.AddressV = sd.AddressW = D3D12_TEXTURE_ADDRESS_MODE_BORDER;
    sd.BorderColor[0] = 0.0f; sd.BorderColor[1] = 1.0f; sd.BorderColor[2] = 0.0f; sd.BorderColor[3] = 1.0f;
    gpu.device->CreateSampler(&sd, smheap->GetCPUDescriptorHandleForHeapStart());

    ID3D12DescriptorHeap *heaps[] = {sheap.Get(), smheap.Get()};
    gpu.list->SetDescriptorHeaps(2, heaps);
    gpu.list->SetComputeRootSignature(root.Get());
    gpu.list->SetPipelineState(pso.Get());
    gpu.list->SetComputeRootDescriptorTable(0, sheap->GetGPUDescriptorHandleForHeapStart());
    gpu.list->SetComputeRootDescriptorTable(1, smheap->GetGPUDescriptorHandleForHeapStart());
    gpu.list->SetComputeRootUnorderedAccessView(2, outb->GetGPUVirtualAddress());
    gpu.list->Dispatch(1, 1, 1);
    gpu.Turn(outb.Get(), D3D12_RESOURCE_STATE_UNORDERED_ACCESS, D3D12_RESOURCE_STATE_COPY_SOURCE);
    gpu.list->CopyBufferRegion(gpu.transfer[1].Get(), 0, outb.Get(), 0, 16);
    gpu.Run();

    float *got = nullptr;
    D3D12_RANGE all{0, 16}, none{0, 0};
    TRY("Map", gpu.transfer[1]->Map(0, &all, reinterpret_cast<void **>(&got)));
    rr = got[0], gg = got[1], bb = got[2], aa = got[3];
    gpu.transfer[1]->Unmap(0, &none);
  }
  bool match = std::fabs(rr) < 0.05f && std::fabs(gg - 1.0f) < 0.05f && std::fabs(bb) < 0.05f;
  bool is_white = rr > 0.9f && gg > 0.9f && bb > 0.9f;

  DemoResult r;
  r.view = DemoResult::kSwatch;
  r.left_label = "ASKED: GREEN (0, 1, 0, 1)";
  r.right_label = "GOT: (" + Fmt1(rr) + ", " + Fmt1(gg) + ", " + Fmt1(bb) + ", " + Fmt1(aa) + ")";
  r.left_color = cGreen;
  r.right_color = match ? cGreen : (is_white ? cCard : cRed);
  r.title = std::string("18 SAMPLER BORDER COLOR (") + (opt.toggle ? "DX12" : "DX11") + ")";
  r.subtitle = ai.name + "  |  ADDRESS_MODE_BORDER AT UV (2.5, 2.5)  |  SPACE: DX11/DX12";
  r.kpi = match ? "MATCH" : "WRONG COLOR";
  r.legend = match ? "GREEN: BORDER COLOR RETURNED CORRECTLY" : "WHITE/RED: BORDER COLOR DOES NOT MATCH REQUESTED GREEN";
  r.metrics = {{"r", rr}, {"g", gg}, {"b", bb}, {"a", aa}, {"match", match ? 1.0 : 0.0}, {"dx12", opt.toggle ? 1.0 : 0.0}};
  return r;
}

struct DemoEntry {
  const char *name;
  const char *desc;
  UINT default_count;
  DemoResult (*run)(Twelve &, const AdapterInfo &, const Options &);
};

constexpr DemoEntry kDemos[] = {
    {"samplers",       "01  2048 D3D12 samplers (M1/M2 1024 cutoff)",      2048, RunSamplers},
    {"times",          "02  40 GPU timestamp query heaps",                 40,   RunTimes},
    {"levels",         "03  Level reload texture allocation timing",       6,    RunLevels},
    {"shaders",        "04  Unique compute shaders per lap",               40,   RunShaders},
    {"leaks",          "05  Repeated small buffer create/destroy cycles",  300,  RunLeaks},
    {"lent",           "06  DX11 Offer/Reclaim lent textures",             16,   RunLent},
    {"lists",          "07  Long D3D12 command lists (Dispatch)",          10000,RunLists},
    {"indirect",       "08  ExecuteIndirect large MaxCommandCount",        4096, RunIndirect},
    {"pipelines",      "09  Graphics PSOs + input layout (PR #833)",       1000, RunPipelines},
    {"shader-cache",   "10  Cold vs warm shader cache pass",               30,   RunShaderCache},
    {"practice-live",  "11  Controlled live texture pool scene",           30,   RunPracticeLive},
    {"pipeline-stats", "12  D3D12 pipeline statistics query ON vs OFF",    1500, RunPipelineStats},
    {"occlusion",      "13  D3D12 occlusion queries ON vs OFF (PR #806)",  128,  RunOcclusion},
    {"late-samplers",  "14  Static vs late-mutated samplers (PR #832)",    128,  RunLateSamplers},
    {"draw-views",     "15  Mass SRV creation overhead",                   2000, RunDrawViews},
    {"barriers",       "16  Compute-to-read UAV barrier coherency",        64,   RunBarriers},
    {"srgb-depth",     "17  Linear vs sRGB 2K copy overhead",              20,   RunSrgbDepth},
    {"border-color",   "18  Sampler BORDER address mode color check",      1,    RunBorderColor},
};

double PrimaryMetric(const DemoResult &r, std::string &unit_out) {
  static constexpr const char *kTimeKeys[] = {"median_ms", "on_ms", "late_ms", "srgb_ms", "total_ms", "ms"};
  for (const char *k : kTimeKeys)
    for (const auto &[mk, mv] : r.metrics)
      if (mk == k) { unit_out = "MS"; return mv; }
  for (const auto &[mk, mv] : r.metrics)
    if (mk == "wrong" || mk == "ok" || mk == "fresh") { unit_out = "CNT"; return mv; }
  unit_out = "VAL";
  return r.metrics.empty() ? 0.0 : r.metrics.back().second;
}

DemoResult RunSweep(const DemoEntry &entry, Twelve &gpu, const AdapterInfo &ai, const Options &base_opt) {
  static constexpr double kScales[] = {0.25, 0.5, 1.0, 1.5, 2.0};
  UINT anchor = base_opt.count ? base_opt.count : entry.default_count;
  DemoResult out;
  out.view = DemoResult::kBars;
  out.title = std::string("SWEEP: ") + entry.name;
  out.subtitle = ai.name + "  |  5 ESCALATING LOAD STEPS";
  double first_v = 0, last_v = 0;
  std::string unit = "MS";
  for (size_t i = 0; i < std::size(kScales); i++) {
    Options step = base_opt;
    step.count = std::max(4u, static_cast<UINT>(std::lround(anchor * kScales[i])));
    DemoResult one = entry.run(gpu, ai, step);
    double val = PrimaryMetric(one, unit);
    if (i == 0) first_v = val;
    last_v = val;
    out.bars.push_back({std::to_string(step.count), val, 0, i >= 3 && val > first_v * 3.0 ? cAmber : cBlue});
    out.metrics.push_back({"step_" + std::to_string(step.count), val});
  }
  out.y_unit = unit;
  out.kpi = Fmt1(first_v) + " -> " + Fmt1(last_v) + " " + unit;
  out.legend = "BLUE/AMBER: SCALING ACROSS 5 LOAD STEPS (25% TO 200%)";
  return out;
}

void PrintList() {
  puts("Available memgov demos:");
  for (const auto &d : kDemos) printf("  %-15s %s\n", d.name, d.desc);
}

}  // namespace

int main(int argc, char **argv) {
  Options opt;
  for (int i = 1; i < argc; i++) {
    std::string a = argv[i];
    if (a == "--list" || a == "-h" || a == "--help") { PrintList(); return 0; }
    else if (a == "--count" && i + 1 < argc) opt.count = static_cast<UINT>(strtoul(argv[++i], nullptr, 10));
    else if (a == "--size-mb" && i + 1 < argc) opt.size_mb = static_cast<UINT>(strtoul(argv[++i], nullptr, 10));
    else if (a == "--seconds" && i + 1 < argc) opt.seconds = static_cast<UINT>(strtoul(argv[++i], nullptr, 10));
    else if (a == "--sweep") opt.sweep = true;
    else if (a == "--toggle") opt.toggle = true;
    else if (a == "--save" && i + 1 < argc) opt.save_bmp = argv[++i];
    else if (a == "--json" && i + 1 < argc) opt.save_json = argv[++i];
    else if (opt.name.empty() && !a.empty() && a[0] != '-') opt.name = a;
    else { printf("ERR unknown option: %s\n", a.c_str()); return 2; }
  }
  const DemoEntry *chosen = nullptr;
  for (const auto &d : kDemos)
    if (opt.name == d.name) chosen = &d;
  if (!chosen) { PrintList(); return 2; }

  Twelve gpu;
  AdapterInfo ai = QueryAdapter();

  WNDCLASSA wc{};
  wc.lpfnWndProc = DemoWndProc, wc.hInstance = GetModuleHandleA(nullptr);
  wc.lpszClassName = "memgov-demos", wc.hCursor = LoadCursor(nullptr, IDC_ARROW);
  RegisterClassA(&wc);
  RECT wr{0, 0, kWidth, kHeight};
  constexpr DWORD style = WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX;
  AdjustWindowRect(&wr, style, FALSE);
  HWND hwnd = CreateWindowA(wc.lpszClassName, ("memgov demo - " + opt.name).c_str(), style | WS_VISIBLE,
                            CW_USEDEFAULT, CW_USEDEFAULT, wr.right - wr.left, wr.bottom - wr.top,
                            nullptr, nullptr, wc.hInstance, nullptr);
  WindowState st{};
  st.toggle = opt.toggle;
  st.sweep = opt.sweep;
  SetWindowLongPtrA(hwnd, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(&st));
  DemoScreen screen(gpu, hwnd);

  auto run_current = [&]() {
    opt.toggle = st.toggle;
    DemoResult res = st.sweep ? RunSweep(*chosen, gpu, ai, opt) : chosen->run(gpu, ai, opt);
    st.sweep = false;
    SetWindowTextA(hwnd, (res.title + " - " + res.kpi).c_str());
    screen.Render(res, opt.save_bmp.empty() ? nullptr : opt.save_bmp.c_str());
    if (!opt.save_json.empty())
      SaveMetricsJson(opt.save_json.c_str(), opt.name, ai, res.kpi, res.metrics);
    printf("OK %s: %s\n", opt.name.c_str(), res.kpi.c_str());
    return res;
  };

  DemoResult last = run_current();
  const ULONGLONG start_tick = GetTickCount64();
  MSG msg{};
  while (!st.quit) {
    while (PeekMessageA(&msg, nullptr, 0, 0, PM_REMOVE)) {
      TranslateMessage(&msg);
      DispatchMessageA(&msg);
    }
    if (st.rerun) {
      if (st.delta != 0) {
        UINT base = opt.count ? opt.count : chosen->default_count;
        opt.count = st.delta > 0 ? std::min(base * 2, 8192u) : std::max(base / 2, 16u);
        st.delta = 0;
      }
      st.rerun = false;
      last = run_current();
    }
    if (st.save) {
      st.save = false;
      std::string bmp = opt.save_bmp.empty() ? (opt.name + ".bmp") : opt.save_bmp;
      std::string js = opt.save_json.empty() ? (opt.name + ".json") : opt.save_json;
      screen.Render(last, bmp.c_str());
      SaveMetricsJson(js.c_str(), opt.name, ai, last.kpi, last.metrics);
      printf("SAVED %s %s\n", bmp.c_str(), js.c_str());
    }
    if (opt.seconds > 0 && GetTickCount64() - start_tick >= static_cast<ULONGLONG>(opt.seconds) * 1000ULL)
      break;
    Sleep(16);
  }
  return 0;
}
