# VitriFit DMA — temperature ramp và tensile

Studio chuyên biệt để phân tích DMA temperature ramp (E′, E″, tan δ theo T, kiểu tensile) và thử kéo đứt
(stress–strain), rồi xuất figure chuẩn ACS. Một project chứa được cả mẫu DMA và mẫu tensile.
Engine (`vitrifit_dma.engine`) không phụ thuộc UI, để VitriFit gọi lại sau.
Plan và quyết định của owner: `docs/DMA_RAMP_PLAN.md`.

## Trong VitriFit 2.0

Full profile → Quick Analysis → DMA & Tensile. Studio chạy cùng FastAPI server và lưu project .vdma riêng; các nghiên cứu cũ, Workbook DMA và Figure Studio của Research Workspace vẫn đọc kết quả đã lưu. Structural Alpha không truy cập được cả UI lẫn API của studio.

## Chạy độc lập

```
pip install -r requirements-dev.txt      # numpy, scipy, matplotlib, openpyxl, Pillow (không thêm gì mới)
python -m vitrifit_dma                    # mở http://127.0.0.1:8770/
python -m vitrifit_dma --port 8780 --no-browser
```

Trên Windows: nhấp đúp `run_dma.bat`. Server chỉ nghe ở 127.0.0.1 và từ chối POST từ origin khác.

## Quy trình

1. **Import files…**: CSV/TXT/XLSX. App đoán encoding, dấu phân cách, dấu thập phân, số dòng đầu cần bỏ và
   các cột. Người dùng xác nhận cột (T, E′, E″, tan δ, thời gian) và đơn vị (°C/K; Pa/kPa/MPa/GPa).
   Thiếu E″ thì tính E″ = tan δ·E′. Mỗi điểm giữ ID dòng gốc (`line-N` hoặc `sheet-row-N`).
2. **DMA ramp**: chọn đoạn (heating/cooling, tách theo điểm quay đầu như TH-01), chọn phương pháp, kéo chọn
   cửa sổ trên đồ thị (hoặc bấm ▲ ứng viên đỉnh tan δ), rồi **Confirm**.
   - Tα: đỉnh tan δ quan sát được. Có thể có nhiều đỉnh (Tα1, Tα2…); người dùng chọn từng đỉnh.
   - Đỉnh E″, FWHM của tan δ (baseline 0 hoặc tuyến tính).
   - E′ onset: hai bước (vùng glassy, rồi vùng chuyển tiếp); giao điểm hai đường thẳng trên log10 E′.
   - E′ glassy/rubbery: tại một nhiệt độ hoặc trung bình trong cửa sổ. T plateau do người dùng chọn, không có mặc định.
   - ν = E′/(3RT), Mc = ρ/ν khi nhập ρ (Settings).
3. **Replicates**: chỉ khi bật "Calculate mean ± SD" mới có cột mean ± SD (SD mẫu, n−1) theo nhóm.
4. **Figure**: F1 E′+tan δ, F2 E′/E″/tan δ ba panel, F3 tan δ chồng nhiều mẫu, F4 tóm tắt Tα. Chọn khổ ACS
   (82.55 mm cột đơn / 177.8 mm hai cột), xem preflight ACS, xuất SVG/PDF/TIFF (600 dpi, LZW)/PNG và CSV dữ liệu
   đã vẽ. Advanced settings đổi font, cỡ chữ, nét, tick, giới hạn trục, legend, nhãn panel; lưu/mở file `.vdmafmt`.
5. **Save project** (`.vdma`): lưu file gốc (base64 + SHA-256), tùy chọn import và recipe. Khi mở lại, app tính lại
   từ đầu và kiểm tra SHA.

## Tab Tensile (kéo đứt stress–strain)

Owner chốt ngày 2026-12-20: E do người dùng chọn vùng; điểm đứt do người dùng bấm chọn; nhận nhiều kiểu cột.
Mỗi vật liệu thường có 3–5 specimen (có thể nhiều hơn), mỗi specimen đo width và thickness riêng.

