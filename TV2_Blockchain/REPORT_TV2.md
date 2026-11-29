# PHẦN BÁO CÁO TV2 — PHÂN HỆ BLOCKCHAIN VÀ ORACLE

**Đề tài:** Nghiên cứu và xây dựng hệ thống đánh giá độ tin cậy, phát hiện gian lận trong gọi vốn cộng đồng ứng dụng Blockchain và Machine Learning

**Người phụ trách:** TV2 — Ng Anh
**Thời điểm thực nghiệm:** 29/11/2026

## Chương 4. Phân hệ Blockchain (Người 2 — Ng Anh)

Phân hệ Blockchain tiếp nhận kết quả đánh giá rủi ro từ mô hình học máy và chuyển kết quả đó thành các quy tắc quản lý tiền có thể kiểm chứng trên chuỗi. Trong phạm vi đồ án, hợp đồng thông minh chịu trách nhiệm giữ khoản đóng góp, ghi nhận trạng thái chiến dịch và quyết định việc rút hoặc hoàn tiền; các phép tính dữ liệu và đồ thị được thực hiện ngoài chuỗi. Cách phân công này giảm khối lượng tính toán phải đưa vào giao dịch blockchain, đồng thời giữ các quyết định liên quan đến quỹ đóng góp trong một hợp đồng có thể truy vết.

### 4.1. Kiến trúc Smart Contract và mô hình dữ liệu on-chain

Kiến trúc của hệ thống gồm ba thành phần liên tiếp: FastAPI của phân hệ Data & AI trả điểm rủi ro, Oracle chuyển điểm này thành giao dịch blockchain, và hợp đồng `Crowdfunding.sol` lưu trạng thái để thực thi chính sách dòng tiền. Phân hệ AI xử lý dữ liệu giao dịch mô phỏng bằng Python, NetworkX và mô hình Random Forest; hợp đồng không chạy mô hình học máy hoặc dựng đồ thị trên chuỗi. Thiết kế này phù hợp với vai trò của blockchain trong đồ án là lưu giữ quỹ và kết quả quyết định, thay vì thực hiện các phép tính có chi phí gas lớn.

Định danh chung giữa API và hợp đồng là `campaign_id` dạng chuỗi, chẳng hạn `C001`. Hợp đồng dùng `mapping(string => Campaign)` để Oracle và giao diện có thể tra cứu trực tiếp cùng một mã chiến dịch. Địa chỉ người tạo, người đóng góp, chủ sở hữu hợp đồng và Oracle trên Hardhat đều là địa chỉ Ethereum chuẩn gồm tiền tố `0x` và 40 ký tự thập lục phân. Các mã ví ngắn trong CSV của phân hệ AI chỉ là định danh mô phỏng; chúng không được diễn giải là địa chỉ có thể ký giao dịch trên chuỗi.

Để mô tả phần dữ liệu được lưu bền vững, Bảng 4.1 tổng hợp các trường chính của cấu trúc `Campaign` và các ánh xạ liên quan.

**Bảng 4.1. Dữ liệu chiến dịch và số dư đóng góp trong hợp đồng**

| Trường hoặc ánh xạ | Vai trò trong hệ thống |
| --- | --- |
| `campaignId`, `creator`, `exists` | Xác định chiến dịch, địa chỉ người tạo và sự tồn tại của mã. |
| `goalWei`, `deadline` | Quy định mục tiêu huy động tính bằng wei và thời điểm kết thúc. |
| `pledgedWei` | Ghi tổng tiền từng được đóng góp; giá trị này không giảm khi hoàn tiền. |
| `escrowBalance` | Ghi số tiền còn thực tế trong quỹ của chiến dịch; giảm khi hoàn tiền và về 0 khi giải ngân. |
| `riskScore`, `riskLevel`, `lastUpdatedAt` | Lưu điểm rủi ro, nhãn do API cung cấp và thời điểm Oracle cập nhật. |
| `status`, `isScored` | Biểu diễn trạng thái kiểm soát rủi ro và việc chiến dịch đã được chấm điểm hay chưa. |
| `kycVerified`, `withdrawn` | Ghi nhận việc xác minh bổ sung và việc quỹ đã được giải ngân. |
| `contributions[campaignId][donor]` | Theo dõi phần đóng góp còn có thể hoàn cho từng địa chỉ. |

