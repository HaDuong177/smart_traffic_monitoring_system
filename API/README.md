# API worker

API worker dùng pipeline tại `../pipeline` và đọc cấu hình kết nối từ biến môi
trường `AI_API_BASE_URL`, `AI_API_USERNAME`, `AI_API_PASSWORD` và `AI_DEVICE`.
Repository không lưu password, access token hay refresh token thật.

`requirements_api.txt` chứa dependency runtime bổ sung cho HTTP server. File
requirements ở root đã bao gồm cả dependency pipeline và API.

