# Model weights

Các checkpoint `.pt` trong thư mục này được quản lý bằng Git LFS. Sau khi clone,
luôn chạy `git lfs pull` và `python scripts/preflight.py`.

`pipeline/configs/default.yaml` dùng:

- `object/pt/object__yolo26l__coco80_1280p.pt`
- `plate/pt/plate__yolo11s_obb__licenseplates_bsd_bsv_320p.pt`
- `character/pt/character__yolo11l__plate_char_b16.pt`

`pipeline/configs/mapillary.yaml` dùng object Mapillary và plate detector
MorseTech. Model MorseTech được tham chiếu từ
https://huggingface.co/morsetechlab/yolov11-license-plate-detection.

TensorRT engine được tạo vào các thư mục `weights/<role>/engine/` bởi
`convert_pipeline_to_tensorrt.py`; engine không được commit vì không portable.

Các checkpoint có thể mang giấy phép khác mã nguồn. Người phát hành repository
phải xác nhận quyền phân phối từng checkpoint và giấy phép Ultralytics trước khi
đặt repository ở chế độ public hoặc dùng thương mại.