Việc tách `pledgedWei` khỏi `escrowBalance` giúp hợp đồng vừa xác định chiến dịch đã đạt mục tiêu huy động hay chưa, vừa hạch toán đúng phần quỹ còn lại sau các giao dịch hoàn tiền. Trường `riskLevel` được lưu để đối chiếu với API, nhưng quyết định khóa rút tiền dựa trên `riskScore` và `status`, không dựa trên tên nhãn do mô hình trả về.

Hợp đồng quy định `KYC_THRESHOLD = 50` và `FREEZE_THRESHOLD = 80`. Bảng 4.2 thể hiện cách hai ngưỡng này chuyển điểm rủi ro thành trạng thái và tác động đến quyền rút tiền.

**Bảng 4.2. Chính sách trạng thái theo điểm rủi ro on-chain**

| Điểm rủi ro | Trạng thái | Tác động đến dòng tiền và sự kiện |
| --- | --- | --- |
| Chưa được Oracle chấm | `UNSCORED` | Chưa cho người tạo rút quỹ. |
| 0–50 | `NORMAL` | Có thể rút khi hết hạn và đạt mục tiêu huy động. |
| 51–80 | `KYC_REQUIRED` | Phát `KYCRequired`; yêu cầu xác minh bổ sung nhưng chưa khóa rút theo chính sách của nhóm. |
| 81–100 | `FROZEN` | Phát `ScamAlert`; chặn rút và cho phép người đóng góp yêu cầu hoàn tiền. |

Điểm 50 và 80 lần lượt vẫn thuộc mức thấp hơn; chỉ các điểm **lớn hơn** ngưỡng mới kích hoạt KYC hoặc đóng băng. Sự phân biệt này đặc biệt cần thiết vì nhãn `MEDIUM` của API TV1 bao gồm điểm 41–80, trong khi trạng thái `KYC_REQUIRED` của hợp đồng chỉ bắt đầu từ 51. Chiến dịch đã chuyển sang `FROZEN` không được Oracle chấm lại để hạ trạng thái, vì một số người đóng góp có thể đã nhận hoàn tiền dựa trên quyết định đóng băng trước đó.

### 4.2. Cơ chế quản lý dòng tiền và xử lý rủi ro

Vòng đời của chiến dịch bắt đầu bằng `createCampaign`, hàm chỉ chấp nhận mã chưa tồn tại, mục tiêu dương và thời lượng dương. Người dùng có thể gọi `donate` để gửi ETH trước thời điểm kết thúc nếu chiến dịch chưa được giải ngân và chưa bị đóng băng. Mỗi lần đóng góp làm tăng tổng tiền đã huy động, số dư quỹ và khoản ghi nhận riêng cho người đóng góp. Hợp đồng phát `CampaignCreated` và `Donated` để các thành phần ngoài chuỗi theo dõi các thay đổi này.

Quyền cập nhật điểm được giới hạn cho địa chỉ Oracle qua `updateRiskScore`. Hợp đồng từ chối điểm vượt quá 100, chiến dịch đã giải ngân hoặc chiến dịch đã ở trạng thái `FROZEN`. Sau khi nhận điểm hợp lệ, hợp đồng cập nhật trạng thái theo Bảng 4.2, phát `RiskScoreUpdated` và phát thêm `KYCRequired` hoặc `ScamAlert` khi điểm đi vào mức tương ứng. Danh sách ví nghi vấn được ghi trong sự kiện cập nhật để phục vụ tra cứu, nhưng không được lưu thành một mảng trong storage. Hàm `verifyKYC` cho phép chủ sở hữu hợp đồng ghi nhận đã xác minh ở chiến dịch `KYC_REQUIRED`; cờ xác minh này hiện không phải điều kiện bắt buộc để rút tiền.

Việc giải ngân qua `withdraw` chỉ được thực hiện bởi địa chỉ tạo chiến dịch, sau `deadline`, khi Oracle đã chấm điểm, `pledgedWei` đạt `goalWei`, quỹ còn tiền, chiến dịch chưa giải ngân và trạng thái không phải `FROZEN`. Do đó, một chiến dịch có điểm 51–80 vẫn có thể rút dù chưa được đánh dấu `kycVerified`, đúng với chính sách hai mức của nhóm. Trước khi chuyển ETH, hợp đồng đánh dấu đã giải ngân và đưa `escrowBalance` về 0, nhằm hạn chế khả năng gọi lại trong lúc chuyển tiền.

