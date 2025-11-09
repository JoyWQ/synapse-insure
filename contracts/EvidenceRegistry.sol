// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/// @title EvidenceRegistry
/// @notice Universal credential registry: records hash fingerprints of off-chain evidence as events
/// @dev Design goals: semantic clarity, simple implementation, zero storage cost, relying only on event logs
contract EvidenceRegistry {
    /// @notice Records credential event
    /// @param evidenceHash  Evidence keccak256 fingerprint
    /// @param evidenceType  Evidence type (e.g., "payment", "insurance_calc")
    /// @param subject       Subject identifier (can be policy number, participant address, etc., for indexing)
    /// @param metadataUri   Offline address of detailed data (e.g., IPFS/HTTPS)
    /// @param reporter      Address calling this contract
    /// @param timestamp     Block timestamp
    event EvidenceRecorded(
        bytes32 indexed evidenceHash,
        string  evidenceType,
        string  subject,
        string  metadataUri,
        address indexed reporter,
        uint256 timestamp
    );

    /// @notice Records a credential
    /// @param evidenceHash  Evidence keccak256 fingerprint
    /// @param evidenceType  Evidence type
    /// @param subject       Subject identifier (can be empty string)
    /// @param metadataUri   Details link (can be empty string)
    function recordEvidence(
        bytes32 evidenceHash,
        string calldata evidenceType,
        string calldata subject,
        string calldata metadataUri
    ) external {
        require(evidenceHash != bytes32(0), "evidence hash is required");
        emit EvidenceRecorded(
            evidenceHash,
            evidenceType,
            subject,
            metadataUri,
            msg.sender,
            block.timestamp
        );
    }
}
