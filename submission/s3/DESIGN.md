# LogiX-VN — Phân loại ảnh kiện hàng

## 1. Ứng dụng và tải

Nhân viên kho dùng nhãn gợi ý từ ảnh camera để điều phối kiện hàng. Camera gửi một ảnh kèm `scan_id`; gateway xác thực, giải mã và chuẩn hóa định dạng đầu vào, sau đó gửi sang tầng inference. Trường hợp ảnh lỗi hoặc độ tin cậy thấp được chuyển sang kiểm tra thủ công.

Kịch bản thiết kế mở rộng từ một trạm lên 100 trạm. Giả định mỗi trạm đạt 8 lượt quét/giây ở giờ cao điểm, tương ứng **800 request/s trong 4 giờ**, còn 20 giờ đạt **80 request/s** toàn hệ thống. Trung bình **200 request/s**, đỉnh gấp **4 lần**, tổng **17,28 triệu request/ngày**. Mục tiêu **p95 đầu-cuối ≤ 200 ms** để nhân viên nhận gợi ý nhãn trong lúc xử lý lượt quét. Đây là giả định về vận hành để tính sizing và chi phí. [Thông số thiết kế](design.yaml)

## 2. Nút thắt và bằng chứng

Giải mã và kiểm tra ảnh ở gateway thiên về CPU, còn gửi và nhận request giữa hai tầng có thời gian chờ I/O. Inference thiên về GPU, với phần chờ riêng do xếp hàng và gom batch. S1 đo **24.990,62 ảnh/s** trên T4 ở batch 256 và cold start **0,32017 s** trong benchmark. Batch nhỏ, giải mã ảnh thật, điều phối và SLO online làm môi trường phục vụ có điều kiện khác benchmark. [Export S1](../../results/s1.json)

Trong S2, W1 dùng threads chỉ đạt **1,06×** và lượt scaling từ 4 lên 8 process tăng từ **2,38× lên 2,48×**. Vì vậy gateway cần kiểm tra tải theo số request đồng thời và replica. Trên trace S2, policy theo hàng đợi giảm p95 chờ **109 → 1 giây**. Kết quả này là bằng chứng để chọn loại tín hiệu scale; ngưỡng phục vụ ảnh online sẽ được xác định bằng thử tải riêng. [Matrix](../../results/s2/matrix.json) · [Phân tích S2](../s2/FINDINGS.md)

## 3. Sizing

Cả hai tầng nhận toàn bộ tải đỉnh **800 request/s** trong kịch bản sizing. Gateway tạm dùng **500 request/s/replica**. Inference tạm dùng **400 request/s/replica**, lấy 2% throughput benchmark S1 rồi làm tròn xuống theo bậc 100 để dự phòng cho batch nhỏ và overhead online. Hai năng lực online và các độ trễ dưới đây là mục tiêu cần xác nhận bằng thử tải cùng camera, độ phân giải và phân bố batch dự kiến.

| Tầng | X (request/s/replica) | ρ | Replica peak | Replica min | W giả định | L ở peak | Cold start pod giả định |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gateway | 500 | 0,65 | 3 | 2 | 20 ms | 16 | 3 s |
| Inference | 400 | 0,70 | 3 | 2 | 50 ms | 40 | 15 s |

Tính `replicas_peak = ceil(λ × share / (X × ρ))`. Gateway cần `ceil(800 / 325) = 3` và inference cần `ceil(800 / 280) = 3`. Theo Little, `L = λ × share × W` cho lần lượt `800 × 0,020 = 16` và `800 × 0,050 = 40` request đang trong hệ thống ở từng tầng. `W` là thời gian trung bình giả định theo tầng, còn SLO 200 ms dùng p95 đầu-cuối.

Trong thời gian một pod khởi động, lượng request có thể tới là `λ × T_cold`. Ở đỉnh, gateway nhận khoảng **2.400** request trong 3 s và inference nhận khoảng **12.000** trong 15 s. Đây là lượng đến, trong khi các pod Ready vẫn xử lý song song. Nếu inference còn 2 pod Ready ở mức công suất mục tiêu **560 request/s**, chênh lệch **240 request/s** có thể tạo thêm khoảng **3.600** yêu cầu chờ trong 15 s. Vì vậy cần pre-warm trước peak và giới hạn hàng đợi khi tải tăng đột ngột. Cold start S1 **0,32017 s** chỉ đại diện cho các bước trong benchmark và tương ứng khoảng **256** lượt đến trong thời gian đó. [Thông số thiết kế](design.yaml) · [Phạm vi benchmark](../../lab/s1/bench.py)

## 4. Kiến trúc và tín hiệu scale

```mermaid
flowchart LR
    A["Camera tại 100 trạm"] --> B["Gateway CPU<br/>Xác thực, giải mã, scan_id"]
    B --> Q["Hàng đợi có giới hạn<br/>Tuổi tác vụ và độ sâu"]
    Q --> C["Service nội bộ"]
    C --> D["Inference Deployment<br/>T4, microbatch, /readyz"]
    D --> B
    B --> E["Nhãn hoặc yêu cầu xác nhận thủ công"]
    M["Bộ điều khiển scale"] -. "concurrency" .-> B
    M -. "queue depth, tuổi tác vụ, lịch peak" .-> D
```