Người đóng góp sử dụng `refund` khi chiến dịch bị đóng băng, hoặc khi đã hết hạn nhưng tổng đóng góp không đạt mục tiêu (`pledgedWei < goalWei`). Hợp đồng xóa phần đóng góp có thể hoàn của địa chỉ gọi, giảm `escrowBalance` tương ứng rồi mới chuyển ETH. Quy tắc cập nhật trạng thái trước khi gửi tiền cũng được áp dụng ở `withdraw`, giúp hạn chế tái nhập trong quá trình thanh toán. Các điều kiện từ chối của từng hàm được hệ thống hóa ở Phụ lục B.

### 4.3. Cầu nối Oracle (Web3.py)

Oracle là thành phần nối kết hai miền thực thi: API chỉ cung cấp kết quả phân tích ngoài chuỗi, còn hợp đồng chỉ chấp nhận giao dịch do ví Oracle được chỉ định ký. Chương trình `oracle/oracle_bridge.py` có thể nhận danh sách mã chiến dịch qua `--sync-list`, hoặc dùng `--watch` để quét các sự kiện `CampaignCreated` và `Donated`. Với mỗi mã cần xử lý trong chế độ `--mode live`, chương trình gọi `POST /predict`, kiểm tra mã chiến dịch, điểm rủi ro và dữ liệu phản hồi, rồi ký giao dịch `updateRiskScore` bằng khóa của ví Oracle. Sau khi gửi giao dịch, chương trình chờ receipt và kiểm tra trạng thái thực thi trước khi ghi nhận kết quả.

Trong thực nghiệm, cầu nối đã gọi thành công API thật của TV1 và cập nhật điểm 5 cho C002; năm chiến dịch khác được đồng bộ bằng `benchmark_oracle.py` để thu thập số liệu ở Chương 6. Chế độ `--mode mock` chỉ tạo điểm mẫu nhằm kiểm tra hợp đồng khi API chưa hoạt động, vì vậy không được sử dụng làm bằng chứng về hiệu quả của mô hình AI. API TV1 cũng đã được kiểm tra với nguồn truy cập web local: phản hồi CORS cho phép nguồn `http://127.0.0.1:5500` và công bố header `X-Process-Time-ms` để trình duyệt đọc thời gian xử lý.

Việc Oracle có thể lắng nghe sự kiện không đồng nghĩa điểm rủi ro đã phản ánh ngay giao dịch mới trên Hardhat. Endpoint `/predict` hiện chấm dữ liệu CSV đã được nạp từ trước; một sự kiện `Donated` chỉ kích hoạt yêu cầu chấm lại, chưa tự bổ sung giao dịch on-chain vào dữ liệu đầu vào của mô hình. Giới hạn này được xem xét thêm ở Mục 4.5.

### 4.4. Triển khai mạng thử nghiệm, kiểm thử và chi phí Gas

Phân hệ được kiểm thử trên Hardhat local với chain ID 31337, Hardhat 3.23.0 và Solidity 0.8.28. Trình biên dịch bật tối ưu hóa 200 lượt và `viaIR`. Phần API chạy trên Python 3.12 với scikit-learn 1.9.1, tương thích với phiên bản đã tạo `model.joblib`. Bộ kiểm thử hợp đồng đạt **9/9** trường hợp, bao gồm bốn điểm biên 50, 51, 80, 81; quyền gọi của Oracle và chủ sở hữu; các điều kiện về hạn chót; cùng luồng rút và hoàn tiền cho nhiều người đóng góp.

Chi phí thực thi được mô tả bằng lượng gas tiêu thụ của từng giao dịch mẫu trong Bảng 4.3. Các phép đo dùng mảng `suspiciousWallets` rỗng và cùng môi trường Hardhat local; đây là đơn vị gas, không phải phí thanh toán bằng ETH hay giá trị quy đổi ra tiền trên mạng công khai.

**Bảng 4.3. Gas tiêu thụ của các hàm chính trên Hardhat local**

| Hàm hoặc trường hợp | Gas used |
| --- | ---: |
| `createCampaign` | 136.215 |
| `donate` | 95.673 |
| `updateRiskScore` — `NORMAL` | 101.874 |
| `updateRiskScore` — `KYC_REQUIRED` | 103.851 |
| `updateRiskScore` — `FROZEN` | 103.789 |
| `verifyKYC` | 31.090 |
| `withdraw` | 45.442 |
| `refund` | 35.319 |
| `setOracle` | 30.512 |

