# FINDINGS — Cụm worker trên laptop

## 1. Dự đoán và kết quả matrix

Matrix chạy với 8 worker và đủ 12/12 ô. Mỗi speed-up đo bằng thời gian chạy tuần tự của cùng workload chia cho thời gian của chế độ tương ứng. Commit `d3b47ff` lưu dự đoán trước khi đo, và hash của file trùng với hash trong matrix. [Dự đoán](predictions.yaml) · [Matrix gốc](../../results/s2/matrix.json)

| Workload | Chế độ | Dự đoán | Đo |
| --- | --- | ---: | ---: |
| W1 route cost | threads | 1,00× | 1,06× |
| W1 route cost | processes | 3,00× | 1,62× |
| W1 route cost | async | 1,00× | 0,97× |
| W2 checksum | threads | 5,00× | 6,85× |
| W2 checksum | processes | 3,00× | 1,75× |
| W2 checksum | async | 1,00× | 1,00× |
| W3 remote call | threads | 7,50× | 7,09× |
| W3 remote call | processes | 4,50× | 5,44× |
| W3 remote call | async | 7,80× | 7,17× |

Hai lượt `processes` trên W1 và W2 thấp hơn dự đoán, còn `threads` trên W2 và `processes` trên W3 cao hơn dự đoán. Khi giải thích các độ lệch, đối chiếu vòng lặp Python giữ GIL của W1, hàm băm khối lớn nhả GIL của W2 và thời gian chờ socket của W3. Chi phí mở pool nằm trong thời gian đo nhưng benchmark chưa tách riêng phần chi phí đó. [Workload](../../lab/s2/workloads.py) · [Harness đo](../../lab/s2/measure.py)

Mỗi lượt W1/W2 chỉ có 16 tác vụ, nên thời gian mở pool bằng `spawn` trên Windows có thể chiếm tỷ lệ đáng kể trong tổng thời gian. Đây là một cách giải thích mức đo 1,62× và 1,75× thấp hơn dự đoán 3,00×. W2 threads đạt 6,85× vì SHA-256 nhả GIL khi băm khối lớn, cho phép các thread chạy song song và tránh chi phí khởi động process.

## 2. Đường scaling W1 và Amdahl

Lấy thời gian của **1 process** trong lượt scaling làm mốc. [Kết quả scaling](../../results/s2/scale_w1_processes.json)

| Số process | Thời gian (s) | Speed-up so với 1 process |
| ---: | ---: | ---: |
| 1 | 2,219 | 1,00× |
| 2 | 1,236 | 1,80× |
| 4 | 0,931 | 2,38× |
| 8 | 0,896 | 2,48× |

Fit bình phương tối thiểu cho `T(n)/T(1) = s + (1 − s)/n` ở `n = 2, 4, 8` cho **s ≈ 0,253**, tức khoảng **25,3% thời gian hiệu dụng** trong mô hình. Tăng từ 4 lên 8 process chỉ nâng speed-up từ 2,38× lên 2,48×. Phần hiệu dụng này có thể gồm công việc tuần tự và chi phí điều phối, vì phép đo tính cả thời gian chạy executor. [Kết quả scaling](../../results/s2/scale_w1_processes.json) · [Harness đo](../../lab/s2/measure.py)

Từ 4 lên 8 process, speed-up chỉ tăng từ 2,38× lên 2,48× và hiệu suất `S(n)/n` giảm từ khoảng 60% xuống 31%. Với `s ≈ 0,253` và khối lượng W1 đã đo, mình chọn 4 process trên laptop vì tăng thêm 4 process chỉ tiết kiệm khoảng 35 ms mỗi lượt.

## 3. Đối chiếu policy CPU và queue

Hai mô phỏng dùng cùng seed **1150**, cold start **0,320 s**, SLO chờ **2 s** và đều phục vụ **1.513 tác vụ**. [CPU simulation](../../results/s2/autoscale_cpu_sim.json) · [Queue simulation](../../results/s2/autoscale_queue_sim.json)

| Chỉ số | `policy_cpu` | `policy_queue` |
| --- | ---: | ---: |
| p95 chờ hàng đợi (s) | 109 | 1 |
| Tỷ lệ vượt SLO | 92,99% | 0,00% |
| Worker-giây | 192 | 390 |
| Tổng số giây chờ vượt SLO | 77.926 | 0 |
| Chi phí theo mô phỏng | 15.777,2 | 390,0 |
| Lần thay đổi số worker | 0 | 7 |

Policy queue dùng thêm **198 worker-giây** và giảm p95 chờ **108 giây** trên trace này. Chi phí mô phỏng là `worker_seconds + 0,2 × late_task_seconds`, vì vậy mức phạt chờ của policy CPU lớn hơn phần worker-giây tăng ở policy queue. [Công thức mô phỏng](../../lab/s2/sim.py) · [Policy](../../lab/s2/policy.py)

Tác vụ chờ I/O ít dùng CPU. Trên trace này CPU tối đa 15%, dưới mục tiêu 60%, nên `policy_cpu` giữ 1 worker dù hàng đợi tăng. `policy_queue` tính `cur = ready + starting` để tránh xin trùng worker, và với cold start từ 5 giây, nó giữ nguyên số worker đã đặt nếu công suất dư dự kiến xả hàng đợi trong dưới `0,6 × cold_s`. Với cold start 10–40 giây, cần bắt đầu tăng worker sớm hơn khi lưu lượng có thể dự báo vì worker khởi động chưa phục vụ được và mỗi giây chờ vượt SLO làm tăng chi phí.
