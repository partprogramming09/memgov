// Base común para demos visuales de memgov: fuente bitmap 5x7 sobre ClearRenderTargetView,
// HUD integrado (incluido en el .bmp), tiempos de fotograma, datos DXGI y exportación JSON.
// Cero dependencias externas: solo Win32 + D3D12 + DXGI + biblioteca estándar C++20.
#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

namespace memgov_demo {

constexpr UINT kWidth = 1280, kHeight = 720, kFrames = 2;
constexpr LONG kHeaderH = 74, kFooterH = 68;
constexpr DXGI_FORMAT kFormat = DXGI_FORMAT_R8G8B8A8_UNORM;

// Paleta sobria de alto contraste (clara, legible en capturas y en ventana)
struct Palette {
  static constexpr float kBg[4]      = {0.97f, 0.98f, 0.99f, 1.0f};  // #F8FAFC
  static constexpr float kCard[4]    = {1.00f, 1.00f, 1.00f, 1.0f};  // #FFFFFF
  static constexpr float kBorder[4]  = {0.88f, 0.91f, 0.94f, 1.0f};  // #E2E8F0
  static constexpr float kInk[4]     = {0.06f, 0.09f, 0.16f, 1.0f};  // #0F172A
  static constexpr float kMuted[4]   = {0.39f, 0.45f, 0.55f, 1.0f};  // #64748B
  static constexpr float kBlue[4]    = {0.15f, 0.39f, 0.92f, 1.0f};  // #2563EB
  static constexpr float kGreen[4]   = {0.09f, 0.64f, 0.29f, 1.0f};  // #16A34A
  static constexpr float kAmber[4]   = {0.85f, 0.47f, 0.02f, 1.0f};  // #D97706
  static constexpr float kRed[4]     = {0.86f, 0.15f, 0.15f, 1.0f};  // #DC2626
  static constexpr float kGrey[4]    = {0.58f, 0.64f, 0.72f, 1.0f};  // #94A3B8
};

enum ColorId : UINT {
  cBg = 0, cCard, cBorder, cInk, cMuted, cBlue, cGreen, cAmber, cRed, cGrey, cCount
};

inline const float *ColorPtr(UINT id) {
  static constexpr const float *kAll[cCount] = {
    Palette::kBg, Palette::kCard, Palette::kBorder, Palette::kInk, Palette::kMuted,
    Palette::kBlue, Palette::kGreen, Palette::kAmber, Palette::kRed, Palette::kGrey
  };
  return kAll[id < cCount ? id : cInk];
}

// Fuente bitmap 5x7 mínima para ASCII imprimible (mayúsculas, dígitos y signos básicos).
// Cada carácter son 7 filas de 5 bits (bit 4 = izquierda, bit 0 = derecha).
inline const uint8_t *Glyph5x7(char ch) {
  if (ch >= 'a' && ch <= 'z') ch = static_cast<char>(ch - 'a' + 'A');
  static constexpr uint8_t kBlank[7] = {0, 0, 0, 0, 0, 0, 0};
  static constexpr struct { char c; uint8_t r[7]; } kFont[] = {
    {'0', {0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E}},
    {'1', {0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E}},
    {'2', {0x0E, 0x11, 0x01, 0x06, 0x08, 0x10, 0x1F}},
    {'3', {0x1F, 0x02, 0x04, 0x02, 0x01, 0x11, 0x0E}},
    {'4', {0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02}},
    {'5', {0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E}},
    {'6', {0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E}},
    {'7', {0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08}},
    {'8', {0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E}},
    {'9', {0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C}},
    {'A', {0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11}},
    {'B', {0x1E, 0x11, 0x11, 0x1E, 0x11, 0x11, 0x1E}},
    {'C', {0x0E, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0E}},
    {'D', {0x1C, 0x12, 0x11, 0x11, 0x11, 0x12, 0x1C}},
    {'E', {0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F}},
    {'F', {0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x10}},
    {'G', {0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0F}},
    {'H', {0x11, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11}},
    {'I', {0x0E, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E}},
    {'J', {0x07, 0x02, 0x02, 0x02, 0x02, 0x12, 0x0C}},
    {'K', {0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11}},
    {'L', {0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1F}},
    {'M', {0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11}},
    {'N', {0x11, 0x19, 0x15, 0x13, 0x11, 0x11, 0x11}},
    {'O', {0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E}},
    {'P', {0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10}},
    {'Q', {0x0E, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0D}},
    {'R', {0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11}},
    {'S', {0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E}},
    {'T', {0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04}},
    {'U', {0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E}},
    {'V', {0x11, 0x11, 0x11, 0x11, 0x11, 0x0A, 0x04}},
    {'W', {0x11, 0x11, 0x11, 0x15, 0x15, 0x1B, 0x11}},
    {'X', {0x11, 0x11, 0x0A, 0x04, 0x0A, 0x11, 0x11}},
    {'Y', {0x11, 0x11, 0x0A, 0x04, 0x04, 0x04, 0x04}},
    {'Z', {0x1F, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1F}},
    {'.', {0x00, 0x00, 0x00, 0x00, 0x00, 0x0C, 0x0C}},
    {',', {0x00, 0x00, 0x00, 0x00, 0x04, 0x04, 0x08}},
    {':', {0x00, 0x0C, 0x0C, 0x00, 0x0C, 0x0C, 0x00}},
    {'-', {0x00, 0x00, 0x00, 0x1F, 0x00, 0x00, 0x00}},
    {'+', {0x00, 0x04, 0x04, 0x1F, 0x04, 0x04, 0x00}},
    {'/', {0x01, 0x02, 0x02, 0x04, 0x08, 0x08, 0x10}},
    {'%', {0x19, 0x19, 0x02, 0x04, 0x08, 0x13, 0x13}},
    {'(', {0x02, 0x04, 0x08, 0x08, 0x08, 0x04, 0x02}},
    {')', {0x08, 0x04, 0x02, 0x02, 0x02, 0x04, 0x08}},
    {'[', {0x0E, 0x08, 0x08, 0x08, 0x08, 0x08, 0x0E}},
    {']', {0x0E, 0x02, 0x02, 0x02, 0x02, 0x02, 0x0E}},
    {'#', {0x0A, 0x0A, 0x1F, 0x0A, 0x1F, 0x0A, 0x0A}},
    {'=', {0x00, 0x00, 0x1F, 0x00, 0x1F, 0x00, 0x00}},
    {'>', {0x10, 0x08, 0x04, 0x02, 0x04, 0x08, 0x10}},
    {'<', {0x02, 0x04, 0x08, 0x10, 0x08, 0x04, 0x02}},
    {'_', {0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x1F}},
    {'|', {0x04, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04}},
  };
  for (const auto &g : kFont)
    if (g.c == ch) return g.r;
  return kBlank;
}

struct Canvas {
  std::array<std::vector<D3D12_RECT>, cCount> layers;