Trong bộ tình huống được đo, `createCampaign` dùng nhiều gas nhất vì phải khởi tạo nhiều trường dữ liệu trong storage. Lượng gas của `updateRiskScore` thay đổi theo trạng thái và nội dung sự kiện; năm giao dịch cập nhật điểm ở chế độ live sử dụng từ 101.838 đến 113.886 gas khi phản hồi API có danh sách ví nghi vấn. Các con số trên là quan sát ở một cấu hình thử nghiệm cụ thể, không phải mức gas cố định cho mọi dữ liệu đầu vào.

### 4.5. Hạn chế của phân hệ Blockchain

Kết quả hiện chỉ được xác nhận trên Hardhat local; hợp đồng chưa được triển khai và đánh giá trên testnet công khai hoặc mainnet. Cơ chế Oracle cũng tập trung vào một ví được chủ sở hữu hợp đồng chỉ định. Hợp đồng có thể xác thực người gửi điểm, nhưng không thể tự chứng minh điểm đó được mô hình tính đúng hay dữ liệu đầu vào đáng tin cậy. Do vậy, độ tin cậy của quyết định on-chain vẫn phụ thuộc vào phân hệ AI, quá trình vận hành Oracle và quyền quản lý khóa ký.

Một giới hạn khác liên quan đến tính mới của điểm số. Hợp đồng yêu cầu chiến dịch đã được chấm trước khi rút, nhưng chưa kiểm tra điểm có được tính sau lần `donate` cuối cùng hay không. Khi `/predict` vẫn dùng CSV cố định, một khoản đóng góp mới trên Hardhat không tự làm thay đổi đặc trưng AI. TV1 có endpoint đọc thử các sự kiện donate qua `/blockchain/hybrid-preview/{id}`; phép thử với C005 cho điểm xem trước tăng từ 2 lên 10 sau hai giao dịch, song kết quả này kết hợp dữ liệu CSV mô phỏng với giao dịch on-chain và chỉ phục vụ đọc. Nó chưa tạo thành quy trình tự động xác nhận rồi cập nhật điểm mới lên hợp đồng.

## Chương 6. Thực nghiệm đầu-cuối (Người 2 — Ng Anh)

Chương này đánh giá phần chuỗi tích hợp đã vận hành được giữa mô hình AI, Oracle và hợp đồng thông minh. Thuật ngữ “đầu-cuối” trong tên chương phản ánh mục tiêu kiến trúc của đồ án; phạm vi số đo thực tế được xác định rõ ở Mục 6.1 và 6.3 để tránh hiểu nhầm rằng toàn bộ thao tác trên giao diện đã được đo.

### 6.1. Hiện trạng kết nối chuỗi hệ thống

Trong lần kiểm chứng cục bộ, phân hệ TV1 có đủ API, mã xử lý dữ liệu, mô hình đã huấn luyện và các bộ CSV cần thiết. `GET /health` phản hồi trạng thái hoạt động với 300 chiến dịch, ngưỡng KYC 50 và ngưỡng đóng băng 80. Các tệp TV2 được sắp theo cấu trúc mà Hardhat và chương trình Oracle sử dụng. Từ đó, chuỗi **FastAPI TV1 → Oracle Python → hợp đồng trên Hardhat** đã chạy bằng điểm dự đoán thật và giao dịch ký bằng ví Oracle. Việc đóng góp, giải ngân và hoàn tiền cũng được thực hiện bằng ETH thử nghiệm trên local chain.

Phân hệ TV1 còn có chức năng đọc thử sự kiện blockchain để tạo điểm xem trước cho C005. Chức năng này xác nhận khả năng truy vấn dữ liệu on-chain của API, nhưng chưa phải luồng cập nhật tự động dữ liệu đầu vào của mô hình rồi ghi điểm mới về hợp đồng. Mã frontend TV3 không có trong phiên bản repo được đối chiếu, nên chưa thể xác nhận luồng **Web → MetaMask → Hardhat** và chưa thể đo thời gian kể từ thao tác của người dùng trên trang web. Vì vậy, các kết quả ở chương này chỉ chứng minh phần tích hợp API, Oracle, hợp đồng và dòng tiền trong môi trường local; chúng không được trình bày như kết quả E2E của cả giao diện. Địa chỉ hợp đồng phát sinh khi triển khai local chỉ có giá trị trong phiên node tương ứng.

### 6.2. Kịch bản thực nghiệm và đối chiếu điểm rủi ro

