# OPTIMISE — Các lượt đo S1

Các lượt đo được sắp theo thời điểm chạy. Throughput tính bằng ảnh/s, p95 inference tính bằng ms mỗi batch, loss là `loss_tail_mean` cuối epoch và agreement là tỷ lệ dự đoán khớp với tham chiếu FP32.

## Baseline và profile

Baseline chạy trên Tesla T4 với 2 vCPU, `BATCH_SIZE=16`, `INFER_BATCH=16` và `NUM_WORKERS=0`. Profile train ghi median `data_wait_ms = 8,60 ms` chờ batch và `compute_ms = 21,98 ms` cho phần chuyển dữ liệu và tính toán. Benchmark đạt 651 ảnh/s train, 1.823 ảnh/s inference, p95 4,01 ms/batch, loss 1,8811 và agreement 1,0000. [Môi trường đo](../../results/env.json) · [Benchmark baseline](../../results/s1/bench_baseline.json) · [Profile baseline](../../results/s1/profile_baseline_summary.json)

**Giả thuyết trước lượt thử đầu tiên.** Thời gian chờ batch chiếm khoảng 28% tổng hai mốc median của một step. Với `NUM_WORKERS=0`, mình nghi khâu đọc và resize tuần tự trên CPU làm GPU phải đợi batch, nên thử tăng số worker để xem throughput có cải thiện không.

## workers8

`NUM_WORKERS` tăng từ 0 lên 8 so với `baseline`. Batch train và inference cùng giữ ở 16. Train **651 → 780 ảnh/s**, inference **1.823 → 1.453 ảnh/s**, p95 **4,01 → 9,12 ms**, loss **1,8811 → 1,8707**, agreement **1,0000 → 1,0000**. [Benchmark workers8](../../results/s1/bench_workers8.json)

Giả thuyết của mình là khi train, prefetch có thể chồng phần chuẩn bị batch với bước tính toán dài hơn, phù hợp với mức tăng từ 651 lên 780 ảnh/s. Inference chỉ chạy 125 batch nhỏ, mỗi batch 16 ảnh, nên chi phí khởi động, trao đổi dữ liệu và tranh chấp 2 vCPU có thể lớn hơn phần thời gian tiết kiệm được, phù hợp với mức giảm từ 1.823 xuống 1.453 ảnh/s.

## workers2

`NUM_WORKERS` giảm từ 8 xuống 2 so với `workers8`. Batch train và inference cùng giữ ở 16. Train **780 → 778 ảnh/s**, inference **1.453 → 1.678 ảnh/s**, p95 **9,12 → 8,59 ms**, loss **1,8707 → 1,9221**, agreement **1,0000 → 1,0000**. [Benchmark workers2](../../results/s1/bench_workers2.json)

Khi giảm từ 8 xuống 2 worker, inference phục hồi lên 1.678 ảnh/s và cold start giảm từ 0,64 xuống 0,41 giây, phù hợp với giả thuyết ít tranh chấp CPU hơn. Ở batch 16, chi phí trao đổi dữ liệu giữa các tiến trình vẫn có thể đủ lớn để throughput thấp hơn lượt 0 worker.

## batch

So với `workers2`, batch train tăng **16 → 64**, batch inference tăng **16 → 256**, số worker giữ ở 2. Train **778 → 1.563 ảnh/s**, inference **1.678 → 2.532 ảnh/s**, p95 **8,59 → 25,12 ms**, loss **1,9221 → 1,6675**, agreement **1,0000 → 1,0000**. [Benchmark batch](../../results/s1/bench_batch.json)

Batch lớn hơn có thể tận dụng GPU tốt hơn và giảm số vòng xử lý batch, qua đó tăng throughput. Batch inference đầy có số ảnh gấp 16 lần nên thời gian mỗi batch tăng từ 8,59 lên 25,12 ms theo cột p95 (với chỉ 8 batch, benchmark dùng thời gian cao nhất). Ở train, batch 16 → 64 giảm số bước cập nhật từ 625 xuống 157 mỗi epoch và loss cuối epoch là 1,6675 so với 1,8811 ở baseline.

## gpu_preproc

So với `batch`, hai kích thước batch giữ ở 64 và 256, số worker giữ ở 2. Train **1.563 → 1.954 ảnh/s**, inference **2.532 → 8.791 ảnh/s**, p95 **25,12 → 26,87 ms**, loss **1,6675 → 1,6043**, agreement **1,0000 → 0,9965**. [Benchmark gpu_preproc](../../results/s1/bench_gpu_preproc.json)