  void Clear() {
    for (auto &v : layers) v.clear();
  }

  void Rect(ColorId c, LONG x, LONG y, LONG w, LONG h) {
    if (w <= 0 || h <= 0) return;
    LONG x0 = std::clamp(x, 0L, static_cast<LONG>(kWidth));
    LONG y0 = std::clamp(y, 0L, static_cast<LONG>(kHeight));
    LONG x1 = std::clamp(x + w, 0L, static_cast<LONG>(kWidth));
    LONG y1 = std::clamp(y + h, 0L, static_cast<LONG>(kHeight));
    if (x1 > x0 && y1 > y0)
      layers[c].push_back({x0, y0, x1, y1});
  }

  void Frame(ColorId border, ColorId fill, LONG x, LONG y, LONG w, LONG h, LONG t = 1) {
    // 4 tiras en lugar de rectángulo lleno: el orden de dibujo es por ColorId y un borde sólido taparía rellenos menores (cBg, cCard).
    Rect(border, x, y, w, t);
    Rect(border, x, y + h - t, w, t);
    Rect(border, x, y + t, t, h - 2 * t);
    Rect(border, x + w - t, y + t, t, h - 2 * t);
    Rect(fill, x + t, y + t, w - 2 * t, h - 2 * t);
  }

  void Text(ColorId c, LONG x, LONG y, const std::string &s, LONG scale = 2) {
    LONG cx = x;
    for (char ch : s) {
      if (ch == ' ') {
        cx += 6 * scale;
        continue;
      }
      const uint8_t *rows = Glyph5x7(ch);
      for (int r = 0; r < 7; r++) {
        uint8_t bits = rows[r];
        for (int col = 0; col < 5; col++) {
          if (bits & (1u << (4 - col)))
            Rect(c, cx + col * scale, y + r * scale, scale, scale);
        }
      }
      cx += 6 * scale;
    }
  }

