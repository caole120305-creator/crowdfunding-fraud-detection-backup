// SPDX-License-Identifier: MIT
pragma solidity ^0.8.28;

contract Crowdfunding {
    uint8 public constant KYC_THRESHOLD = 50;
    uint8 public constant FREEZE_THRESHOLD = 80;

    enum RiskStatus { UNSCORED, NORMAL, KYC_REQUIRED, FROZEN }

    struct Campaign {
        string campaignId;
        address creator;
        uint256 goalWei;
        uint256 pledgedWei;
        uint256 escrowBalance;
        uint256 deadline;
        uint8 riskScore;
        string riskLevel;
        RiskStatus status;
        bool isScored;
        bool kycVerified;
        bool withdrawn;
        bool exists;
        uint256 lastUpdatedAt;
    }

    address public owner;
    address public oracle;
    mapping(string => Campaign) public campaigns;
    mapping(string => mapping(address => uint256)) public contributions;

    event OracleChanged(address indexed oldOracle, address indexed newOracle);
    event CampaignCreated(string campaignId, address indexed creator, uint256 goalWei, uint256 deadline);
    event Donated(string campaignId, address indexed donor, uint256 amountWei);
    event RiskScoreUpdated(string campaignId, uint8 score, string riskLevel, RiskStatus status, string[] suspiciousWallets);
    event KYCRequired(string campaignId, uint8 score);
    event KYCVerified(string campaignId);
    event ScamAlert(string campaignId, uint8 score);
    event Withdrawn(string campaignId, address indexed creator, uint256 amountWei);
    event Refunded(string campaignId, address indexed donor, uint256 amountWei);

    modifier onlyOwner() {
        require(msg.sender == owner, "Only owner");
        _;
    }

    modifier onlyOracle() {
        require(msg.sender == oracle, "Only oracle");
        _;
    }

    constructor(address oracle_) {
        require(oracle_ != address(0), "Zero oracle");
        owner = msg.sender;
        oracle = oracle_;
    }

    function setOracle(address newOracle) external onlyOwner {
        require(newOracle != address(0), "Zero oracle");
        address previous = oracle;
        oracle = newOracle;
        emit OracleChanged(previous, newOracle);
    }

    function createCampaign(
        string calldata campaignId,
        uint256 goalWei,
        uint256 durationSeconds
    ) external {
        require(bytes(campaignId).length != 0, "Empty campaign ID");
        require(!campaigns[campaignId].exists, "Campaign already exists");
        require(goalWei != 0, "Goal must be positive");
        require(durationSeconds != 0, "Duration must be positive");

        uint256 deadline = block.timestamp + durationSeconds;
        Campaign storage c = campaigns[campaignId];
        c.campaignId = campaignId;
        c.creator = msg.sender;
        c.goalWei = goalWei;
        c.deadline = deadline;
        c.status = RiskStatus.UNSCORED;
        c.exists = true;
        emit CampaignCreated(campaignId, msg.sender, goalWei, deadline);
    }

    function donate(string calldata campaignId) external payable {
        Campaign storage c = campaigns[campaignId];
        require(c.exists, "Campaign not found");
        require(msg.value != 0, "Donation must be positive");
        require(block.timestamp < c.deadline, "Campaign ended");
        require(!c.withdrawn, "Already withdrawn");
        require(c.status != RiskStatus.FROZEN, "Campaign frozen due to high risk");
        c.pledgedWei += msg.value;
        c.escrowBalance += msg.value;
        contributions[campaignId][msg.sender] += msg.value;
        emit Donated(campaignId, msg.sender, msg.value);
    }

    function updateRiskScore(
        string calldata campaignId,
        uint8 score,
        string calldata riskLevel,
        string[] calldata suspiciousWallets
    ) external onlyOracle {
        Campaign storage c = campaigns[campaignId];
        require(c.exists, "Campaign not found");
        require(score <= 100, "Score exceeds 100");
        require(!c.withdrawn, "Already withdrawn");
        require(c.status != RiskStatus.FROZEN, "Frozen campaign cannot be rescored");

        c.riskScore = score;
        c.riskLevel = riskLevel;
        c.isScored = true;
        c.lastUpdatedAt = block.timestamp;
        if (score > FREEZE_THRESHOLD) {
            c.status = RiskStatus.FROZEN;
            emit ScamAlert(campaignId, score);
        } else if (score > KYC_THRESHOLD) {
            c.status = RiskStatus.KYC_REQUIRED;
            emit KYCRequired(campaignId, score);
        } else {
            c.status = RiskStatus.NORMAL;
        }
        emit RiskScoreUpdated(campaignId, score, riskLevel, c.status, suspiciousWallets);
    }

    function verifyKYC(string calldata campaignId) external onlyOwner {
        Campaign storage c = campaigns[campaignId];
        require(c.exists, "Campaign not found");
        require(c.status == RiskStatus.KYC_REQUIRED, "KYC not required");
        require(!c.kycVerified, "KYC already verified");
        c.kycVerified = true;
        emit KYCVerified(campaignId);
    }

    function withdraw(string calldata campaignId) external {
        Campaign storage c = campaigns[campaignId];
        require(c.exists, "Campaign not found");
        require(msg.sender == c.creator, "Only creator");
        require(block.timestamp >= c.deadline, "Cannot withdraw before deadline");
        require(c.isScored, "Campaign not scored by oracle yet");
        require(c.status != RiskStatus.FROZEN, "Campaign frozen due to high risk");
        require(c.pledgedWei >= c.goalWei, "Goal not reached");
        require(!c.withdrawn, "Already withdrawn");
        uint256 amount = c.escrowBalance;
        require(amount != 0, "No funds in escrow");
        c.withdrawn = true;
        c.escrowBalance = 0;
        (bool sent, ) = payable(c.creator).call{value: amount}("");
        require(sent, "ETH transfer failed");
        emit Withdrawn(campaignId, c.creator, amount);
    }

    function refund(string calldata campaignId) external {
        Campaign storage c = campaigns[campaignId];
        require(c.exists, "Campaign not found");
        require(
            c.status == RiskStatus.FROZEN ||
                (block.timestamp >= c.deadline && c.pledgedWei < c.goalWei && !c.withdrawn),
            "Refund unavailable"
        );
        uint256 amount = contributions[campaignId][msg.sender];
        require(amount != 0, "No contribution");
        contributions[campaignId][msg.sender] = 0;
        c.escrowBalance -= amount;
        (bool sent, ) = payable(msg.sender).call{value: amount}("");
        require(sent, "ETH transfer failed");
        emit Refunded(campaignId, msg.sender, amount);
    }
}
