import { network } from "hardhat";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";

const { ethers } = await network.getOrCreate();
const [owner, oracle, creator] = await ethers.getSigners();
const contract = await ethers.deployContract("Crowdfunding", [oracle.address], owner);
await contract.waitForDeployment();

const seeds = [
  ["C001", "1"],
  ["C002", "2"],
  ["C012", "3"],
];
for (const [id, goal] of seeds) {
  await (await contract.connect(creator).createCampaign(id, ethers.parseEther(goal), 86_400)).wait();
}

const artifact = JSON.parse(readFileSync("artifacts/contracts/Crowdfunding.sol/Crowdfunding.json", "utf8"));
const chainId = Number((await ethers.provider.getNetwork()).chainId);
const deployment = {
  contractAddress: await contract.getAddress(),
  rpcUrl: "http://127.0.0.1:8545",
  chainId,
  owner: owner.address,
  oracle: oracle.address,
  seededCampaignIds: seeds.map(([id]) => id),
};
mkdirSync("artifacts_export", { recursive: true });
writeFileSync("artifacts_export/Crowdfunding.abi.json", JSON.stringify(artifact.abi, null, 2) + "\n");
writeFileSync("artifacts_export/deployment.json", JSON.stringify(deployment, null, 2) + "\n");
console.log(JSON.stringify(deployment, null, 2));