  // Dibuja cabecera limpia + pie con leyenda y controles
  void DrawChrome(const std::string &title, const std::string &subtitle, const std::string &kpi,
                  const std::string &legend, const std::string &controls) {
    Rect(cCard, 0, 0, kWidth, kHeaderH);
    Rect(cBorder, 0, kHeaderH - 1, kWidth, 1);
    Text(cInk, 24, 16, title, 3);
    Text(cMuted, 24, 46, subtitle, 2);
    if (!kpi.empty()) {
      LONG kw = static_cast<LONG>(kpi.size()) * 12 + 24;
      Frame(cBorder, cBg, kWidth - kw - 24, 18, kw, 38, 1);
      Text(cBlue, kWidth - kw - 12, 30, kpi, 2);
    }
    LONG fy = kHeight - kFooterH;
    Rect(cCard, 0, fy, kWidth, kFooterH);
    Rect(cBorder, 0, fy, kWidth, 1);
    Text(cInk, 24, fy + 12, legend, 2);
    if (!controls.empty()) {
      Text(cMuted, 24, fy + 38, controls, 2);
    }
  }
};

struct AdapterInfo {
  std::string name = "Unknown GPU";
  UINT64 budget_mb = 0;
  UINT64 dedicated_mb = 0;
};

inline AdapterInfo QueryAdapter() {
  AdapterInfo info;
  ComPtr<IDXGIFactory4> factory;
  if (FAILED(CreateDXGIFactory1(IID_PPV_ARGS(&factory)))) return info;
  ComPtr<IDXGIAdapter1> a1;
  if (FAILED(factory->EnumAdapters1(0, &a1))) return info;
  DXGI_ADAPTER_DESC1 desc{};
  if (SUCCEEDED(a1->GetDesc1(&desc))) {
    info.dedicated_mb = desc.DedicatedVideoMemory / (1024ULL * 1024ULL);
    info.name.clear();
    for (wchar_t wc : desc.Description) {
      if (!wc) break;
      info.name.push_back(wc < 128 ? static_cast<char>(wc) : '?');
    }
  }
  ComPtr<IDXGIAdapter3> a3;
  if (SUCCEEDED(a1.As(&a3))) {
    DXGI_QUERY_VIDEO_MEMORY_INFO mem{};
    if (SUCCEEDED(a3->QueryVideoMemoryInfo(0, DXGI_MEMORY_SEGMENT_GROUP_LOCAL, &mem)))
      info.budget_mb = mem.Budget / (1024ULL * 1024ULL);
  }
  return info;
}

struct Clock {
  LARGE_INTEGER freq{};
  Clock() { QueryPerformanceFrequency(&freq); }
  double NowMs() const {
    LARGE_INTEGER now{};
    QueryPerformanceCounter(&now);
    return static_cast<double>(now.QuadPart) * 1000.0 / static_cast<double>(freq.QuadPart);
  }
};

struct Stats {
  double median_ms = 0, p95_ms = 0, max_ms = 0;
};

inline Stats SummarizeMs(std::vector<double> samples) {
  if (samples.empty()) return {};
  std::sort(samples.begin(), samples.end());
  size_t n = samples.size();
  return {samples[n / 2], samples[std::min(n - 1, (n * 95) / 100)], samples.back()};
}

inline std::string Fmt1(double v) {
  char buf[64];
  snprintf(buf, sizeof buf, "%.1f", v);
  return buf;
}

inline std::string Fmt2(double v) {
  char buf[64];
  snprintf(buf, sizeof buf, "%.2f", v);
  return buf;
}

inline bool SaveMetricsJson(const char *path, const std::string &demo, const AdapterInfo &gpu,
                            const std::string &summary, const std::vector<std::pair<std::string, double>> &metrics) {
  FILE *f = fopen(path, "wb");
  if (!f) return false;
  fprintf(f, "{\n  \"demo\": \"%s\",\n  \"gpu\": \"%s\",\n  \"budget_mb\": %llu,\n  \"summary\": \"%s\",\n  \"metrics\": {",
          demo.c_str(), gpu.name.c_str(), static_cast<unsigned long long>(gpu.budget_mb), summary.c_str());
  for (size_t i = 0; i < metrics.size(); i++)
    fprintf(f, "%s\n    \"%s\": %.3f", i ? "," : "", metrics[i].first.c_str(), metrics[i].second);
  fprintf(f, "\n  }\n}\n");
  return fclose(f) == 0;
}

}  // namespace memgov_demo
