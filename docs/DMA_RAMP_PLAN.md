# Plan — DMA temperature ramp: phân tích + figure chuẩn paper

Trạng thái: **P1–P3 ĐÃ CODE** (2026-12-19), thêm tab Tensile (2026-12-20, mục 9); chờ owner kiểm tra. Cách dùng và giới hạn: `docs/DMA_RAMP.md`.
Theo yêu cầu owner, code nằm trong repo này (`vitrifit_dma/`), **không** trong Library (Library chỉ lưu tool).
Tool Library được vendor nguyên văn vào `vitrifit_dma/vendor/` (commit nguồn ghi trong `vendor/README.md`).
Mục tiêu: phân tích DMA temperature ramp (E′, E″, tan δ theo T) và xuất figure đạt yêu cầu tạp chí.
Chạy được như **app riêng** (`python -m vitrifit_dma`); engine là package độc lập để VitriFit (dòng `vitrifit2`,
Codex, WP5) gọi vào sau mà không phải viết lại. Không sửa `vitrifit2/`.

Nền tảng dùng lại:
- **UX:** bản mẫu `VitriFit_Analysis_Workspace_Refined.html` (owner đã duyệt bố cục, review 2026-12-19).
- **Library:** các tool/component liệt kê ở mục 2, copy nguyên văn (không sửa). Chỉ dữ liệu tổng hợp;
  không thêm dependency mới; owner merge.

---

## 1. Phạm vi

**Trong phạm vi (P1–P4):**
- Một lần quét nhiệt, một tần số (thường 1 Hz), kiểu tensile/film/3-point bending cho ra E′, E″ và tan δ.
- Nhiều mẫu hoặc replicate trong cùng một project. So sánh song song, **không tự lấy trung bình**.
- Figure cho paper: kích thước chính xác theo mm, xuất vector/raster, preflight theo tạp chí.

**Ngoài phạm vi (để sau, cần owner mở):** quét nhiều tần số (Tα(f) → Ea), quét tần số/TTS mastercurve,
Tv của vitrimer từ DMA, DSC/TGA, hiệu chỉnh thermal lag.

## 2. Dùng lại gì từ Library

| Cần | Dùng | Ghi chú |
|---|---|---|
| Đọc CSV/XLSX, ánh xạ cột, row ID, hash nguồn | `WB-IMPORT-01` `kpa_table_import.py` (`csv_snapshot`, `xlsx_snapshot`) | Người dùng khai báo đơn vị; module DMA đổi Pa/kPa/MPa/GPa → Pa |
| Đường thẳng cho E′ onset, tốc độ gia nhiệt | `ANA-OLS-01` `kpa_ols.py` | Fit log10(E′) theo T; tính dT/dt nếu có cột thời gian |
| Chiều cao, FWHM, diện tích đỉnh tan δ | `ANA-PEAK-AREA-01` `kpa_peak_area.py` (`measure_window`) | Baseline 0 hoặc baseline neo theo điểm |
| Workspace: graph, chọn vùng → review → run, result graph | `ANA-WORKSPACE-01` `components/workbook/analysis_workspace.py` + HTTP | Đã có luồng propose/confirm, chống kết quả cũ (stale) |
| Lưu và mở lại project | `components/workbook/project_store.py` | |
| Graph DMA hai trục Y, pick, zoom, chọn vùng | `examples/workspace_app.py` + GI-GEOMETRY-01 + GI-PICK-01 | App mẫu đã có graph DMA dual-Y tổng hợp |
| Figure đúng kích thước mm, style xuất bản | `PUB-FIGURE-01` `kpa_pub_figure.py` (`create_mosaic`, `save_exact`) | Experimental, cần kiểm tra đầu ra |
| Kiểm tra theo tạp chí | `PUB-PREFLIGHT-01` `kpa_journal_preflight.py` | Hiện mới có profile ACS (Macromolecules, AMI, Macro Lett.) |
| Đóng gói figure tái lập được | `components/publication/figure_bundle.py` (`seal`, `verify`) | Hash dữ liệu + spec + phiên bản |
| Mang định dạng hình sang graph khác | Template registry / FORMAT-TRANSFER | Tương đương `.vstyle` |

**Mới phải viết:** engine DMA ramp, các template figure DMA, UI của app theo bản mẫu.

## 3. Engine `DMA-RAMP-01` (Python thuần, numpy/scipy)

File: `components/dma/dma_ramp.py` → sinh ra `toolbox/kpa_dma_ramp.py`.

Mọi kết quả trả về theo cùng một dạng:
`{definition_id, valid, reason, value, unit, source_rows, window, inputs, warnings}`.
Kết quả không hợp lệ thì trả `valid=false` kèm lý do và **không có số**. Không có chỗ nào âm thầm sửa dữ liệu
(không làm trơn, không bỏ dòng).