Việc chọn chiến dịch minh họa bắt đầu từ `eval_predictions.csv`, nơi điểm rủi ro được tạo theo dự đoán ngoài fold của quy trình cross-validation năm phần. Sau đánh giá này, mô hình trong `model.joblib` được huấn luyện lại trên toàn bộ 300 chiến dịch; do đó, điểm `/predict` của những chiến dịch có sẵn là điểm chấm trên chính tập đã học. Điểm cross-validation được dùng để mô tả khả năng khái quát của mô hình, còn điểm API mới là giá trị đã thực sự được Oracle gửi lên hợp đồng trong buổi thử. Hai loại điểm phải được trình bày song song, không thay thế cho nhau.

Bảng 6.1 đối chiếu một chiến dịch sạch, các chiến dịch wash trading và một chiến dịch scammer đã được tạo trên Hardhat rồi chấm bằng API live. Trạng thái ở cột cuối là trạng thái được đọc từ hợp đồng sau giao dịch Oracle.

**Bảng 6.1. Điểm cross-validation, điểm API và trạng thái on-chain của chiến dịch mẫu**

| Mã | Kịch bản mô phỏng | Điểm CV | Điểm API | Trạng thái on-chain |
| --- | --- | ---: | ---: | --- |
| C001 | clean | 6 | 4 | `NORMAL` |
| C007 | wash trading | 56 | 92 | `FROZEN` |
| C113 | wash trading | 22 | 74 | `KYC_REQUIRED` |
| C003 | wash trading | 82 | 92 | `FROZEN` |
| C004 | scammer | 97 | 98 | `FROZEN` |

C001 giữ mức rủi ro thấp ở cả hai nguồn điểm, trong khi C003 và C004 đều vượt ngưỡng đóng băng. Hai trường hợp C007 và C113 cho thấy lý do phải tách bạch nguồn điểm: C007 thuộc mức KYC theo điểm CV nhưng bị đóng băng theo điểm API; C113 có điểm CV thấp song chuyển sang KYC khi Oracle dùng điểm API. Đây là khác biệt giữa hai cách chấm, không phải bằng chứng rằng một điểm riêng lẻ đã được dự đoán đúng hay sai so với nhãn thực tế.

Để xem mức độ phổ biến của chênh lệch trên, Bảng 6.2 phân nhóm cả 300 chiến dịch theo hai ngưỡng chính sách ở từng nguồn điểm. Mỗi ô là số chiến dịch có cặp mức tương ứng, không phải số dự đoán đúng theo nhãn gian lận.

**Bảng 6.2. Đối chiếu mức rủi ro theo điểm CV và điểm API trên 300 chiến dịch**

| Mức theo CV / mức theo API | OK (0–50) | KYC (51–80) | FREEZE (81–100) |
| --- | ---: | ---: | ---: |
| OK (0–50) | 164 | 4 | 11 |
| KYC (51–80) | 15 | 0 | 27 |
| FREEZE (81–100) | 1 | 0 | 78 |

Tổng các ô là 300. Đáng chú ý, không có chiến dịch nào đồng thời ở mức KYC theo cả hai nguồn điểm; 42 chiến dịch thuộc mức KYC theo CV được API phân sang OK hoặc FREEZE. Các tổng cột API là 180 OK, 4 KYC và 116 FREEZE, nhưng các tỷ lệ này không phải chỉ số đánh giá độ chính xác của mô hình. Kết quả đánh giá AI cần lấy từ cross-validation do TV1 báo cáo, vì API đang chấm lại tập đã được dùng để huấn luyện mô hình cuối.

Ngoài trạng thái cảnh báo, khả năng bảo vệ dòng tiền cần được kiểm chứng bằng giao dịch thực tế. Bảng 6.3 trình bày ba chiến dịch khác được tạo trên cùng môi trường Hardhat, mỗi chiến dịch nhận đủ mục tiêu từ hai ví đóng góp, sau đó Oracle lấy điểm API thật và kịch bản giải ngân hoặc hoàn tiền được thực hiện sau hạn chót.

**Bảng 6.3. Kiểm chứng rút và hoàn tiền theo ba mức rủi ro trên Hardhat local**