1. **Import.** Ở explorer chọn **Tensile**, rồi **Import files…** (chọn nhiều file cùng lúc được). Gán các cột có
   trong file: force, length L, displacement, stress, strain, time, kèm đơn vị. Phần **Calculation** chọn cách tính:
   - Stress từ: force / (width × thickness), hoặc cột stress của máy.
   - Strain từ: length (L − L0)/L0, displacement Δl/L0, hoặc cột strain của máy.
   Bảng **Specimens** nhập label, width, thickness, L0 (mm) cho từng file. Ô **Material** gom các file vào cùng
   một vật liệu. Sau này đổi kích thước hoặc cách tính trong **Analysis settings**; app import lại từ file gốc.
2. **Engineering hay true** (cả project, trong Analysis settings): true strain = ln(1+ε),
   true stress = σ·(1+ε) (giả thiết thể tích không đổi). Graph luôn hiển thị strain theo %.
3. **Young’s modulus E:** bấm **Initial region**, kéo chọn vùng tuyến tính, rồi **Confirm window**. E là độ dốc OLS
   (ANA-OLS-01). App báo R², số điểm, cảnh báo khi R² < 0.995. Có nút áp cùng vùng E cho mọi specimen.
4. **Break point:** chọn "Break point", bấm vào điểm đứt (chọn điểm bằng GI-PICK-01) rồi **Confirm**.
5. **Materials…:** sửa thành viên của mỗi vật liệu và chọn **đường đại diện**. App đề xuất specimen có εb, σmax và E
   gần trung bình vật liệu nhất (bảng điểm hiện độ lệch từng đại lượng); người dùng đổi được. Đường đại diện có ★.
6. **Kết quả:** E, σmax, ε tại σmax, σb, εb, toughness cho từng specimen. Specimen bị loại không tham gia thống kê hay đường đại diện. Mean ± SD (n−1) theo vật liệu chỉ hiện khi
   bật "Calculate mean ± SD".
7. **Figure:**
   - **T1** đường stress–strain của các specimen được chọn (mặc định đến điểm đứt, đánh dấu ×; có thể bật đường fit E).
   - **T2** tóm tắt bốn panel E, σmax, εb, toughness.
   - **T3** overlay đường đại diện của mỗi vật liệu, chú thích bằng tên vật liệu.
   - **T4** biểu đồ cột một đại lượng (E, σmax, εb, σb hoặc toughness): mean ± SD mỗi vật liệu, có thể hiện điểm
     từng specimen. Vẽ bằng SCIPLOT-01 `plot_bar`. Cần bật "Calculate mean ± SD".
   Mọi template xuất SVG/PDF/PNG/TIFF và CSV dữ liệu đã vẽ, kèm preflight ACS.

## Định nghĩa (definition id)