| # | Đại lượng | Definition id | Cách tính |
|---|---|---|---|
| 1 | Chuẩn hóa dữ liệu | `dma_ramp_table_v1` | T (°C, nhận K nếu người dùng khai báo), E′/E″ → Pa, tan δ đo được hoặc E″/E′. Cảnh báo khi tan δ đo được lệch so với E″/E′ |
| 2 | Tách đoạn heating/cooling | `turning_point_hysteresis_v1` | Chỉ đề xuất từ cột T, ngưỡng khai báo rõ; người dùng xác nhận. Cùng định nghĩa với TH-01 |
| 3a | Đề xuất các đỉnh tan δ | `dma_tan_delta_peak_candidates_v1` | Liệt kê **mọi** cực đại cục bộ quan sát được, kèm độ nổi (prominence) và dòng nguồn. Chỉ là đề xuất, không tự chọn |
| 3 | Tα = đỉnh tan δ | `dma_tan_delta_peak_v1` | **Người dùng chọn** từng đỉnh, mỗi đỉnh một cửa sổ (Tα1, Tα2, …). Trong mỗi cửa sổ: giá trị lớn nhất quan sát được, duy nhất, không nằm ở mép. Cùng định nghĩa với VitriFit TH-01 để kết quả hai bên khớp nhau. Không có Tα nội suy |
| 4 | Đỉnh E″ | `dma_loss_modulus_peak_v1` | Cùng quy tắc với #3 |
| 5 | Onset của E′ | `storage_modulus_tangent_intersection_v1` | Hai đường OLS của log10(E′) theo T (vùng glassy và vùng chuyển pha) cắt nhau. Cùng điều kiện hợp lệ với TH-01 |
| 6 | Chiều cao, FWHM của đỉnh tan δ | `dma_tan_delta_peak_shape_v1` | Dùng `measure_window`; người dùng chọn baseline |
| 7 | E′ glassy, E′ cao su | `dma_modulus_at_temperature_v1` | **Người dùng tự chọn** T (nội suy tuyến tính) hoặc cửa sổ (trung bình, có báo SD và độ dốc). Không có giá trị mặc định kiểu Tα + x °C. Cảnh báo khi "plateau" không phẳng (quan trọng với vitrimer) |
| 8 | Mật độ liên kết ngang ν, Mc | `rubber_elasticity_affine_v1` | Kiểu đo **tensile**: ν = E′/(3RT) với T tính bằng K (shear/G′ không làm trong P1–P4); Mc = ρ/ν khi người dùng nhập ρ. Ghi rõ giả định: mạng affine, không nén được, plateau ở trạng thái cân bằng. Đây là **ước tính** |
| 9 | Điều kiện đo | `dma_conditions_v1` | Tần số, biên độ biến dạng, kiểu đo (người dùng nhập); tốc độ gia nhiệt tính được nếu có cột thời gian |

| 10 | Trung bình replicate | `dma_replicate_summary_v1` | **Chỉ khi người dùng bật** và tự chọn các mẫu cần gộp: mean, SD, n cho từng đại lượng. Bảng riêng từng mẫu vẫn giữ nguyên |

**Test:** dữ liệu tổng hợp có đáp án biết trước (E′ dạng sigmoid, đỉnh tan δ Gaussian/Lorentz) cộng các
trường hợp biên: nhiễu, hai đỉnh tan δ, đỉnh nằm ở mép cửa sổ, đoạn làm nguội, dữ liệu theo Kelvin,
GPa/kPa, dấu phẩy thập phân, thiếu cột tan δ, dòng bị cắt. Ví dụ trong `TOOLS.json` assert giá trị đã biết.
Vì đây là phương pháp khoa học nên cần **review độc lập**, ghi nhãn trong trường `validation`.

## 4. Figure chuẩn paper — `DMA-FIGURE-01`

Hình hiển thị trên màn hình và file xuất dùng **cùng một renderer Matplotlib**, nên thấy gì xuất nấy.

**Template:**
- **F1:** một mẫu. E′ (log, trục trái) và tan δ (trục phải). Có thể đánh dấu Tα và onset.
- **F2:** so sánh nhiều mẫu. Hai panel xếp chồng, chung trục T: E′ (log) ở trên, tan δ ở dưới. Nhãn (a)/(b).
- **F3:** E′, E″ (log, trục trái) và tan δ (trục phải).
- **F4:** tóm tắt Tα và ν theo mẫu. Hiển thị từng replicate dạng điểm; thêm mean ± SD chỉ khi người dùng bật tính trung bình.

