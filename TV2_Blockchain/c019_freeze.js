import { network } from "hardhat";
import { readFileSync } from "node:fs";

const { ethers } = await network.getOrCreate();
const dep = JSON.parse(readFileSync("artifacts_export/deployment.json", "utf8"));
const abi = JSON.parse(readFileSync("artifacts_export/Crowdfunding.abi.json", "utf8"));

const [, oracle, creator] = await ethers.getSigners();
const c = new ethers.Contract(dep.contractAddress, abi, creator);

const txCreate = await c.createCampaign("C019", ethers.parseEther("2"), 86400);
const rcCreate = await txCreate.wait();
console.log("Created C019, tx:", rcCreate.hash);

const cOracle = c.connect(oracle);
const txScore = await cOracle.updateRiskScore("C019", 100, "HIGH", []);
const rcScore = await txScore.wait();
console.log("Updated score 100, tx:", rcScore.hash);

const info = await c.campaigns("C019");
console.log({
  campaignId: info.campaignId,
  riskScore: Number(info.riskScore),
  riskLevel: info.riskLevel,
  status: Number(info.status),
  isScored: info.isScored
});