| Mã và kịch bản | Mục tiêu | Điểm CV / API | Sự kiện và trạng thái | Kết quả sau hạn chót |
| --- | ---: | ---: | --- | --- |
| C005 — clean | 29 ETH thử | 10 / 2 | `NORMAL` | Người tạo rút thành công; `escrowBalance = 0`. |
| C179 — scammer | 95 ETH thử | 24 / 80 | `KYCRequired`, chưa xác minh | Người tạo vẫn rút thành công; `escrowBalance = 0`. |
| C019 — wash trading | 116 ETH thử | 100 / 100 | `ScamAlert`, `FROZEN` | `withdraw` bị từ chối; hai ví đóng góp gọi `refund` thành công; `escrowBalance = 0`. |

Kết quả xác nhận hợp đồng thực thi đúng hai ngưỡng: C179 có điểm 80 nên thuộc mức KYC và chưa bị khóa rút, còn C019 có điểm 100 nên bị đóng băng và người đóng góp nhận lại tiền. Thời điểm kết thúc được đẩy tiến bằng chức năng time travel của Hardhat; thí nghiệm không chờ thời gian thực trôi hết. Các khoản ETH là tiền thử nghiệm trên local chain, không phải tiền thật.

Dữ liệu đầu vào, nhãn kịch bản và luật mô phỏng hành vi gian lận đều do nhóm xây dựng, vì vậy đánh giá trên bộ dữ liệu này có nguy cơ mang tính vòng tròn khi mô hình học lại cấu trúc do chính nhóm định nghĩa. Theo đánh giá của TV1, đặc trưng đồ thị không làm tăng F1 ở cấp chiến dịch trong bộ mô phỏng; giá trị của đồ thị ở đây nằm ở khả năng giải thích quan hệ ví và trực quan hóa. Phép thử riêng `/simulate/sybil` trên C001 với 50 ví mô phỏng làm điểm tăng từ 4 lên 64, tức từ OK sang KYC, **không đạt mức FREEZE**. Kết quả của mẫu tấn công đơn giản này không được thay bằng kết quả từ mẫu theo generator của TV1 hoặc diễn đạt như thể mọi cuộc tấn công Sybil đều dẫn đến khóa rút.

### 6.3. Đánh giá độ trễ chặng API – Oracle – Blockchain

Thời gian đồng bộ được đo khi `benchmark_oracle.py --mode live` xử lý năm mã chiến dịch, mỗi mã một lần trên cùng máy local. `api_ms` là thời gian HTTP khứ hồi từ trước lúc gửi yêu cầu đến khi nhận phản hồi; `api_process_ms` lấy từ header `X-Process-Time-ms`; `tx_confirm_ms` là thời gian từ lúc gửi giao dịch đã ký đến khi nhận receipt. `total_oracle_ms` tính từ trước lời gọi API đến receipt, nên bao gồm cả chuẩn bị tham số, ước lượng gas và ký giao dịch. Do có các công đoạn trung gian, tổng này không bằng phép cộng đơn giản của hai cột API và xác nhận giao dịch.

Bảng 6.4 giữ nguyên số đo của từng lần đồng bộ và trình bày trung vị của năm quan sát. Dấu phẩy biểu thị phần thập phân của mili giây, còn dấu chấm trong cột gas là dấu phân tách hàng nghìn.

**Bảng 6.4. Độ trễ đồng bộ từ API qua Oracle đến Hardhat local**

| Mã | API khứ hồi (ms) | API xử lý (ms) | Xác nhận giao dịch (ms) | Tổng Oracle–chain (ms) | Gas used |
| --- | ---: | ---: | ---: | ---: | ---: |
| C001 | 322,321 | 276,5 | 25,392 | 422,292 | 101.838 |
| C007 | 167,886 | 161,4 | 19,871 | 243,200 | 113.886 |
| C113 | 161,376 | 155,0 | 24,039 | 243,490 | 108.889 |
| C003 | 138,820 | 133,1 | 36,742 | 242,989 | 113.886 |
| C004 | 136,781 | 109,5 | 11,763 | 201,974 | 103.789 |
| **Trung vị (n = 5)** | **161,376** | **155,0** | **24,039** | **243,200** | **108.889** |

Trung vị thời gian từ lúc Oracle bắt đầu gọi API đến khi giao dịch được xác nhận là **243,20 ms** trong năm phép đo local. C001 mất thời gian hơn các trường hợp còn lại, nhưng số quan sát quá ít để kết luận về phân bố độ trễ hay khả năng mở rộng. Bảng này không bao gồm thao tác trên giao diện, thời gian MetaMask yêu cầu người dùng ký hoặc thời gian chờ xác nhận trên mạng công khai; do đó, không được xem là độ trễ E2E của toàn bộ hệ thống. Giá trị thô và mã giao dịch được lưu trong `reports/live_api_oracle_latency.csv`.