Có thể đánh dấu nhiều Tα (Tα1, Tα2, …) trên F1–F3.

**Thông số xuất:**
- Rộng 85 mm (1 cột), 120 mm (1.5 cột), 178 mm (2 cột); chiều cao tùy chỉnh. Dùng `save_exact`.
- Font sans 7–8 pt, nét 0.75–1 pt, tick hướng vào trong, palette an toàn cho người mù màu.
- Nhãn đúng ký hiệu: `E′ (MPa)`, `tan δ`, `Temperature (°C)`.
- Định dạng: SVG/PDF dạng vector (font TrueType nhúng, `fonttype 42`), TIFF 600 dpi (LZW), PNG 300/600 dpi.
- Chạy preflight theo profile ACS có sẵn (owner: chỉ cần ACS). Preflight chỉ **cảnh báo**, không chặn xuất file.
- **Advanced settings** trong Figure: người dùng đổi được kích thước (mm), font và cỡ chữ, độ dày nét, kích thước marker,
  màu từng đường, giới hạn trục và tick (đều/log, hướng, độ dài), nhãn trục, legend (vị trí, khung, cột), nhãn panel,
  DPI và định dạng xuất. Thay đổi lưu trong project và lưu được thành format dùng lại.
- Seal bằng `figure_bundle` (hash dữ liệu + spec + phiên bản) và xuất kèm CSV đúng dữ liệu đã vẽ.
- Lưu và áp lại định dạng hình (giống `.vstyle`) qua template registry.

## 5. App DMA theo UX bản mẫu

Kiến trúc giống `examples/workspace_app.py`: một server Python nhỏ chạy local (loopback) cộng giao diện HTML/JS.
Không cần internet; dữ liệu nằm trên máy người dùng.

| Vùng (theo bản mẫu) | Nội dung cho DMA |
|---|---|
| Topbar | Tên project, nhãn "synthetic/measured", Source details |
| Explorer bên trái | Danh sách mẫu/file, các đoạn heating/cooling, ô bật/tắt hiển thị, mục "Included" tách riêng khỏi hiển thị |
| Các tab | **Workbook** (giá trị gốc và đơn vị gốc), **DMA ramp** (phân tích), **Figure** (soạn và xuất hình cho paper) |
| ANALYSIS toolbar | Method: Tα (tan δ peak) / E″ peak / E′ onset / Plateau & ν; Window; Samples n/n; **Review analysis** |
| GRAPH toolbar | Đơn vị hiển thị T (°C/K), Inspect / Zoom / Select interval, Reset view, Log E′, bật/tắt E″, chọn đoạn heating/cooling |
| Results | Parameters (mỗi mẫu một cột) / Diagnostics (cửa sổ, dòng nguồn, cảnh báo); Expand; xuất CSV/JSON |
| Drawer cài đặt | Cửa sổ glassy/chuyển pha, T của plateau, mật độ ρ, tần số, biến dạng, kiểu đo, baseline |

Giữ nguyên các nguyên tắc của bản mẫu: vùng chọn phải xác nhận rồi mới chạy; đổi cấu hình thì kết quả cũ bị đánh
dấu "No result computed"; đổi đơn vị chỉ đổi hiển thị.

Sửa luôn các điểm từ review ngày 2026-12-19:
- Số hiển thị làm tròn hợp lý.
- Số nhập lại bắt về điểm đo gần nhất trong độ chính xác đang hiển thị.
- Layout 685×499 vẫn phải thấy rõ biểu đồ.
- Đơn vị hiển thị được lưu trong project.

## 6. Các bước

Thực tế: PR1–PR3 gộp thành các commit trên branch `claude/awesome-hypatia-ultkzm` của repo này
(engine → figures → app). PR4 (gói Windows) **chưa làm**: không build/test được Windows trong môi trường này.

| PR | Nội dung | Phụ thuộc | Nghiệm thu |
|---|---|---|---|
| **PR1** | Fixture tổng hợp + `DMA-RAMP-01` (mục 3) + TOOLS.json + toolbox | Owner duyệt mục 8 | Test đáp án đã biết đạt; file toolbox chạy độc lập; CI xanh |
| **PR2** | `DMA-FIGURE-01`: template F1–F4, xuất file, preflight, seal | PR1 | Kiểm tra kích thước PNG/SVG/PDF chính xác; font nhúng; preflight ACS đạt; so sánh pixel với hình tham chiếu |
| **PR3** | App DMA: server + UI theo bản mẫu, nối với PR1/PR2 | PR1, PR2 | Test Playwright trên Chromium thật ở 1366×768, 1920×1080, 685×499: import → tách đoạn → Tα/onset/ν → Figure → xuất file; lưu và mở lại project |
| **PR4** | Gói app riêng cho Windows (portable, không cần cài Python) + ghi chú adapter cho VitriFit WP5 | PR3 | Chạy được offline trên Windows sạch. Ghi chú giao cho Codex: input/output JSON, definition id trùng TH-01 |

