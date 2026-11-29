# Bàn giao TV2 — Blockchain & Oracle

## Đã có

- Contract `contracts/Crowdfunding.sol`, Hardhat 3, Solidity 0.8.28.
- Test `test/Crowdfunding.test.js` cho quyền, thời hạn, ngưỡng 50/51/80/81, rút và hoàn tiền.
- Script deploy và seed `C001`, `C002`, `C012` ở trạng thái `UNSCORED`.
- ABI và địa chỉ từ lần deploy local ở `artifacts_export/`.
- Oracle Python hỗ trợ `--sync-list`, `--watch`, `--mode mock` và `--mode live`.
- Gas từ giao dịch local ở `reports/gas_report.md`; đo mock Oracle ở `reports/mock_oracle_latency.csv`.

## Quy tắc tiền

| Điểm | Trạng thái | Hành động |
| ---: | --- | --- |
| Chưa chấm | UNSCORED | Không rút được |
| 0–50 | NORMAL | Rút sau deadline nếu đạt goal |
| 51–80 | KYC_REQUIRED | Phát `KYCRequired`, owner có thể ghi nhận KYC; **không khóa rút** |
| 81–100 | FROZEN | Phát `ScamAlert`, không nhận donate mới, không rút, donor được hoàn tiền |

`withdraw` chỉ dành cho creator, sau deadline, sau khi Oracle chấm, đạt goal và chưa rút. `refund` dành cho donor khi FROZEN hoặc sau deadline mà không đạt goal. `pledgedWei` là tổng từng được đóng góp; `escrowBalance` là tiền còn trong quỹ và giảm khi hoàn. FROZEN không được chấm lại để không mở rút sau khi donor bắt đầu nhận hoàn tiền. Contract cũng từ chối chấm lại sau khi đã rút.

Trạng thái được suy từ `riskScore`. `riskLevel` chỉ là nhãn của API để hiển thị; mức `MEDIUM` của TV1 gồm cả điểm 41–50, nên TV3 cần đọc `status` on-chain khi hiển thị hành động KYC.

## Cài và chạy trên Windows PowerShell

Yêu cầu Node.js từ 22.13 và Python 3.10+.

```powershell
cd TV2_Blockchain
npm ci
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r oracle\requirements.txt
npx hardhat test
npx hardhat run scripts/gas_report.js
```

Mở terminal thứ nhất và để node chạy:

```powershell
npx hardhat node
```

Terminal thứ hai:

```powershell
npx hardhat run scripts/deploy.js --network localhost
```

Khi cần chọn chiến dịch từ bộ TV1, đặt `CROWDTRUST_SEED_IDS` trước khi deploy.
Script lấy `goal_eth` từ `../TV1_AI/campaigns.csv` nếu có; có thể đổi đường dẫn bằng
`CROWDTRUST_CAMPAIGNS_CSV`. Ví dụ:

```powershell
$env:CROWDTRUST_SEED_IDS = "C001,C007,C113,C003,C004"
npx hardhat run scripts/deploy.js --network localhost
```

Hardhat in các tài khoản và private key thử nghiệm khi khởi động. Lấy private key của **account #1** và chỉ đặt trong biến môi trường của terminal chạy Oracle; không đưa vào `deployment.json` hay frontend.

```powershell
$env:ORACLE_PRIVATE_KEY = "<private key account #1 từ Hardhat node>"
.venv\Scripts\python.exe oracle\oracle_bridge.py --mode mock --sync-list C001,C002,C012
```

Để đo mock từ trạng thái `UNSCORED`, dùng một deployment mới trước khi chạy:

```powershell
.venv\Scripts\python.exe oracle\benchmark_oracle.py --mode mock --sync-list C001,C002,C012
```

`oracle_bridge.py` bỏ qua chiến dịch có cùng điểm và nhãn, đã rút hoặc đã FROZEN. Vì thế benchmark trên chiến dịch đã sync sẽ không có giao dịch; dùng một lần deploy mới để lấy mẫu đo.

Khi đủ bộ chạy TV1 (`api.py`, `fraud_engine.py`, `model.joblib` và các CSV), chạy FastAPI rồi dùng `--mode live --api-url http://<máy-TV1>:8000`. `--rpc-url` cho phép chỉ định node khác máy. Ví dụ:

```powershell
.venv\Scripts\python.exe oracle\oracle_bridge.py --mode live --api-url http://127.0.0.1:8000 --sync-list C001,C002,C012
```

`--watch` theo dõi `CampaignCreated` và `Donated`; mặc định bắt đầu từ block tiếp theo. Có thể dùng `--from-block N` để đọc sự kiện cũ.

## Gói cho TV3

- `artifacts_export/Crowdfunding.abi.json`: ABI cho ethers.js.
- `artifacts_export/deployment.json`: `contractAddress`, `rpcUrl`, `chainId`, `owner`, `oracle`.
- Hàm chính: `createCampaign`, `donate`, `campaigns`, `contributions`, `withdraw`, `refund`, `verifyKYC`.
- Event chính: `CampaignCreated`, `Donated`, `RiskScoreUpdated`, `KYCRequired`, `KYCVerified`, `ScamAlert`, `Withdrawn`, `Refunded`.
- Thêm mạng Hardhat vào MetaMask: RPC `http://127.0.0.1:8545`, chain ID `31337`, ký hiệu `ETH`. Import **account #2** của node để thao tác creator hoặc account khác để donate. Chỉ dùng các private key này trên local node.
- Sau mỗi lần tắt và mở lại node Hardhat, deploy lại rồi chuyển `deployment.json` mới cho TV3. Địa chỉ trong file là kết quả của **lần chạy local**, không phải địa chỉ bền vững trên mạng công khai.

TV3 cần gọi contract bằng cùng `campaign_id` dạng chuỗi. Ví 8 ký tự của CSV chỉ là dữ liệu mô phỏng của TV1, không phải địa chỉ giao dịch Ethereum. Nếu frontend gọi FastAPI từ trình duyệt, TV1 cần bật CORS và `expose_headers=["X-Process-Time-ms"]` để TV3 đọc thời gian xử lý.

## Phạm vi đo lường và demo

1. **Mock Oracle + local chain:** đã chạy, điểm mẫu C001=10, C002=60, C012=90; dữ liệu giả và không đo AI.
2. **Live API + Oracle:** chỉ đo được sau khi TV1 cung cấp đủ bộ chạy và API hoạt động.
3. **Full E2E gồm Web + MetaMask:** chờ TV3 tích hợp Web3 và giao diện sự kiện.

API hiện tại của TV1 chấm chiến dịch từ CSV nạp lúc khởi động. Donate trên Hardhat chưa tự thay đổi đặc trưng hay điểm AI; để demo luồng đó cần TV1 mở rộng đường nhận giao dịch mới. Không dùng `/simulate/sybil` hoặc mock frontend để tuyên bố đã đo phát hiện on-chain thực.

Contract yêu cầu có điểm trước khi rút, nhưng hiện **chưa bắt buộc điểm phải được tính sau lần donate cuối cùng**. Với demo, Oracle cần chạy lại sau các donate và trước khi creator rút; nếu dùng cho tiền thật, cần thêm quy tắc về độ mới của điểm và thời gian chờ sau deadline.

Các giá trị gas là `gasUsed` của giao dịch trên Hardhat local, không phải chi phí ETH trên mainnet và không phải trung bình nhiều lần. Mẫu độ trễ local cũng phụ thuộc máy và node tại lúc chạy.
