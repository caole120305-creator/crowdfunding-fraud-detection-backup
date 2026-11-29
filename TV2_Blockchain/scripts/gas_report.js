import { network } from "hardhat";
import { mkdirSync, writeFileSync } from "node:fs";

const { ethers } = await network.getOrCreate();
const [owner, oracle, creator, donorA, donorB, replacement] = await ethers.getSigners();
const contract = await ethers.deployContract("Crowdfunding", [oracle.address]);
await contract.waitForDeployment();
const rows = [];

async function record(label, txPromise) {
  const receipt = await (await txPromise).wait();
  rows.push([label, receipt.gasUsed.toString()]);
}

async function end(id) {
  const c = await contract.campaigns(id);
  await ethers.provider.send("evm_setNextBlockTimestamp", [Number(c.deadline)]);
  await ethers.provider.send("evm_mine", []);
}

await record("createCampaign", contract.connect(creator).createCampaign("C001", ethers.parseEther("1"), 3600));
await record("donate", contract.connect(donorA).donate("C001", { value: ethers.parseEther("1") }));
await record("updateRiskScore NORMAL", contract.connect(oracle).updateRiskScore("C001", 50, "MEDIUM", []));
await end("C001");
await record("withdraw", contract.connect(creator).withdraw("C001"));

await record("createCampaign (second ID)", contract.connect(creator).createCampaign("C002", ethers.parseEther("1"), 3600));
await record("updateRiskScore KYC", contract.connect(oracle).updateRiskScore("C002", 51, "MEDIUM", []));
await record("verifyKYC", contract.connect(owner).verifyKYC("C002"));

await record("createCampaign (third ID)", contract.connect(creator).createCampaign("C012", ethers.parseEther("2"), 3600));
await record("donate (second donor)", contract.connect(donorB).donate("C012", { value: ethers.parseEther("1") }));
await record("updateRiskScore FROZEN", contract.connect(oracle).updateRiskScore("C012", 81, "HIGH", []));
await record("refund", contract.connect(donorB).refund("C012"));
await record("setOracle", contract.connect(owner).setOracle(replacement.address));

const lines = [
  "# Gas usage — Hardhat local",
  "",
  "Mỗi dòng là `gasUsed` của một giao dịch thành công, không phải trung bình hay chi phí ETH.",
  "Solidity 0.8.28, optimizer 200 runs, viaIR; dữ liệu mẫu, mảng suspiciousWallets rỗng.",
  "",
  "| Hàm / tình huống | Gas used |",
  "| --- | ---: |",
  ...rows.map(([label, gas]) => `| ${label} | ${gas} |`),
  "",
  "Gas của updateRiskScore sẽ tăng nếu suspiciousWallets dài hơn vì danh sách được ghi vào event.",
];
mkdirSync("reports", { recursive: true });
writeFileSync("reports/gas_report.md", lines.join("\n") + "\n");
console.log(lines.join("\n"));