## Phụ lục B — Đặc tả Smart Contract

Phụ lục này hệ thống hóa giao diện gọi của `Crowdfunding.sol` để người đọc đối chiếu phần mô tả ở Chương 4 với các điều kiện được kiểm tra trong mã nguồn. Bảng B.1 liệt kê quyền truy cập, tham số và các trường hợp chính khiến lời gọi bị từ chối.

**Bảng B.1. Đặc tả các hàm của hợp đồng Crowdfunding**

| Hàm | Tham số chính | Quyền gọi | Điều kiện từ chối chính |
| --- | --- | --- | --- |
| `setOracle` | `newOracle: address` | Chủ sở hữu hợp đồng | Địa chỉ mới bằng zero. |
| `createCampaign` | `campaignId: string`, `goalWei`, `durationSeconds` | Bất kỳ địa chỉ nào | ID rỗng hoặc đã tồn tại; mục tiêu hoặc thời lượng bằng zero. |
| `donate` | `campaignId`, `msg.value` | Bất kỳ địa chỉ nào | Không có chiến dịch; số tiền bằng zero; đã hết hạn, đã rút hoặc đã đóng băng. |
| `updateRiskScore` | `campaignId`, `score`, `riskLevel`, `suspiciousWallets` | Chỉ Oracle | Không có chiến dịch; điểm trên 100; đã rút hoặc đã đóng băng. |
| `verifyKYC` | `campaignId` | Chủ sở hữu hợp đồng | Không có chiến dịch; trạng thái không phải KYC; đã xác minh. |
| `withdraw` | `campaignId` | Người tạo chiến dịch | Chưa hết hạn, chưa chấm điểm, bị đóng băng, chưa đạt mục tiêu, đã rút hoặc quỹ rỗng. |
| `refund` | `campaignId` | Người có khoản đóng góp chưa hoàn | Chưa đóng băng và chưa hết hạn mà không đạt mục tiêu; không còn khoản đóng góp để hoàn. |
| `campaigns`, `contributions` | Mã chiến dịch, địa chỉ người đóng góp | Đọc công khai | Trả dữ liệu trạng thái hoặc khoản đóng góp theo khóa tra cứu. |

Các hàm ghi dữ liệu phát ra sự kiện tương ứng: `CampaignCreated`, `Donated`, `RiskScoreUpdated`, `KYCRequired`, `KYCVerified`, `ScamAlert`, `Withdrawn` và `Refunded`; việc thay ví Oracle phát `OracleChanged`. Trong `RiskScoreUpdated`, mảng `suspiciousWallets` nằm ở log sự kiện thay vì được duy trì như danh sách trong storage. Bảng đặc tả này phản ánh hợp đồng đã được kiểm thử trên Hardhat local, không hàm ý hợp đồng đã được kiểm toán bảo mật độc lập.

## Phụ lục C — Mã nguồn và hướng dẫn tái lập thực nghiệm

