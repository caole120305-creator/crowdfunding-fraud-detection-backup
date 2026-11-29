
import { network } from "hardhat";
import { readFileSync } from "node:fs";

const { ethers } = await network.getOrCreate();

// Đọc thông tin deployment và ABI
const dep = JSON.parse(
    readFileSync("artifacts_export/deployment.json", "utf8")
);

const abi = JSON.parse(
    readFileSync("artifacts_export/Crowdfunding.abi.json", "utf8")
);

// Sử dụng Account #2 làm người tạo chiến dịch
const [, , creator] = await ethers.getSigners();

// Kết nối contract
const contract = new ethers.Contract(
    dep.contractAddress,
    abi,
    creator
);

const campaignId = "C019";

// Kiểm tra chiến dịch đã tồn tại chưa
const existing = await contract.campaigns(campaignId);

if (existing.exists) {
    console.log("C019 already exists!");
} else {
    // Tạo chiến dịch C019
    const tx = await contract.createCampaign(
        campaignId,
        ethers.parseEther("2"),
        86400
    );

    console.log("Transaction sent:", tx.hash);

    const receipt = await tx.wait();

    console.log("Transaction confirmed!");
    console.log("Block number:", receipt.blockNumber);
    console.log("Transaction hash:", receipt.hash);
}

// Đọc lại dữ liệu on-chain
const info = await contract.campaigns(campaignId);

console.log("\n===== CAMPAIGN C019 =====");
console.log("Campaign ID:", info.campaignId);
console.log("Creator:", info.creator);
console.log("Goal:", ethers.formatEther(info.goalWei), "ETH");
console.log("Pledged:", ethers.formatEther(info.pledgedWei), "ETH");
console.log("Deadline:", new Date(Number(info.deadline) * 1000));
console.log("Risk score:", Number(info.riskScore));
console.log("Status:", Number(info.status));
console.log("Exists:", info.exists);
