import { network } from "hardhat";
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { existsSync } from "node:fs";

const { ethers } = await network.getOrCreate();
const [owner, oracle, creator] = await ethers.getSigners();
const contract = await ethers.deployContract("Crowdfunding", [oracle.address], owner);
await contract.waitForDeployment();

const defaults = new Map([["C001", "1"], ["C002", "2"], ["C012", "3"]]);
const csvPath = process.env.CROWDTRUST_CAMPAIGNS_CSV ?? "../TV1_AI/campaigns.csv";
const csvGoals = new Map();
if (existsSync(csvPath)) {
  const lines = readFileSync(csvPath, "utf8").trim().split(/\r?\n/);
  const headers = lines.shift().split(",");
  const idIndex = headers.indexOf("campaign_id");
  const goalIndex = headers.indexOf("goal_eth");
  if (idIndex < 0 || goalIndex < 0) throw new Error("CSV missing campaign_id or goal_eth");
  for (const line of lines) {
    const cells = line.split(",");
    csvGoals.set(cells[idIndex], cells[goalIndex]);
  }
}
const ids = (process.env.CROWDTRUST_SEED_IDS ?? "C001,C002,C012")
  .split(",").map((id) => id.trim()).filter(Boolean);
if (new Set(ids).size !== ids.length) throw new Error("Duplicate seed campaign ID");
const seeds = ids.map((id) => {
  const goal = csvGoals.get(id) ?? defaults.get(id);
  if (!goal || !/^\d+(\.\d+)?$/.test(goal)) throw new Error(`Missing or invalid goal_eth for ${id}`);
  return [id, goal];
});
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
  seedGoalsEth: Object.fromEntries(seeds),
};
mkdirSync("artifacts_export", { recursive: true });
writeFileSync("artifacts_export/Crowdfunding.abi.json", JSON.stringify(artifact.abi, null, 2) + "\n");
writeFileSync("artifacts_export/deployment.json", JSON.stringify(deployment, null, 2) + "\n");
console.log(JSON.stringify(deployment, null, 2));