Mã nguồn nhóm được đối chiếu tại [crowdfunding-fraud-detection](https://github.com/caole120305-creator/crowdfunding-fraud-detection). Phần AI nằm trong `TV1_AI/`; phần TV2 gồm `contracts/Crowdfunding.sol`, `test/Crowdfunding.test.js`, các script triển khai và đo gas trong `scripts/`, cầu nối trong `oracle/`, ABI trong `artifacts_export/` và số liệu trong `reports/`. Lần đối chiếu bắt đầu từ commit `d049c6e` của nhánh `main`. Bản chỉnh lý TV2 đã được đẩy lên [nhánh `tv2-integration-report-20261129`](https://github.com/caole120305-creator/crowdfunding-fraud-detection/tree/tv2-integration-report-20261129) để nhóm xem và hợp nhất; tại thời điểm viết, nhánh này chưa được hợp nhất vào `main`. Tệp `TV2_repo_changes.patch` trong gói bàn giao được tạo từ chênh lệch so với `d049c6e` và đã được kiểm tra bằng `git apply --check` trên clone sạch của commit đó.

Để tái lập môi trường trên Windows PowerShell, trước tiên lấy mã nguồn và cài các phụ thuộc trong thư mục TV2:

```powershell
git clone https://github.com/caole120305-creator/crowdfunding-fraud-detection.git
cd crowdfunding-fraud-detection
git apply C:\duong-dan-den\TV2_repo_changes.patch
cd TV2_Blockchain
npm ci
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r oracle\requirements.txt
.venv\Scripts\python.exe -m pip install fastapi uvicorn pandas networkx scikit-learn==1.9.1 joblib
npx hardhat test
npx hardhat run scripts/gas_report.js
```

Tiếp theo, chạy FastAPI trong một cửa sổ PowerShell riêng. Biến `CROWDTRUST_TV2_ROOT` chỉ phục vụ các endpoint đọc thử dữ liệu blockchain tùy chọn của TV1:

```powershell
cd crowdfunding-fraud-detection\TV1_AI
$env:CROWDTRUST_TV2_ROOT = (Resolve-Path ..\TV2_Blockchain).Path
..\TV2_Blockchain\.venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8000
```

Trong cửa sổ thứ hai, chạy `npx hardhat node` từ `TV2_Blockchain/` và giữ node hoạt động. Cửa sổ thứ ba dùng để triển khai hợp đồng và tạo tệp cấu hình mạng mới:

```powershell
cd crowdfunding-fraud-detection\TV2_Blockchain
$env:CROWDTRUST_SEED_IDS = "C002,C001,C007,C113,C003,C004"
npx hardhat run scripts/deploy.js --network localhost
```

Thiết lập `ORACLE_PRIVATE_KEY` bằng khóa của **tài khoản số 1 thuộc Hardhat node local vừa chạy** trong đúng cửa sổ dùng Oracle. Khóa này chỉ dành cho mạng thử nghiệm; không ghi vào repo và không dùng trên mạng công khai. Khi API và node đã sẵn sàng, chạy các lệnh sau từ `TV2_Blockchain/`:

```powershell
.venv\Scripts\python.exe oracle\oracle_bridge.py --mode live --api-url http://127.0.0.1:8000 --sync-list C002
.venv\Scripts\python.exe oracle\benchmark_oracle.py --mode live --api-url http://127.0.0.1:8000 --sync-list C001,C007,C113,C003,C004
.venv\Scripts\python.exe scripts\verify_live_cashflows.py
```

Script kiểm chứng dòng tiền tạo thêm C005, C179 và C019. Các mã này cần chưa tồn tại trong deployment đang dùng; để đo lại cùng kịch bản, nên triển khai trên phiên node mới. Tương tự, phép đo Oracle cần chiến dịch chưa được chấm điểm hoặc chưa chuyển sang `FROZEN`. Mỗi lần khởi động lại Hardhat node phải triển khai lại hợp đồng và dùng `artifacts_export/deployment.json` mới; địa chỉ của phiên cũ không còn đại diện cho trạng thái của phiên mới. Dữ liệu đối chiếu 300 chiến dịch, gas, giao dịch dòng tiền và độ trễ nằm lần lượt trong `reports/api_cv_comparison.csv`, `reports/gas_report.md`, `reports/live_cashflow_results.json` và `reports/live_api_oracle_latency.csv`.

## Gợi ý khung Phụ lục A — Nhật ký sai sót

Phụ lục A của báo cáo nhóm nên ghi các sai sót có thể đối chiếu được với chứng cứ và ngày xảy ra thực tế. Bảng A.1 là khung để người phụ trách tự điền sau khi kiểm tra nhật ký, mã nguồn hoặc lịch sử làm việc; các ô trống không biểu thị sự kiện đã xảy ra.

**Bảng A.1. Khung ghi nhận sai sót và biện pháp xử lý**

| Ngày thực tế | Sai sót được xác nhận | Bằng chứng | Cách xử lý |
| --- | --- | --- | --- |
| [Tự điền] | [Chỉ ghi sự kiện đã xảy ra] | [Log, phép thử hoặc commit] | [Biện pháp có thể kiểm chứng] |

Trong quá trình kiểm tra TV2 có hai vấn đề kỹ thuật có thể dùng làm đầu mối đối chiếu: các tệp TV2 từng được đặt phẳng khiến Hardhat và phần đọc tệp của TV1 không tìm thấy cấu trúc dự kiến; mô hình `model.joblib` được lưu với scikit-learn 1.9.1 nên môi trường 1.8.0 phát cảnh báo lệch phiên bản. Người phụ trách cần xác nhận ngày phát hiện và chứng cứ tương ứng trước khi đưa chúng vào nhật ký chính thức; không tự suy diễn đây là lỗi do AI gây ra.
