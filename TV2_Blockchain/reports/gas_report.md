# Gas usage — Hardhat local

Mỗi dòng là `gasUsed` của một giao dịch thành công, không phải trung bình hay chi phí ETH.
Solidity 0.8.28, optimizer 200 runs, viaIR; dữ liệu mẫu, mảng suspiciousWallets rỗng.

| Hàm / tình huống | Gas used |
| --- | ---: |
| createCampaign | 136215 |
| donate | 95673 |
| updateRiskScore NORMAL | 101874 |
| withdraw | 45442 |
| createCampaign (second ID) | 136215 |
| updateRiskScore KYC | 103851 |
| verifyKYC | 31090 |
| createCampaign (third ID) | 136215 |
| donate (second donor) | 95673 |
| updateRiskScore FROZEN | 103789 |
| refund | 35319 |
| setOracle | 30512 |

Gas của updateRiskScore sẽ tăng nếu suspiciousWallets dài hơn vì danh sách được ghi vào event.
