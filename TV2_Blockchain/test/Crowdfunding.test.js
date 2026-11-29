import { expect } from "chai";
import { network } from "hardhat";

describe("Crowdfunding", function () {
  let ethers, contract, owner, oracle, creator, donorA, donorB, outsider;
  const id = "C001";

  async function endCampaign() {
    const c = await contract.campaigns(id);
    await ethers.provider.send("evm_setNextBlockTimestamp", [Number(c.deadline)]);
    await ethers.provider.send("evm_mine", []);
  }

  async function score(value, level = "LOW") {
    return contract.connect(oracle).updateRiskScore(id, value, level, []);
  }

  beforeEach(async function () {
    ({ ethers } = await network.getOrCreate());
    [owner, oracle, creator, donorA, donorB, outsider] = await ethers.getSigners();
    contract = await ethers.deployContract("Crowdfunding", [oracle.address]);
    await contract.waitForDeployment();
    await contract.connect(creator).createCampaign(id, ethers.parseEther("2"), 3600);
  });

  it("validates campaign creation and preserves string IDs", async function () {
    expect((await contract.campaigns(id)).status).to.equal(0n);
    await expect(contract.connect(creator).createCampaign(id, 1, 1)).to.be.revertedWith("Campaign already exists");
    await expect(contract.createCampaign("", 1, 1)).to.be.revertedWith("Empty campaign ID");
    await expect(contract.createCampaign("C002", 0, 1)).to.be.revertedWith("Goal must be positive");
    await expect(contract.createCampaign("C002", 1, 0)).to.be.revertedWith("Duration must be positive");
  });

  it("blocks early and unscored withdrawals even after goal", async function () {
    await contract.connect(donorA).donate(id, { value: ethers.parseEther("2") });
    await expect(contract.connect(creator).withdraw(id)).to.be.revertedWith("Cannot withdraw before deadline");
    await endCampaign();
    await expect(contract.connect(creator).withdraw(id)).to.be.revertedWith("Campaign not scored by oracle yet");
  });

  it("restricts oracle updates and permits owner rotation", async function () {
    await expect(contract.connect(outsider).updateRiskScore(id, 50, "MEDIUM", [])).to.be.revertedWith("Only oracle");
    await expect(contract.connect(outsider).setOracle(outsider.address)).to.be.revertedWith("Only owner");
    await contract.setOracle(outsider.address);
    await expect(score(50)).to.be.revertedWith("Only oracle");
    await contract.connect(outsider).updateRiskScore(id, 50, "MEDIUM", []);
    expect((await contract.campaigns(id)).status).to.equal(1n);
    await expect(contract.connect(outsider).updateRiskScore(id, 101, "HIGH", [])).to.be.revertedWith("Score exceeds 100");
  });

  it("treats 50 as NORMAL and releases escrow only after deadline", async function () {
    await contract.connect(donorA).donate(id, { value: ethers.parseEther("2") });
    await score(50, "MEDIUM");
    expect((await contract.campaigns(id)).status).to.equal(1n);
    await endCampaign();
    await expect(contract.connect(outsider).withdraw(id)).to.be.revertedWith("Only creator");
    await contract.connect(creator).withdraw(id);
    const c = await contract.campaigns(id);
    expect(c.escrowBalance).to.equal(0n);
    expect(c.withdrawn).to.equal(true);
    await expect(contract.connect(creator).withdraw(id)).to.be.revertedWith("Already withdrawn");
    await expect(score(51, "MEDIUM")).to.be.revertedWith("Already withdrawn");
  });

  for (const value of [51, 80]) {
    it(`treats ${value} as KYC_REQUIRED without blocking withdrawal`, async function () {
      await contract.connect(donorA).donate(id, { value: ethers.parseEther("2") });
      await expect(score(value, "MEDIUM")).to.emit(contract, "KYCRequired");
      expect((await contract.campaigns(id)).status).to.equal(2n);
      await expect(contract.connect(outsider).verifyKYC(id)).to.be.revertedWith("Only owner");
      if (value === 51) {
        await expect(contract.verifyKYC(id)).to.emit(contract, "KYCVerified");
        expect((await contract.campaigns(id)).kycVerified).to.equal(true);
      }
      await endCampaign();
      await contract.connect(creator).withdraw(id);
      expect((await contract.campaigns(id)).escrowBalance).to.equal(0n);
    });
  }

  it("freezes at 81, prevents rescoring and refunds multiple donors", async function () {
    const one = ethers.parseEther("1");
    const two = ethers.parseEther("2");
    await contract.connect(donorA).donate(id, { value: one });
    await contract.connect(donorB).donate(id, { value: two });
    await expect(score(81, "HIGH")).to.emit(contract, "ScamAlert");
    expect((await contract.campaigns(id)).status).to.equal(3n);
    await expect(contract.connect(donorA).donate(id, { value: one })).to.be.revertedWith("Campaign frozen due to high risk");
    await expect(contract.connect(creator).withdraw(id)).to.be.revertedWith("Cannot withdraw before deadline");
    await expect(contract.verifyKYC(id)).to.be.revertedWith("KYC not required");
    await expect(score(1)).to.be.revertedWith("Frozen campaign cannot be rescored");
    await contract.connect(donorA).refund(id);
    expect((await contract.campaigns(id)).escrowBalance).to.equal(two);
    expect(await contract.contributions(id, donorA.address)).to.equal(0n);
    await expect(contract.connect(donorA).refund(id)).to.be.revertedWith("No contribution");
    await contract.connect(donorB).refund(id);
    expect((await contract.campaigns(id)).escrowBalance).to.equal(0n);
    await endCampaign();
    await expect(contract.connect(creator).withdraw(id)).to.be.revertedWith("Campaign frozen due to high risk");
  });

  it("refunds failed campaigns after deadline and rejects early refunds", async function () {
    const half = ethers.parseEther("0.5");
    await contract.connect(donorA).donate(id, { value: half });
    await expect(contract.connect(donorA).refund(id)).to.be.revertedWith("Refund unavailable");
    await endCampaign();
    await expect(contract.connect(creator).withdraw(id)).to.be.revertedWith("Campaign not scored by oracle yet");
    await contract.connect(donorA).refund(id);
    expect((await contract.campaigns(id)).escrowBalance).to.equal(0n);
    expect((await contract.campaigns(id)).pledgedWei).to.equal(half);
  });

  it("rejects zero donations and donations at or after deadline", async function () {
    await expect(contract.connect(donorA).donate(id, { value: 0 })).to.be.revertedWith("Donation must be positive");
    await endCampaign();
    await expect(contract.connect(donorA).donate(id, { value: 1 })).to.be.revertedWith("Campaign ended");
  });
});