| id | Nội dung |
|---|---|
| `studio_turning_point_hysteresis_v1` | Tách đoạn tại điểm quay đầu ≥ ngưỡng (mặc định 2 °C). Giống TH-01 |
| `studio_dma_tan_delta_peak_v1` | Cực đại tan δ quan sát được, duy nhất, không nằm ở biên cửa sổ. Giống TH-01 |
| `studio_storage_modulus_tangent_intersection_v1` | Giao điểm hai đường OLS trên log10 E′. Giống TH-01 |
| `dma_tan_delta_peak_candidates_v1` | Ứng viên đỉnh (scipy `find_peaks`, prominence ≥ 2% khoảng giá trị). Chỉ là gợi ý |
| `dma_loss_modulus_peak_v1` | Cực đại E″ trong cửa sổ, cùng quy tắc như Tα |
| `dma_tan_delta_peak_shape_v1` | FWHM của tan δ |
| `dma_modulus_at_temperature_v1` / `dma_modulus_window_mean_v1` | E′ tại T (nội suy tuyến tính) / trung bình trong cửa sổ, cảnh báo nếu E′ đổi > 10% |
| `rubber_elasticity_affine_v1` | ν = E′/(3RT), R = 8.314462618; Mc = ρ·10⁶/ν (g/mol) |
| `dma_replicate_summary_v1` | mean ± SD mẫu (n−1) |
| `tensile_table_v1` | Stress (Pa) và strain (mm/mm) từ nguồn người dùng chọn: F/(w·t) hoặc cột stress; (L−L0)/L0, Δl/L0 hoặc cột strain. Cột của máy được đọc là engineering. True: ln(1+ε) và σ(1+ε), cần 1+ε > 0 |
| `tensile_modulus_ols_window_v1` | E = độ dốc OLS của σ theo ε trong vùng strain người dùng chọn, chỉ lấy điểm đến điểm đứt; cần ≥ 3 điểm; độ dốc ≤ 0 thì không báo; cảnh báo khi R² < 0.995 |
| `tensile_break_user_point_v1` | Điểm đứt = điểm đo người dùng chọn; εb, σb là giá trị tại điểm đó |
| `tensile_strength_max_v1` | σmax = stress lớn nhất từ đầu đến điểm đứt (chưa chọn điểm đứt thì lấy toàn bộ và có cảnh báo) |
| `tensile_engineering_toughness_trapezoid_v2` | Toughness = diện tích dưới đường engineering σ–engineering ε (hình thang), không phụ thuộc chế độ hiển thị true từ điểm đầu đến điểm đứt, J/m³; cần điểm đứt |
| `tensile_representative_closest_mean_v1` | Đề xuất đường đại diện: nhỏ nhất Σ\|x − mean\|/\|mean\| trên εb, σmax, E; specimen thiếu một trong ba thì bỏ qua; bằng điểm thì lấy specimen đầu và cảnh báo |

Kết quả không hợp lệ (đỉnh ở biên, hai điểm bằng nhau, cửa sổ có quay đầu, quá ít điểm…) trả về lý do, **không có số**.
App không làm mịn và không bỏ điểm nào.

## Kiểm tra

```
python -m pytest tests/test_dma_engine.py tests/test_dma_import.py tests/test_dma_figures.py tests/test_dma_app.py tests/test_tensile.py
node validation/dma_app_browser.js       # cần Node + Playwright + Chromium; ảnh chụp ở validation/dma_browser_output/
```

## Giới hạn hiện tại

- Chỉ tensile E′ (ν = E′/3RT). Chưa có shear/G′, đa tần số, TTS, Tv.
- Chưa có preset theo hãng máy; dùng ánh xạ cột thủ công.
- Nhiệt độ trên figure luôn là °C. Hiển thị K chỉ đổi giao diện và bảng.
- Nếu máy không có Arial, matplotlib dùng font thay thế (thường Liberation Sans hoặc DejaVu Sans). Figure tab
  hiện "Font used". Trên Windows có Arial nên không bị.
- `PUB-FIGURE-01` và `PUB-PREFLIGHT-01` của Library đang experimental. Preflight chỉ để cảnh báo, không chặn xuất file.
  F4 báo độ dày nét là UNKNOWN (không có Line2D để đo).
- ν của vitrimer chỉ là ước lượng: plateau có thể chưa cân bằng do trao đổi liên kết.
- Static assets được đưa vào recipe Windows VitriFit2; bản Windows chưa được xác nhận từ môi trường Linux.
- Tensile: không có yield point (0.2 % offset…), không tự bù vùng toe, không tự tìm điểm đứt, chưa có preset theo
  chuẩn mẫu (ISO 527, ASTM D638) hay theo hãng máy. Cột stress/strain của máy được coi là engineering (nếu máy đã
  xuất true strain thì chọn tính từ length). True stress giả thiết thể tích không đổi.
  Toughness luôn dùng engineering stress–strain và tính từ điểm đầu của file; nếu file bắt đầu ở strain khác 0 thì app cảnh báo.

