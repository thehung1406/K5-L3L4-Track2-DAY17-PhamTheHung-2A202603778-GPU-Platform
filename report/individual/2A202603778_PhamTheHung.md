# Báo cáo cá nhân · Lab 17

## 1. Thông tin học viên

- Họ và tên: Phạm Thế Hùng.
- MSSV: `2A202603778`.
- Lớp: Track 2
- Email: [26ai.hungpt5@vinuni.edu.vn](mailto:26ai.hungpt5@vinuni.edu.vn).
- Repo bài nộp: [Repo Lab 17](https://github.com/thehung1406/K5-L3L4-Track2-DAY17-PhamTheHung-2A202603778-GPU-Platform).
- Ngày học Day17: 01/12/2026.
- Môi trường S1: Linux, Tesla T4 với 15.360 MiB VRAM, 2 vCPU. Nguồn S1 là kết quả đo GPU đã lưu trong repo. [Log S1](../../results/env.json) · [Bản export S1](../../results/s1.json)
- Môi trường S2: Windows 10, Python 3.11.9 và 12 CPU logic theo log; matrix dùng 8 worker. [Log laptop](../../results/local.json) · [Matrix](../../results/s2/matrix.json)

## 2. Tóm tắt cách làm

Bằng chứng hiện có đi từ profile baseline và benchmark inference trên Tesla T4 (CP1–CP2), qua matrix, scaling W1, shard và mô phỏng autoscale trên laptop (CP3–CP4). CP5 dùng hai bộ kết quả để thiết kế mở rộng dịch vụ phân loại ảnh kiện hàng của LogiX-VN. [Các checkpoint](../../CHECKPOINTS.md) · [Kết quả S1](../../results/s1.json) · [Kết quả S2](../../results/s2.json)

Ở S1, tăng số worker DataLoader làm inference chậm hơn baseline, còn `channels_last` đạt throughput cao nhất. Ở S2, hiệu suất W1 giảm rõ từ 4 lên 8 process và policy queue phản ứng với hàng đợi trong khi CPU vẫn thấp. S3 dùng throughput và cold start S1 làm mốc cho tầng GPU, đồng thời dùng kết quả S2 để chọn tín hiệu hàng đợi cho inference. Tải online, thời gian khởi động pod và giá GPU là giả định thiết kế.

## 3. Kết quả và bằng chứng

### S1 — GPU

- Commit `47894d9`. Các lượt gồm `baseline`, `workers8`, `workers2`, `batch`, `gpu_preproc`, `amp` và `channels_last`. Link từng lượt nằm trong [OPTIMISE.md](../../submission/s1/OPTIMISE.md).
- Lượt export `channels_last` đạt 24.991 ảnh/s inference, p95 7,69 ms/batch ở batch 256 và cold start 0,320 giây. [STACK.md](../../submission/s1/STACK.md) · [Benchmark baseline](../../results/s1/bench_baseline.json) · [Profile baseline](../../results/s1/profile_baseline_summary.json) · [Bản export](../../results/s1.json)

### S2 — Cụm worker

- Commit `d3b47ff` lưu dự đoán trước khi đo. Commit `f6813b1` chứa phần sửa spawn, executors, shard, queue policy và kết quả. [Dự đoán](../../submission/s2/predictions.yaml) · [Spawn demo](../../lab/s2/demo_spawn.py) · [Executors](../../lab/s2/executors.py) · [FINDINGS.md](../../submission/s2/FINDINGS.md)
- Matrix đủ 12/12 ô, scaling W1 có 1/2/4/8 process, shard xử lý đúng một lần cả 6.000 kiện với imbalance 1,031×. [Matrix](../../results/s2/matrix.json) · [Scaling](../../results/s2/scale_w1_processes.json) · [Shard](../../results/s2/shard.json)
- Hai policy dùng cùng seed, và p95 chờ giảm từ 109 giây với CPU xuống 1 giây với queue. [Mô phỏng CPU](../../results/s2/autoscale_cpu_sim.json) · [Mô phỏng queue](../../results/s2/autoscale_queue_sim.json) · [Bản export](../../results/s2.json)

### S3 — Thiết kế scale

LogiX-VN mở rộng phân loại ảnh từ 1 lên 100 trạm. Kịch bản peak giả định 800 request/s và SLO p95 200 ms, với 3 replica gateway và 3 replica inference ở peak. Giữ ít nhất 2 replica mỗi tầng. DESIGN trình bày đủ tám mục và sơ đồ. Manifest inference yêu cầu 1 GPU mỗi replica và dùng image giữ chỗ cho lúc triển khai. [design.yaml](../../submission/s3/design.yaml) · [DESIGN.md](../../submission/s3/DESIGN.md) · [Deployment](../../submission/s3/manifests/deployment.yaml) · [Service](../../submission/s3/manifests/service.yaml)

## 4. Quyết định kỹ thuật

- S1 xuất `channels_last`, lượt có throughput train và inference cao nhất trong các lượt đã đo. [So sánh các lượt](../../submission/s1/OPTIMISE.md) · [Bản export](../../results/s1.json)
- S2 đo policy queue cùng trace và cold start với policy CPU. Bảng so sánh chờ và chi phí nằm trong [FINDINGS.md](../../submission/s2/FINDINGS.md).
- Với tải W1 trong benchmark laptop, chọn 4 process vì tăng lên 8 chỉ nâng speed-up từ 2,38× lên 2,48× và làm hiệu suất mỗi process giảm từ khoảng 60% xuống 31%. Phép so sánh dùng thời gian của 1 process làm mốc với cùng workload. [Đường scaling](../../results/s2/scale_w1_processes.json)

## 5. Khó khăn và cách xử lý

- S1 có hai lượt tăng worker làm throughput inference giảm so với 0 worker. Số đo p95 và cold start để đối chiếu nằm trong [OPTIMISE.md](../../submission/s1/OPTIMISE.md).
- Trên Windows, worker `spawn` import lại module, nên mở pool ở cấp module có thể khởi động pool lặp lại. Commit `f6813b1` chuyển phần khởi động vào `if __name__ == "__main__"` và thay lambda trong process pool bằng hàm cấp module để pickle được. Sau khi sửa, kiểm tra spawn đạt 3/3 điểm script và matrix chạy đủ 12/12 ô. [Spawn demo](../../lab/s2/demo_spawn.py) · [Matrix sau khi sửa](../../results/s2/matrix.json)

## 6. Tự đánh giá và sử dụng AI

- Kết quả tự kiểm công khai là **67/67 điểm script**, gồm 25/25 ở S1, 30/30 ở S2 và 12/12 ở S3. Lệnh `python run.py s3 check` đạt **19/19 mục nhất quán**. Điểm TA và vấn đáp được chấm riêng theo [rubric](../../RUBRIC.md).


## 7. Tài liệu tham khảo

- [Hướng dẫn Lab 17](../../README.md) và [hướng dẫn S2](../../docs/s2-cluster.md) — quy trình đo, cách ghi dự đoán, mô phỏng policy và yêu cầu nộp.
- [Tài liệu tương thích CUDA của NVIDIA](https://docs.nvidia.com/deploy/cuda-compatibility/latest/minor-version-compatibility.html) và [hướng dẫn tối ưu convolution](https://docs.nvidia.com/deeplearning/performance/dl-performance-convolutional/) — tương thích driver và định dạng bộ nhớ khi tích chập.
- [Kubernetes readiness probes](https://kubernetes.io/docs/concepts/workloads/pods/probes/) và [GPU scheduling](https://kubernetes.io/docs/tasks/manage-gpus/scheduling-gpus/) — cơ sở cho probe và yêu cầu GPU trong manifest mẫu.
- [Kubernetes ResourceQuota](https://kubernetes.io/docs/concepts/policy/resource-quotas/) — tham chiếu cho giới hạn GPU dự kiến của namespace phục vụ online.
