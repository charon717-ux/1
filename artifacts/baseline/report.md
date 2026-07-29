# Phase 1 Baseline Report

- Generated: 2026-07-29T06:08:02.670694+00:00
- Git branch: `unknown`
- Git commit: `unknown`
- Python: 3.12.7
- Node: v22.22.2
- OS: Windows-11-10.0.26200-SP0

## Provider Configuration

| Component | Provider | Model |
|---|---|---|
| LLM | fake | fake-deterministic-v1 |
| Embedding | fake | fake-hash-embedding-v1 (16d) |
| Reranker | none | — |

## Data Hashes

| File | SHA-256 |
|---|---|
| golden_requirements_sha256 | `59d3955cfd3b0df3054925e282912a8f6cdfad3a4e723f97be50ca2e937faf03` |
| retrieval_benchmark_sha256 | `ec6bb06ba78fbc703a4a51777a7ac29fdd7f9651cd33ecd1a34da817a046131a` |
| department_scenarios_sha256 | `05d14dc3520af32d169ad4f6d3c81ee00fce577f311f0cbb148b0a55ea8926bf` |
| policy_manifest_sha256 | `1e12669907d688e9be5ba7d2aaada2cc17644f1d400838b1cf26b1fe2f2ff67d` |
| phase8_sources_sha256 | `0d965a794aefc34770699bf6c2c3b9fddea8f6fc9620f9d407f310c00ddb7b3a` |

## Database Migration: `0006`

## Test Results

- Backend: PASSED
- Frontend: PASSED

## Evaluation (Fake provider, offline)

- Status: unavailable

## Docker

- Compose config valid: True
- Daemon running: False
- Images built: unavailable
- Containers started: unavailable

## Notes

- This is a phase-1 frozen baseline, not final competition results.
- All metrics use Fake providers and offline data; they do not represent real model performance.
- Retrieval benchmark metrics may be saturated (100%) on the current dataset and cannot prove semantic model gains.
- Docker image build and container start are marked unavailable when the daemon is not running.

## Incomplete Items

- docker_image_build
- docker_container_start
