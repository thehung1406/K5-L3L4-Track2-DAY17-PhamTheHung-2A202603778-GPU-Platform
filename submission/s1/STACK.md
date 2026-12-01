# STACK — Môi trường chạy S1

## Chuỗi từ GPU đến PyTorch

`Tesla T4 → driver NVIDIA 580.82.07 → CUDA runtime 13.0 và cuDNN → PyTorch 2.14.1+cu130`

| Tầng | Giá trị đo được | Vai trò |
| --- | --- | --- |
| GPU | Tesla T4, 15360 MiB VRAM, compute capability 7.5 (`sm_75`) | Thực thi kernel. Compute capability xác định kiến trúc đích của mã chạy trên GPU. |
| Driver | NVIDIA 580.82.07 | Cho phép phần mềm khởi tạo và điều khiển GPU. |
| CUDA runtime | CUDA 13.0, theo bản build PyTorch ghi trong log | Cung cấp API khởi chạy kernel, cấp phát bộ nhớ và truyền dữ liệu. |
| cuDNN | `92800` theo giá trị phiên bản trong log | Cung cấp các phép toán học sâu tối ưu trên GPU, chẳng hạn tích chập. |
| Framework | PyTorch `2.14.1+cu130` | Chạy mô hình và gọi các phép toán CUDA cho train và inference. |

Khi kiểm tra môi trường, PyTorch ghi nhận `cuda_available: true`. [Log môi trường S1](../../results/env.json)

## Khi wheel PyTorch yêu cầu driver mới hơn

Nếu driver thấp hơn mức mà CUDA runtime trong wheel hỗ trợ, bước khởi tạo CUDA có thể báo `cudaErrorInsufficientDriver`. Lỗi nằm ở giao tiếp giữa CUDA runtime và driver trên máy. Mức driver tối thiểu phụ thuộc vào phiên bản CUDA và quy tắc tương thích của NVIDIA. [Tương thích driver và CUDA](https://docs.nvidia.com/deploy/cuda-compatibility/latest/minor-version-compatibility.html) · [Mã lỗi CUDA Runtime](https://docs.nvidia.com/cuda/cuda-runtime-api/cuda_runtime_api/group__CUDART__TYPES.html)

## Khi image chỉ có mã cho sm_90

Tesla T4 cần mã tương thích với `sm_75`. Một image chỉ chứa mã nhị phân cho `sm_90` sẽ thiếu kernel phù hợp với T4. Khi ứng dụng gọi kernel đó, CUDA có thể báo `cudaErrorNoKernelImageForDevice`. Driver vẫn có thể nhận diện GPU vì việc nhận diện thiết bị và việc tìm mã kernel tương thích diễn ra ở hai bước khác nhau. [Tương thích mã GPU](https://docs.nvidia.com/cuda/archive/13.1.0/cuda-programming-guide/01-introduction/cuda-platform.html) · [Mã lỗi CUDA Runtime](https://docs.nvidia.com/cuda/cuda-runtime-api/cuda_runtime_api/group__CUDART__TYPES.html)
