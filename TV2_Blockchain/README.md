# CrowdTrust — TV2 Blockchain & Oracle

Chạy Hardhat, Oracle và xem quy tắc dòng tiền trong [HANDOVER_TV2.md](HANDOVER_TV2.md).
Mã hợp đồng ở `contracts/`, test ở `test/`, script deploy ở `scripts/`, Oracle Python ở `oracle/`.
`REPORT_TV2.md` ghi kết quả tích hợp thật và giới hạn của phép đo.
`deployment.json` chỉ thuộc lần chạy Hardhat local; hãy chạy deploy lại sau khi khởi động node mới.

Phân hệ TV1 nằm ở `../TV1_AI/`. Để TV1 dùng cầu nối local, đặt
`CROWDTRUST_TV2_ROOT` thành đường dẫn tuyệt đối tới thư mục này.