Gateway là Deployment CPU, scale theo số request đang xử lý. Inference là Deployment GPU đứng sau Service nội bộ, gom tối đa 32 ảnh hoặc đợi tối đa 10 ms để tạo microbatch. Bộ điều khiển dùng độ sâu hàng đợi và tuổi tác vụ cũ nhất để tăng replica, đồng thời tính pod đang khởi động vào số replica đã yêu cầu. Mục tiêu là đưa replica thứ ba lên trước lịch peak khoảng 60 giây và dùng replica thứ tư trong quota khi burst bất thường. Các ngưỡng scale và giới hạn hàng đợi cần được hiệu chỉnh bằng thử tải. CPU vẫn được theo dõi để chẩn đoán gateway, còn queue phản ánh trực tiếp yêu cầu đang chờ ở tầng inference. [Phân tích tín hiệu từ S2](../s2/FINDINGS.md)

## 5. GPU, chia sẻ và quota

Dùng **NVIDIA Tesla T4**, **1 GPU dành riêng cho mỗi replica inference**, giữ 2 GPU ngoài peak và chạy 3 GPU ở peak. T4 có số đo S1 trực tiếp và mô hình mẫu đã chạy trên đó. GPU riêng cho mỗi pod hạn chế cạnh tranh bộ nhớ và compute giữa phiên bản phục vụ trong khi cần đo p95. Đặt quota dự kiến **4 GPU** cho namespace phục vụ online để có một suất dự phòng. Nếu cùng cụm còn có Job huấn luyện, đặt chúng trong hàng đợi và quota Kueue riêng để chúng không chiếm phần GPU phục vụ online. [Bằng chứng GPU](../../results/env.json) · [GPU scheduling](https://kubernetes.io/docs/tasks/manage-gpus/scheduling-gpus/) · [ResourceQuota](https://kubernetes.io/docs/concepts/policy/resource-quotas/)

## 6. Manifest và readiness

Deployment inference khai **2 replica ban đầu**, mỗi container yêu cầu một `nvidia.com/gpu`. Service nội bộ chọn pod bằng nhãn `app: parcel-inference`. Readiness gọi `/readyz`, cần trả 503 trong lúc load weights hoặc warm-up và trả 200 khi model sẵn sàng phục vụ. Cấu hình dùng image mẫu. Việc triển khai thực tế cần image phục vụ đúng hợp đồng, NVIDIA device plugin và kiểm thử readiness trên cụm. [Deployment](manifests/deployment.yaml) · [Service](manifests/service.yaml) · [Readiness probes](https://kubernetes.io/docs/concepts/workloads/pods/probes/)

## 7. Khi hệ thống gặp lỗi

| Tình huống | Phát hiện | Phản ứng |
| --- | --- | --- |
| Nhiều trạm gửi lại ảnh cùng lúc sau gián đoạn mạng | Độ sâu hàng đợi, tuổi tác vụ cũ nhất và lưu lượng theo trạm | Scale trong quota, giới hạn tốc độ theo trạm và chuyển yêu cầu hết thời hạn sang thủ công |
| Camera gửi ảnh lỗi hoặc gửi trùng | Tăng tỷ lệ lỗi giải mã hoặc trùng `scan_id` | Yêu cầu chụp lại ảnh lỗi và trả kết quả cũ cho lượt quét trùng |
| Model mới bị CUDA OOM khi warm-up hoặc gom batch | Lỗi CUDA OOM, thiếu pod Ready và p95 inference tăng | Giữ pod lỗi ngoài Service, rollback model, giảm giới hạn batch khi triển khai lại |
| Camera bị bẩn hoặc đổi góc chụp | Tỷ lệ độ tin cậy thấp hay sửa nhãn tăng tại một camera | Chuyển lượt nghi ngờ sang xác nhận thủ công và kiểm tra camera |

## 8. Chi phí và phương án rẻ hơn

Dùng giả định giá **0,50 USD/GPU-giờ** để so cấu hình. Chạy 2 GPU cả ngày là **48 GPU-giờ/ngày** (24 USD), chạy 3 GPU cả ngày là **72 GPU-giờ/ngày** (36 USD). Với 20 giờ ở 2 GPU và 4 giờ ở 3 GPU, ngày điển hình dùng **52 GPU-giờ**, khoảng **26 USD/ngày** và **0,00150 USD/1.000 request** trên 17,28 triệu request. Đây là phần chi phí GPU, làm tròn lịch peak theo giờ và tách riêng CPU, mạng, lưu trữ và quota dự phòng chưa sử dụng.

Phương án rẻ hơn giữ một GPU trong 20 giờ thấp điểm và lên ba GPU trước peak. Ngày điển hình dùng **32 GPU-giờ**, tức **16 USD/ngày** và **0,00093 USD/1.000 request**. Mức tiết kiệm 10 USD/ngày đổi lấy việc chỉ có một replica GPU phục vụ ngoài peak, khiến lỗi pod hoặc sự cố node có thể buộc các trạm phải chuyển sang xử lý thủ công cho tới khi replica thay thế Ready. [Thông số chi phí](design.yaml)