Mình đổi `ParcelImages` sang trả về ảnh `uint8` kích thước `3×32×32`, bật `pin_memory=True` trong loader và dùng `non_blocking=True` khi chuyển dữ liệu sang GPU ở vòng train. GPU thực hiện chia cho 255 bằng `div_(255.0)`, resize lên `64×64` bằng `F.interpolate` và chuẩn hóa, còn việc đọc loss bằng `.item()` được dời ra sau vòng lặp train. Bỏ bước resize bằng PIL và giảm 16 lần số byte của tensor ảnh truyền sang GPU so với ảnh FP32 `3×64×64` có thể giải thích mức tăng inference từ 2.532 lên 8.791 ảnh/s, trong khi p95 tăng nhẹ lên 26,87 ms và phần tính toán vẫn dùng FP32.

## amp

So với `gpu_preproc`, hai kích thước batch giữ ở 64 và 256, số worker giữ ở 2. Train **1.954 → 2.744 ảnh/s**, inference **8.791 → 19.749 ảnh/s**, p95 **26,87 → 12,10 ms**, loss **1,6043 → 1,7056**, agreement **0,9965 → 0,9970**. [Benchmark amp](../../results/s1/bench_amp.json)

Ở train, mình dùng `torch.amp.autocast("cuda", dtype=torch.float16)` cùng `GradScaler`, còn inference dùng `model.half()` và input FP16. FP16 cho phép các phép tích chập phù hợp dùng Tensor Cores trên T4, có thể góp phần đưa p95 từ 26,87 xuống 12,10 ms và tăng inference lên 19.749 ảnh/s. Loss 1,7056 cao hơn lượt `gpu_preproc` (1,6043) và thấp hơn baseline (1,8811).

## channels_last

So với `amp`, hai kích thước batch giữ ở 64 và 256, số worker giữ ở 2. Bản pipeline khớp với lượt đo cuối đặt memory format `channels_last` cho model và tensor đầu ra của bước tiền xử lý. Train **2.744 → 2.816 ảnh/s**, inference **19.749 → 24.991 ảnh/s**, p95 **12,10 → 7,69 ms**, loss **1,7056 → 1,6504**, agreement **0,9970 → 0,9985**. [Pipeline](../../lab/s1/pipeline.py) · [Benchmark channels_last](../../results/s1/bench_channels_last.json)

Mình đặt `memory_format=torch.channels_last` cho model trong `build_model()` và `prepare_for_inference()`, đồng thời dùng cùng định dạng cho tensor đầu ra của `_preproc()`. Cách sắp dữ liệu theo NHWC có thể giảm chi phí chuyển layout khi chạy tích chập FP16 trên Tensor Cores, phù hợp với mức giảm p95 từ 12,10 xuống 7,69 ms và throughput 24.991 ảnh/s. [Hướng dẫn tích chập của NVIDIA](https://docs.nvidia.com/deeplearning/performance/dl-performance-convolutional/)

## Lượt thử không hiệu quả theo mục tiêu inference

So với baseline, `workers8` đạt **1.453 ảnh/s (0,80×)**. p95 tăng **4,01 → 9,12 ms/batch** và cold start tăng **0,20 → 0,64 s**. `workers2` đạt **1.678 ảnh/s (0,92×)**, p95 **8,59 ms/batch** và cold start **0,41 s**. Cả ba lượt đều dùng `INFER_BATCH=16` trên môi trường có 2 vCPU. [Benchmark baseline](../../results/s1/bench_baseline.json) · [Benchmark workers8](../../results/s1/bench_workers8.json) · [Benchmark workers2](../../results/s1/bench_workers2.json)

Cảnh báo DataLoader về số worker vượt quá 2 vCPU và cold start tăng từ 0,20 lên 0,64 giây phù hợp với giả thuyết có thêm chi phí khởi động và điều phối. Khi đối chiếu `workers8` → `workers2` → `baseline`, throughput tăng trở lại và p95 giảm dần về 4,01 ms. Benchmark ghi thời gian tổng và thời gian tính của từng batch, nên mức đóng góp riêng của khởi động worker và IPC vẫn chưa được đo.

## Lượt chọn để export

`channels_last` có throughput train và inference cao nhất trong các lượt đo. So với baseline, lượt này đạt **2.816 ảnh/s train (4,33×)** và **24.991 ảnh/s inference (13,70×)**. Với batch inference 256, p95 là **7,69 ms/batch**, cold start **0,32 s**, agreement **0,9985 (99,85%)** và loss cuối epoch **1,6504**. So sánh p95 với baseline cần ghi rõ batch inference của baseline là 16. [Benchmark channels_last](../../results/s1/bench_channels_last.json) · [Kết quả export S1](../../results/s1.json)