Ước lượng: PR1 và PR2 mỗi cái khoảng 1 phiên làm việc; PR3 khoảng 2–3 phiên; PR4 tùy CI cho Windows.

## 7. Rủi ro

- **Trùng với VitriFit TH-01 (Codex):** dùng lại đúng definition id và quy tắc hợp lệ của TH-01; không sửa
  `vitrifit2/`. Đã đối chiếu một lần (script tạm, ngoài repo) với `vitrifit2/thermal_analysis.py` trên branch Codex: 124 phép so sánh (đoạn, Tα, đỉnh E″, onset), 0 khác biệt. Chưa có test đối chiếu cố định vì file TH-01 chưa vào `main`.
- **Định dạng file của từng hãng máy:** P1 chỉ đọc CSV/XLSX export với ánh xạ cột thủ công. Preset theo từng
  hãng (TA TRIOS, Netzsch…) làm sau, khi có file mẫu đã ẩn danh.
- **PUB-FIGURE-01 và PUB-PREFLIGHT-01 đang experimental:** PR2 phải tự kiểm tra đầu ra thật.
- **ν của vitrimer:** plateau có thể không cân bằng do trao đổi liên kết. Engine phải cảnh báo theo độ dốc
  của plateau, không đưa ra số mà không kèm điều kiện.

## 8. Quyết định của owner

Owner đã chốt ngày 2026-12-19:

1. **T của plateau cao su:** người dùng tự chọn, không có mặc định.
2. **Tα:** lấy đỉnh tan δ quan sát được; có thể có nhiều đỉnh, người dùng chọn đỉnh nào (Tα1, Tα2, …).
3. **Replicate:** có bảng mean ± SD, nhưng chỉ khi người dùng chọn tính trung bình.
4. **Tạp chí:** chỉ ACS. Figure có Advanced settings để người dùng tự đổi định dạng.
5. **Kiểu đo:** tensile, E′ → ν = E′/(3RT).
6. **File mẫu:** để sau. P1 dùng ánh xạ cột thủ công cho CSV/XLSX.

## 9. Bổ sung: tab Tensile (2026-12-20)

Owner yêu cầu thêm tab Tensile để phân tích thử kéo đứt stress–strain. Owner đã chốt:

1. **Mô đun Young:** người dùng chọn vùng strain, fit OLS; không có vùng mặc định.
2. **Điểm đứt:** người dùng bấm chọn điểm đo; không tự động dò.
3. **File vào:** nhận cả stress + strain và force + displacement (kèm kích thước mẫu).

Đã làm: engine `vitrifit_dma/tensile.py`, import, workspace (lưu chung file `.vdma`), figure T1/T2, UI, test
(`tests/test_tensile.py`) và phần tensile trong `validation/dma_app_browser.js`.


## 10. Bổ sung: vật liệu, đường đại diện, so sánh (2026-12-20)

Owner mô tả quy trình: mỗi vật liệu 3–5 specimen, đo width/thickness từng mẫu; file có force, length, displacement,
stress, strain; tính trung bình εb, σmax, E và chọn một đường đại diện; so sánh vật liệu bằng overlay đường đại diện
và biểu đồ cột. Owner chốt:

1. Đường đại diện: app đề xuất, người dùng sửa được.
2. "Strain max" = strain tại điểm đứt εb.
3. Cột length là chiều dài hiện tại L; L0 nhập tay cho từng specimen.
4. Strain và stress chọn riêng engineering hay true.

Đã làm: nguồn stress/strain theo specimen, engineering/true cho cả project, vật liệu khi import, hộp Materials với
bảng điểm đề xuất, figure T3 (overlay đường đại diện) và T4 (cột mean ± SD).

Tool Library dùng thêm (copy nguyên, không sửa, từ commit `35f4fb2`): `SCIPLOT-01` (`kpa_sciplot.plot_bar`) cho T4,
`GI-PICK-01` (`kpa_curve_picking.mjs`, `nearestCurve`) cho bấm chọn điểm đứt. Tensile còn dùng `WB-IMPORT-01`,
`ANA-OLS-01`, `PUB-FIGURE-01`, `PUB-PREFLIGHT-01`, `GI-GEOMETRY-01`. Phần tính break, σmax, toughness và đề xuất
đường đại diện viết riêng trong `vitrifit_dma/tensile.py` vì Library chưa có.
